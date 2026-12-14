-- One package (P7.25): the Studio (Engineering Console) is mounted inside RIS Online and opens only for accounts
-- holding the engineer role, from this machine. Roles are granted by the operator from the command line.

CREATE TABLE user_roles (
    user_id     text NOT NULL REFERENCES users(user_id) ON DELETE CASCADE,
    role        text NOT NULL CHECK (role IN ('engineer')),
    granted_utc timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (user_id, role)
);
