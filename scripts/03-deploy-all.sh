#!/usr/bin/env bash
#
# 03-deploy-all.sh — Deploy the full DevOps stack onto k3s.
#
# Order matters: Keycloak first (its OIDC issuer URL is referenced by every other
# service), then the Helm releases via helmfile, then the realm import, then the
# mock services.
#
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export KUBECONFIG="${KUBECONFIG:-${HOME}/.kube/config}"

echo "==> [1/5] Creating namespaces ..."
kubectl apply -f "${ROOT}/namespaces.yaml"

echo "==> [2/5] Applying Helm releases via helmfile ..."
# helmfile installs keycloak first (declared with needs/order in helmfile.yaml),
# then argocd, gitea, jenkins, artifactory.
helmfile -f "${ROOT}/helmfile.yaml" apply --suppress-diff

echo "==> [3/5] Waiting for Keycloak to be ready ..."
kubectl rollout status statefulset/keycloak -n keycloak --timeout=600s \
  || kubectl rollout status deployment/keycloak -n keycloak --timeout=600s

echo "==> Importing the 'devops' realm into Keycloak ..."
"${ROOT}/keycloak/configure-realm.sh"

echo "==> [4/5] Deploying mock services ..."
kubectl apply -f "${ROOT}/mock-services/jira/k8s/"
# The artifactory mock is a fallback; deploy it too so it is available if the
# OSS chart is disabled or fails on constrained hardware.
kubectl apply -f "${ROOT}/mock-services/artifactory/k8s/"

echo "==> [5/5] Waiting for mock rollouts ..."
kubectl rollout status deployment/jira-mock        -n jira-mock        --timeout=180s
kubectl rollout status deployment/artifactory-mock -n artifactory-mock --timeout=180s

echo ""
echo "==> All workloads:"
kubectl get pods -A

cat <<'EOF'

Deploy complete. Port-forward cheatsheet:

  Keycloak     kubectl port-forward svc/keycloak          -n keycloak    8084:80
  ArgoCD       kubectl port-forward svc/argocd-server      -n argocd      8080:443
  Gitea        kubectl port-forward svc/gitea-http         -n gitea       3000:3000
  Jenkins      kubectl port-forward svc/jenkins            -n jenkins     8081:8080
  Artifactory  kubectl port-forward svc/artifactory        -n artifactory 8083:8082
  Jira mock    kubectl port-forward svc/jira-mock          -n jira-mock   8082:8080
  Artif. mock  kubectl port-forward svc/artifactory-mock   -n artifactory-mock 8085:8080
EOF
