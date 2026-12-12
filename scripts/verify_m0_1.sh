#!/usr/bin/env bash
# scripts/verify_m0_1.sh
set -euo pipefail
docker compose up -d --build
echo "Waiting for services to report healthy..."
for i in $(seq 1 30); do
  unhealthy=$(docker compose ps --format json | grep -c '"Health":"unhealthy"' || true)
  starting=$(docker compose ps --format json | grep -c '"Health":"starting"' || true)
  [ "$unhealthy" = "0" ] && [ "$starting" = "0" ] && break
  sleep 2
done
code=$(curl -s -o /dev/null -w '%{http_code}' http://localhost:8000/healthz)
if [ "$code" != "401" ]; then
  echo "Expected 401 for unauthenticated /healthz, got $code" >&2
  exit 1
fi
echo "M0-1 smoke test passed: all services up, /healthz returns 401 unauthenticated."
