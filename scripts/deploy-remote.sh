#!/usr/bin/env bash
# Runs on the test host. deploy-test.yml sends it over SSH, after the exported configuration.
set -euo pipefail

cd avo

printf '%s' "$REGISTRY_TOKEN" | docker login ghcr.io --username "$REGISTRY_USER" --password-stdin
trap 'docker logout ghcr.io >/dev/null' EXIT
unset REGISTRY_TOKEN

# This script is read from standard input, so no command may read from it.
docker compose pull --quiet </dev/null
docker compose up --detach --no-build --remove-orphans </dev/null

health_url="http://127.0.0.1:${WEB_PORT:-8080}/api/health"
for _ in $(seq 1 30); do
    if health="$(curl --fail --silent --max-time 5 "$health_url" </dev/null)" &&
        [[ "$health" == *"\"version\":\"$DEPLOY_SHA\""* ]]; then
        echo "Deployed and healthy: $health"
        exit 0
    fi
    sleep 4
done

echo "The application did not report version $DEPLOY_SHA in time." >&2
docker compose ps </dev/null >&2
docker compose logs --tail 50 api </dev/null >&2
exit 1
