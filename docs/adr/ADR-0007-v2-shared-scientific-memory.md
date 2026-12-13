# ADR-0007: Shared scientific memory on PostgreSQL with pgvector (RIS V2)

- **Status:** Accepted as directed by the owner's RIS V2 specification (14 December 2026). The items under
  *Open decisions* are not decided and need the owner.
- **Supersedes in part:** the P4.05 plan for SQLite FTS5 lexical retrieval, which applies only to shared memory.
  The P4.07 Qdrant projection is not adopted unless a measured need appears.

## Context

RIS V1 is a single-user, corpus-specific prototype. V2 must serve several authenticated users over arbitrary online
literature. It must reuse work across users: User B gets User A's summary with no new generation call. It must also
retrieve evidence by keyword, by meaning and by graph relationship, without adding competing stores or controllers.

## Decision

1. **One canonical scientific database: PostgreSQL 18 with pgvector** (`ris.scimem`). It holds paper identities
   and revisions, parsed sections, scientific evidence, benchmark observations, graph nodes and relationships,
   users, teams and scopes, artifact metadata and cache keys, and embeddings. Full-text search uses PostgreSQL
   `tsvector`; semantic search uses pgvector. Schema changes are versioned SQL migrations.
2. **The content-addressed artifact store stays** the home of bytes: PDFs, LaTeX sources, figures, checkpoints,
   ONNX and books. The database refers to artifacts by SHA-256 only.
3. **The Task Ledger stays in SQLite.** It is engineering memory, not scientific memory.
4. **One workflow controller: `ris.workflow`.** Shared analysis jobs are submitted with the cache key as the
   idempotency key, so equivalent requests resolve to one job. Until P1.10 makes the controller conform to
   blueprint 1.0 (fencing tokens, outbox), its SQLite job store runs on the central host only. Moving job state into
   PostgreSQL is part of P1.10, not a second controller.
5. **Development runs a project-local server**: data under `$RIS_DATA_DIR/postgres`, bound to `127.0.0.1` on a
   dedicated port, started and stopped by `ris.scimem.server`. Docker Compose (P7.19) packages the same schema for
   deployment.
6. **Embeddings are local by default (Plan C)**: a small pinned sentence-embedding model run with the transformers
   and torch already installed, with no new ML packages. Hosted embeddings stay optional per profile.
7. **E-print retention follows licenses** ([API audit](../architecture/v2-scholarly-api-audit.md)). Bytes are kept
   only under CC BY, CC BY-SA or CC0. Otherwise the paper is parsed transiently, and RIS keeps derived evidence and
   the source hash.
8. **Access scopes** (global, team, personal) are columns on every shareable row, and every query path filters on
   them: SQL, vector, graph, cache and downloads. Network location, LAN or Tailscale, never grants access.

## Consequences

- The database server is a new runtime dependency: PostgreSQL 18, because Homebrew's pgvector is built only
  for 18 and 19 (installed from Homebrew; the shared Python environment gains
  only a pure database driver, after a dry-run impact check).
- P4.04 (PostgreSQL persistence) and P4.05 and P4.06 (retrieval) are delivered earlier by V2 tasks P4.13 and P4.15.
  They pass on the same evidence once their own dependencies pass.
- Bulk e-print caching is no longer the default for new papers.

## Open decisions (owner)

- The email address for OpenAlex's free key and Crossref's polite pool. None is sent without approval.
- An OpenReview account; use of a GitHub token by a shared server.
- Public (non-LAN) deployment, HTTPS exposure and any paid cloud resources.
