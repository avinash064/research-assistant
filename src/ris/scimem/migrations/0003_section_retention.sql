-- RIS V2 migration 0003 (P2.16): sections of papers whose license forbids keeping e-prints keep only derived data.
-- `body` holds the full text only when `retained`; otherwise it is empty and `excerpt` holds a short quotation.
-- The full-text index is computed by the application from the text it parsed, so it no longer depends on `body`.
ALTER TABLE sections ADD COLUMN retained boolean NOT NULL DEFAULT true;
ALTER TABLE sections ADD COLUMN excerpt text;
DROP INDEX sections_tsv;
ALTER TABLE sections DROP COLUMN tsv;
ALTER TABLE sections ADD COLUMN tsv tsvector;
CREATE INDEX sections_tsv ON sections USING gin (tsv);
