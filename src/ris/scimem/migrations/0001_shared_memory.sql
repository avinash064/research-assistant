-- RIS V2 shared scientific memory, migration 0001 (P4.13, ADR-0007).
-- Every shareable row carries `scope`: 'global', 'team:<team_id>' or 'user:<user_id>'. Every read filters on it.
-- Bytes (PDF, LaTeX, figures, models, books) stay in the content-addressed store and are referenced by SHA-256.

CREATE EXTENSION IF NOT EXISTS vector;

-- ---------------------------------------------------------------- identities, teams, tokens
CREATE TABLE users (
    user_id        text PRIMARY KEY CHECK (user_id ~ '^[a-z0-9][a-z0-9_.-]{1,62}$'),
    display_name   text NOT NULL,
    password_hash  text NOT NULL,                      -- scrypt, salted (ris.online.auth)
    disabled       boolean NOT NULL DEFAULT false,
    created_utc    timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE teams (
    team_id        text PRIMARY KEY CHECK (team_id ~ '^[a-z0-9][a-z0-9_.-]{1,62}$'),
    name           text NOT NULL
);
CREATE TABLE team_members (
    team_id        text NOT NULL REFERENCES teams ON DELETE CASCADE,
    user_id        text NOT NULL REFERENCES users ON DELETE CASCADE,
    PRIMARY KEY (team_id, user_id)
);
CREATE TABLE api_tokens (
    token_sha256   text PRIMARY KEY,                    -- only the hash of a bearer token is stored
    user_id        text NOT NULL REFERENCES users ON DELETE CASCADE,
    created_utc    timestamptz NOT NULL DEFAULT now(),
    expires_utc    timestamptz NOT NULL
);

-- ---------------------------------------------------------------- canonical paper registry (P1.14)
CREATE TABLE papers (
    paper_id       text PRIMARY KEY,                    -- canonical key: arxiv:<id> | doi:<doi> | openalex:W<id>
    title          text NOT NULL,
    abstract       text,
    abstract_scope text NOT NULL DEFAULT 'global',      -- CC0 sources: global; others stay in the requester's scope
    authors        jsonb NOT NULL DEFAULT '[]',
    published      date,
    venue          text,
    license_url    text,
    retain_bytes   boolean,                             -- may e-print bytes be kept (license); null = unknown
    links          jsonb NOT NULL DEFAULT '{}',
    first_seen_utc timestamptz NOT NULL DEFAULT now(),
    updated_utc    timestamptz NOT NULL DEFAULT now(),
    tsv            tsvector GENERATED ALWAYS AS (
                       setweight(to_tsvector('english', coalesce(title, '')), 'A') ||
                       setweight(to_tsvector('english', coalesce(abstract, '')), 'B')) STORED,
    embedding      vector(384)
);
CREATE INDEX papers_tsv ON papers USING gin (tsv);
CREATE TABLE paper_ids (                                -- every identifier any provider used for the work
    scheme         text NOT NULL,                       -- arxiv | doi | openalex | s2 | hf
    value          text NOT NULL,
    paper_id       text NOT NULL REFERENCES papers ON DELETE CASCADE,
    PRIMARY KEY (scheme, value)
);
CREATE TABLE provider_records (                         -- what each provider said, when (provenance of metadata)
    provider       text NOT NULL,
    provider_id    text NOT NULL,
    paper_id       text NOT NULL REFERENCES papers ON DELETE CASCADE,
    scope          text NOT NULL DEFAULT 'global',
    fetched_utc    timestamptz NOT NULL DEFAULT now(),
    payload        jsonb NOT NULL,
    PRIMARY KEY (provider, provider_id)
);
CREATE TABLE paper_revisions (
    paper_id       text NOT NULL REFERENCES papers ON DELETE CASCADE,
    revision       text NOT NULL,                       -- e.g. 'v3'
    source_kind    text NOT NULL CHECK (source_kind IN ('pdf', 'latex', 'html')),
    source_sha256  text NOT NULL CHECK (source_sha256 ~ '^[0-9a-f]{64}$'),
    retained       boolean NOT NULL,                    -- bytes kept in the artifact store (license permits)
    fetched_utc    timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (paper_id, revision, source_kind)
);

-- ---------------------------------------------------------------- parsed sections (P2.16)
CREATE TABLE sections (
    section_id     text PRIMARY KEY,
    paper_id       text NOT NULL REFERENCES papers ON DELETE CASCADE,
    revision       text NOT NULL,
    parser         text NOT NULL,                       -- parser name@version
    ord            integer NOT NULL,
    kind           text NOT NULL,                       -- abstract | introduction | method | results | ... | other
    title          text NOT NULL,
    body           text NOT NULL,
    locator        jsonb NOT NULL,                      -- pages and character spans in the source
    scope          text NOT NULL DEFAULT 'global',
    tsv            tsvector GENERATED ALWAYS AS (
                       setweight(to_tsvector('english', coalesce(title, '')), 'A') ||
                       setweight(to_tsvector('english', coalesce(body, '')), 'B')) STORED,
    embedding      vector(384)
);
CREATE INDEX sections_paper ON sections (paper_id, revision, parser);
CREATE INDEX sections_tsv ON sections USING gin (tsv);
CREATE INDEX sections_scope ON sections (scope);

-- ---------------------------------------------------------------- Research Evidence Bus (P2.01)
CREATE TABLE evidence (
    evidence_id    text PRIMARY KEY,
    paper_id       text NOT NULL REFERENCES papers ON DELETE CASCADE,
    revision       text NOT NULL,
    category       text NOT NULL,
    content        text NOT NULL,
    locator        jsonb NOT NULL,
    record         jsonb NOT NULL,                      -- the full contract object, validated before insert
    schema_version text NOT NULL,
    scope          text NOT NULL DEFAULT 'global',
    created_utc    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX evidence_paper ON evidence (paper_id, revision);

-- ---------------------------------------------------------------- artifacts and exact cache (P4.14)
CREATE TABLE artifacts (
    artifact_id    text PRIMARY KEY,
    kind           text NOT NULL,                       -- representation | summary | blog | figures | ...
    cache_key      text NOT NULL,                       -- sha256 of the canonical cache identity
    cache_identity jsonb NOT NULL,                      -- revision, source hash, parser, pipeline, prompt, model, ...
    paper_id       text REFERENCES papers ON DELETE CASCADE,
    scope          text NOT NULL,
    content        jsonb NOT NULL,
    content_sha256 text NOT NULL,
    created_by     text,
    created_utc    timestamptz NOT NULL DEFAULT now(),
    invalidated_utc timestamptz,                        -- set when a dependency changes; row is kept (immutable history)
    generation     jsonb NOT NULL DEFAULT '{}'          -- provider, model, calls, input and output tokens
);
CREATE UNIQUE INDEX artifacts_live_key ON artifacts (cache_key, scope) WHERE invalidated_utc IS NULL;
CREATE INDEX artifacts_paper ON artifacts (paper_id, kind);
CREATE TABLE artifact_deps (
    artifact_id    text NOT NULL REFERENCES artifacts ON DELETE CASCADE,
    dep_kind       text NOT NULL,                       -- paper_revision | artifact | source
    dep_ref        text NOT NULL,
    PRIMARY KEY (artifact_id, dep_kind, dep_ref)
);
CREATE TABLE artifact_access (                          -- measured reuse: every served artifact, hit or miss
    seq            bigserial PRIMARY KEY,
    artifact_id    text REFERENCES artifacts ON DELETE SET NULL,
    cache_key      text NOT NULL,
    user_id        text,
    hit            boolean NOT NULL,
    at_utc         timestamptz NOT NULL DEFAULT now()
);

-- ---------------------------------------------------------------- shared jobs (P7.17): requests join one job
CREATE TABLE job_requests (
    seq            bigserial PRIMARY KEY,
    job_id         text NOT NULL,                       -- ris.workflow job id (the one controller)
    cache_key      text NOT NULL,
    user_id        text NOT NULL,
    scope          text NOT NULL,
    created_utc    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX job_requests_job ON job_requests (job_id);
