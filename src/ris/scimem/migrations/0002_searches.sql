-- RIS V2 migration 0002: federated search history (P1.15). A search is private to its user unless shared.
CREATE TABLE searches (
    search_id      text PRIMARY KEY,
    user_id        text NOT NULL,
    scope          text NOT NULL,
    query          text NOT NULL,
    filters        jsonb NOT NULL DEFAULT '{}',
    providers      jsonb NOT NULL,                      -- per-provider status: ok (n), error, throttled, skipped
    result_count   integer NOT NULL,
    created_utc    timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX searches_user ON searches (user_id, created_utc DESC);
CREATE TABLE search_hits (
    search_id      text NOT NULL REFERENCES searches ON DELETE CASCADE,
    rank           integer NOT NULL,
    paper_id       text NOT NULL REFERENCES papers ON DELETE CASCADE,
    signals        jsonb NOT NULL,                      -- relevance components, popularity; quality not assessed
    new_to_memory  boolean NOT NULL,                    -- first seen by shared memory in this search
    PRIMARY KEY (search_id, rank)
);
