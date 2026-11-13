# PostgreSQL database
tags: postgresql, postgres, portgresql, postgre, psql, pgvector
detect: docker-compose.yml:postgres
tools: psql
scaffold: docker run -d --name {name}-db -e POSTGRES_PASSWORD=change-me -p 5432:5432 postgres:16
verify:

## Schema & data
- Every table: id (bigint identity or uuid v7), created_at/updated_at timestamptz default now(); tenant_id on every row for SaaS (+ row-level security or always-filtered queries).
- Money as numeric(12,2) (or integer paisa), never float; text + CHECK constraints or enums for status; foreign keys ON DELETE RESTRICT by default; soft delete (deleted_at) only where history matters.
- Migrations only (Prisma/Drizzle/Alembic/Flyway/EF/sqlc+goose) — never hand-edit production schema; each migration reversible.

## Performance
- Index every foreign key and every column used in WHERE/ORDER BY on big tables; composite index in the order of the filter (tenant_id, status, created_at desc); partial indexes for "active" rows; GIN for jsonb/full-text, pg_trgm for fuzzy search (Bangla names too).
- EXPLAIN (ANALYZE) slow queries; remove N+1 by joins/batched IN queries; keyset pagination for long lists.
- Connection pooling: PgBouncer (transaction mode) or the driver pool; keep pool size small (≈ CPU×2) per app instance.
- VACUUM/autovacuum on; backups: pg_dump daily + WAL/PITR for important data; test restore.

## Security
- App user with least privilege (no superuser); parameterised queries only; sensitive columns encrypted (pgcrypto or app-level) — phone/NID/tokens; TLS (sslmode=require) for remote DBs.
