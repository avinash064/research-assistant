-- Per-user daily analysis limit. NULL means the default (auth.DAILY_ANALYSES). Set by an engineer on this machine
-- (Limits page) or by the operator (python -m ris.online.app set-limit); users cannot raise their own.

ALTER TABLE users ADD COLUMN daily_analyses integer
    CHECK (daily_analyses IS NULL OR daily_analyses BETWEEN 0 AND 10000);
