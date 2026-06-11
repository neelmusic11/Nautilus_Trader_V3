FROM postgres:16-alpine@sha256:4e6e670bb069649261c9c18031f0aded7bb249a5b6664ddec29c013a89310d50

# pgbackrest version is intentionally not pinned — Alpine apk tracks recent
# 2.x releases, all of which are PG 16 compatible. If reproducibility
# becomes a concern, pin via `pgbackrest=2.X-rN` after running
# `apk search pgbackrest` to confirm available versions.
RUN apk add --no-cache pgbackrest
