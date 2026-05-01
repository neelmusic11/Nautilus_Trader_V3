FROM postgres:16-alpine

# pgbackrest version is intentionally not pinned — Alpine apk tracks recent
# 2.x releases, all of which are PG 16 compatible. If reproducibility
# becomes a concern, pin via `pgbackrest=2.X-rN` after running
# `apk search pgbackrest` to confirm available versions.
RUN apk add --no-cache pgbackrest
