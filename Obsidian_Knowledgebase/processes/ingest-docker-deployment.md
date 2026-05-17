---
title: Ingest — Docker and deployment files
category: process
date: 2026-05-17
purpose: Template for ingesting Dockerfiles, docker-compose, env templates, Makefiles
---

# Docker / deployment ingestion process

**Output**: `Obsidian_Knowledgebase/wiki/deployment/[service-name].md`
Include `source-file:` linking to original file.

## DOCKERFILE — extract
- Base image + exact version tag
- Build stages (multi-stage) and purpose of each
- Every `RUN` command — what it does and why
- Files `COPY`ed → `[[wiki pages]]` where they exist
- ENV vars set at build time
- `EXPOSE` ports → service on each
- `ENTRYPOINT` and `CMD`
- `VOLUME` mounts and purpose
- User and permission setup
- Fragile steps → `[deployment risk: reason]`

## DOCKER-COMPOSE — extract per service
- Service name | image or build path | ports | volumes | environment | depends_on | restart policy
- Startup order from `depends_on` → does code handle startup race conditions?
- Networks and which services share them
- Dev-only services that must NOT run in production
- Secrets handling — hardcoded secrets → `[security risk: secret in compose]`

## ENV TEMPLATES (.env.example) — extract
- Every key: purpose | type | example value
- Financial keys (position limits, risk thresholds, API endpoints) — flag
- Secrets (API keys, passwords, tokens) → `🔒 SENSITIVE — use .env, exclude from git`
- Confirm: is the actual `.env` in `.gitignore`?

## Links to add
- Architecture page for the deployed component
- Error cluster pages caused by misconfiguration of this service
- Code module pages for services defined here

## Update
- `wiki/moc/system-map.md` — deployment column for each component
- `wiki/_index.md` and `wiki/_log.md`
