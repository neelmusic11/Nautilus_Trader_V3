---
title: Ingest — database schema and migrations
category: process
date: 2026-05-17
purpose: Template for ingesting postgres/init/*.sql and migration files
---

# Database schema / migration ingestion process

## STEP 1 — Pre-read
Read `Obsidian_Knowledgebase/wiki/_index.md` and `wiki/database/relationships.md`.
List all existing code module pages that interact with the database.

## STEP 2 — Per table: `wiki/database/tables/[table-name].md`

Frontmatter:
```yaml
---
title: [table_name] table
category: db-table
source-file: ../../../../postgres/init/[schema-file.sql]
date: 2026-05-17
language: sql
status: active
linked-code: []
linked-db: []
---
```

Sections:
- **Source** — wikilink to schema file
- **Purpose** — one precise sentence (what real-world concept this table represents)
- **Schema** — `| Column | Type | Nullable | Default | Constraint | Purpose |`
- **Financial precision audit** — every monetary/price/quantity column:
  - `NUMERIC/DECIMAL` → ✓ correct
  - `FLOAT/REAL/DOUBLE` → `⚠️ CRITICAL: float precision risk`
  - Note the scale (e.g. `NUMERIC(18,8)`)
- **Indexes** — `| Index name | Columns | Type | Purpose |`
- **Foreign keys** — `| Column | References | On delete | On update |`
- **Access patterns** — written by / read by (with `[[module wiki page]]` links), common queries
- **Retention policy** — append-only? TTL? Delete conditions?

## STEP 3 — Per migration: `wiki/database/migrations/[migration-id].md`
- What changed (tables/columns/indexes added/altered/dropped)
- Why (from commit message or context)
- Before → after state
- Data transformation (if any)
- Rollback procedure
- Financial precision impact (did any financial column's type or scale change?)

## STEP 4 — Update `wiki/database/relationships.md`
Full ER map: every FK relationship, every many-to-many junction, denormalisation notes.

## STEP 5 — Link back to code
- Add table wiki page to module's `linked-db:` frontmatter
- Add module wiki page to table's `linked-code:` frontmatter

## STEP 6 — Update
- `wiki/moc/data-map.md`
- `wiki/_index.md` and `wiki/_log.md`
