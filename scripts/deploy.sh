#!/usr/bin/env bash
set -euo pipefail

ENV_TARGET="${1:-staging}"   # staging | prod
IMAGE_TAR="${2:-}"           # опціональний шлях до .tar.gz архіву
SHA_FILE="${3:-}"            # опціональний шлях до .sha256
FAIL_V2="${FAIL_V2:-false}"  # вмикати лише для експерименту на v2 у prod

if [[ -n "$IMAGE_TAR" ]]; then
  if [[ -n "$SHA_FILE" ]]; then
    sha256sum -c "$SHA_FILE"
  fi
  docker load < "$IMAGE_TAR"
fi

export V2_FAIL_CONFIRMATION="$FAIL_V2"

if [[ "$ENV_TARGET" == "staging" ]]; then
  docker compose -f infra/docker-compose.yml up -d submissions-staging
  curl -sf http://127.0.0.1:8080/health > /dev/null
  curl -sf -X POST http://127.0.0.1:8080/submissions \
    -H "Content-Type: application/json" \
    -d '{"group_code":"SE-01","submission_key":"staging-deploy-smoke-001"}'
  echo ""
elif [[ "$ENV_TARGET" == "prod" ]]; then
  docker compose -f infra/docker-compose.yml up -d submissions-v1 submissions-v2 prometheus
  curl -sf http://127.0.0.1:8081/health > /dev/null
  curl -sf http://127.0.0.1:8082/health > /dev/null
else
  echo "Usage: $0 <staging|prod> [image.tar.gz] [image.tar.gz.sha256]" >&2
  exit 1
fi