-- Research Workspace inside RIS Online (P7.24): one login for search and the workspace.
-- Preferences, bookmarks, reading progress and subscriptions belong to one user. Book jobs run on the existing
-- living-book controller (SQLite), which deduplicates identical selections into one job; this table only grants
-- access. Each requester gets a grant in their own scope, so books stay private by default and a shared job never
-- reveals who else asked for it.

CREATE TABLE user_preferences (
    user_id        text PRIMARY KEY REFERENCES users(user_id) ON DELETE CASCADE,
    schema_version text NOT NULL,
    profile        jsonb NOT NULL,                      -- ris.living.discovery.Preferences, validated by the app
    updated_utc    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE workspace_books (
    job_id      text NOT NULL CHECK (job_id ~ '^(J-[0-9a-f]{16}|reference-0[0-9])$'),
    scope       text NOT NULL CHECK (scope ~ '^(global|user:[a-z0-9][a-z0-9_.-]{1,62}|team:[a-z0-9][a-z0-9_.-]{1,62})$'),
    kind        text NOT NULL CHECK (kind IN ('living_book', 'living_patch', 'reference')),
    granted_by  text NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    base_job    text CHECK (base_job ~ '^J-[0-9a-f]{16}$'),   -- a patch updates this book
    origin      text NOT NULL DEFAULT 'request' CHECK (origin IN ('request', 'subscription', 'import')),
    created_utc timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (job_id, scope)
);
CREATE INDEX workspace_books_scope ON workspace_books (scope);
