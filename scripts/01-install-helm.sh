#!/usr/bin/env bash
#
# 01-install-helm.sh — Install Helm 3, the helmfile plugin, and add chart repos.
#
set -euo pipefail

echo "==> Installing Helm 3 ..."
if command -v helm >/dev/null 2>&1; then
  echo "    helm already installed: $(helm version --short)"
else
  curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-3 | bash
fi

echo "==> Installing helm-diff plugin (required by helmfile) ..."
if ! helm plugin list 2>/dev/null | grep -q '^diff'; then
  helm plugin install https://github.com/databus23/helm-diff || true
fi

echo "==> Installing helmfile ..."
if ! command -v helmfile >/dev/null 2>&1; then
  HELMFILE_VERSION="${HELMFILE_VERSION:-0.169.1}"
  ARCH="$(uname -m)"
  case "${ARCH}" in
    x86_64) ARCH=amd64 ;;
    aarch64|arm64) ARCH=arm64 ;;
  esac
  TMP="$(mktemp -d)"
  curl -fsSL -o "${TMP}/helmfile.tar.gz" \
    "https://github.com/helmfile/helmfile/releases/download/v${HELMFILE_VERSION}/helmfile_${HELMFILE_VERSION}_linux_${ARCH}.tar.gz"
  tar -xzf "${TMP}/helmfile.tar.gz" -C "${TMP}" helmfile
  sudo install -m 0755 "${TMP}/helmfile" /usr/local/bin/helmfile
  rm -rf "${TMP}"
else
  echo "    helmfile already installed: $(helmfile --version)"
fi

echo "==> Adding Helm chart repositories ..."
helm repo add argo          https://argoproj.github.io/argo-helm
helm repo add gitea-charts   https://dl.gitea.com/charts/
helm repo add jenkins        https://charts.jenkins.io
helm repo add jfrog          https://charts.jfrog.io
helm repo add bitnami        https://charts.bitnami.com/bitnami

echo "==> Updating repo indexes ..."
helm repo update

echo ""
echo "Helm + helmfile ready."
