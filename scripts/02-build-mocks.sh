#!/usr/bin/env bash
#
# 02-build-mocks.sh — Build the FastAPI mock images and load them into k3s.
#
# k3s uses its own containerd instance, so a Docker-built image must be exported
# as a tarball and imported with `k3s ctr images import`. This avoids standing up
# a registry just for two tiny mocks.
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"

JIRA_IMAGE="jira-mock:latest"
ARTIFACTORY_IMAGE="artifactory-mock:latest"

build_and_import() {
  local context="$1" image="$2"
  echo "==> Building ${image} ..."
  docker build -t "${image}" "${context}"

  echo "==> Importing ${image} into k3s containerd ..."
  local tar
  tar="$(mktemp --suffix=.tar)"
  docker save "${image}" -o "${tar}"
  # Use sudo because /run/k3s/containerd is root-owned.
  sudo k3s ctr images import "${tar}"
  rm -f "${tar}"
}

build_and_import "${ROOT}/mock-services/jira"        "${JIRA_IMAGE}"
build_and_import "${ROOT}/mock-services/artifactory" "${ARTIFACTORY_IMAGE}"

echo ""
echo "==> Images present in k3s:"
sudo k3s ctr images ls | grep -E 'jira-mock|artifactory-mock' || true

echo ""
echo "Mock images built and imported."
