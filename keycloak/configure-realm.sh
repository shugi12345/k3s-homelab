#!/usr/bin/env bash
#
# configure-realm.sh — Import the 'devops' realm into a running Keycloak.
#
# Talks to the Keycloak admin REST API. By default it reaches Keycloak through a
# temporary kubectl port-forward so it works from a workstation; set
# KEYCLOAK_URL to target an already-reachable instance instead.
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
REALM_FILE="${ROOT}/keycloak/realm-export.json"

KEYCLOAK_NS="${KEYCLOAK_NS:-keycloak}"
KEYCLOAK_SVC="${KEYCLOAK_SVC:-keycloak}"
ADMIN_USER="${KEYCLOAK_ADMIN_USER:-admin}"
ADMIN_PASS="${KEYCLOAK_ADMIN_PASS:-admin}"
LOCAL_PORT="${LOCAL_PORT:-8084}"

PF_PID=""
cleanup() { [ -n "${PF_PID}" ] && kill "${PF_PID}" 2>/dev/null || true; }
trap cleanup EXIT

if [ -z "${KEYCLOAK_URL:-}" ]; then
  echo "==> Port-forwarding svc/${KEYCLOAK_SVC} (${KEYCLOAK_NS}) -> localhost:${LOCAL_PORT} ..."
  kubectl port-forward "svc/${KEYCLOAK_SVC}" -n "${KEYCLOAK_NS}" "${LOCAL_PORT}:80" >/dev/null 2>&1 &
  PF_PID=$!
  KEYCLOAK_URL="http://localhost:${LOCAL_PORT}"
  # Wait for the forwarded endpoint to answer.
  for _ in $(seq 1 30); do
    if curl -sf "${KEYCLOAK_URL}/realms/master/.well-known/openid-configuration" >/dev/null 2>&1; then
      break
    fi
    sleep 2
  done
fi

echo "==> Requesting admin token from ${KEYCLOAK_URL} ..."
TOKEN="$(curl -sf -X POST \
  "${KEYCLOAK_URL}/realms/master/protocol/openid-connect/token" \
  -H "Content-Type: application/x-www-form-urlencoded" \
  -d "client_id=admin-cli" \
  -d "grant_type=password" \
  -d "username=${ADMIN_USER}" \
  -d "password=${ADMIN_PASS}" | jq -r .access_token)"

if [ -z "${TOKEN}" ] || [ "${TOKEN}" = "null" ]; then
  echo "ERROR: could not obtain admin token" >&2
  exit 1
fi

# Idempotent: delete an existing 'devops' realm first, then (re)create it.
echo "==> Removing any existing 'devops' realm ..."
curl -s -o /dev/null -X DELETE "${KEYCLOAK_URL}/admin/realms/devops" \
  -H "Authorization: Bearer ${TOKEN}" || true

echo "==> Importing realm from ${REALM_FILE} ..."
HTTP_CODE="$(curl -s -o /dev/null -w '%{http_code}' -X POST \
  "${KEYCLOAK_URL}/admin/realms" \
  -H "Authorization: Bearer ${TOKEN}" \
  -H "Content-Type: application/json" \
  --data-binary "@${REALM_FILE}")"

if [ "${HTTP_CODE}" = "201" ]; then
  echo "==> Realm 'devops' imported successfully."
else
  echo "ERROR: realm import returned HTTP ${HTTP_CODE}" >&2
  exit 1
fi

echo ""
echo "Realm ready. Issuer URL for in-cluster clients:"
echo "  http://${KEYCLOAK_SVC}.${KEYCLOAK_NS}.svc.cluster.local/realms/devops"
