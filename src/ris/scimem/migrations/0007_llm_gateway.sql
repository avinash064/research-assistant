-- Local inference gateway (TS04): API keys for OpenAI-compatible clients on the tailnet, and one row per request.
-- Only a SHA-256 of each key is stored; the key itself is shown once, when it is created. Prompts and replies are
-- never stored here (TS06: private API prompts do not become shared scientific knowledge).

CREATE TABLE llm_api_keys (
    key_id          text PRIMARY KEY,                        -- public identifier, e.g. K-1a2b3c4d
    key_sha256      text NOT NULL UNIQUE,
    client_name     text NOT NULL,
    owner_user      text REFERENCES users(user_id),
    daily_requests  integer NOT NULL DEFAULT 500 CHECK (daily_requests BETWEEN 0 AND 100000),
    daily_tokens    integer NOT NULL DEFAULT 500000 CHECK (daily_tokens BETWEEN 0 AND 100000000),
    created_utc     timestamptz NOT NULL DEFAULT now(),
    revoked_utc     timestamptz
);

CREATE TABLE llm_usage (
    id                 bigserial PRIMARY KEY,
    key_id             text NOT NULL REFERENCES llm_api_keys(key_id),
    started_utc        timestamptz NOT NULL DEFAULT now(),
    model              text NOT NULL,
    stream             boolean NOT NULL,
    status             text NOT NULL,                        -- ok, cancelled, upstream_error, timeout
    prompt_tokens      integer,
    completion_tokens  integer,
    queue_ms           integer,
    ttft_ms            integer,
    total_ms           integer
);

CREATE INDEX llm_usage_key_day ON llm_usage (key_id, started_utc);
