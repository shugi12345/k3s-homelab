#!/usr/bin/env bash
#
# 00-install-k3s.sh — Install k3s (single-node) and wire up kubeconfig.
#
# k3s ships its own containerd, so mock images built with Docker are imported
# directly into that runtime later (see 02-build-mocks.sh) — no registry needed.
#
set -euo pipefail

K3S_VERSION="${K3S_VERSION:-}"   # e.g. v1.30.2+k3s1 ; empty = latest stable

echo "==> Installing k3s ..."
if command -v k3s >/dev/null 2>&1; then
  echo "    k3s already installed: $(k3s --version | head -n1)"
else
  # --write-kubeconfig-mode 644 so a non-root user can read the kubeconfig.
  if [ -n "${K3S_VERSION}" ]; then
    curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION="${K3S_VERSION}" \
      sh -s - --write-kubeconfig-mode 644
  else
    curl -sfL https://get.k3s.io | sh -s - --write-kubeconfig-mode 644
  fi
fi

echo "==> Waiting for k3s node to be Ready ..."
until k3s kubectl get nodes 2>/dev/null | grep -q ' Ready '; do
  sleep 3
done

echo "==> Exporting kubeconfig to ~/.kube/config ..."
mkdir -p "${HOME}/.kube"
cp /etc/rancher/k3s/k3s.yaml "${HOME}/.kube/config"
# k3s writes the server as 127.0.0.1:6443 which is what we want for local use.
chmod 600 "${HOME}/.kube/config"
export KUBECONFIG="${HOME}/.kube/config"

echo "==> Ensuring a standalone kubectl is available ..."
if ! command -v kubectl >/dev/null 2>&1; then
  echo "    kubectl not found; creating a wrapper that calls 'k3s kubectl'."
  sudo ln -sf "$(command -v k3s)" /usr/local/bin/kubectl 2>/dev/null || true
fi

echo "==> Cluster info:"
k3s kubectl get nodes -o wide

echo ""
echo "k3s install complete. Run: export KUBECONFIG=\$HOME/.kube/config"
