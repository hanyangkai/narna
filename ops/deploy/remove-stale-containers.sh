#!/usr/bin/env bash
# Remove containers that an interrupted `docker compose up` left behind.
# To replace a container, compose first creates the new one as "<old id>_<name>", then removes the old one
# and renames the new one. If that is cut short, or two deploys overlap, the temporary container stays and
# every later deploy stops with: Conflict. The container name "/<old id>_narna-sandbox" is already in use.
# Only stopped containers of this compose project with such a temporary name are removed. Volumes are kept.
set -euo pipefail
PROJECT="${1:-selfhost}"

docker ps -a \
  --filter "label=com.docker.compose.project=$PROJECT" \
  --filter status=created --filter status=exited \
  --format '{{.ID}} {{.Names}}' |
  { grep -E '^[0-9a-f]+ [0-9a-f]{12}_' || true; } |
  while read -r id name; do
    echo "==> remove leftover container $name"
    docker rm "$id" >/dev/null
  done
