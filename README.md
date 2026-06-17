# k3s DevOps Homelab

A self-contained, GitOps-ready DevOps stack on a single-node [k3s](https://k3s.io)
cluster. Real, free/OSS tools are deployed where they exist; the one service with
no free self-hosted option (Jira) is replaced by a faithful API mock.

## Stack

| Component    | Role                  | How it runs                          |
|--------------|-----------------------|--------------------------------------|
| Keycloak     | SSO / OIDC provider   | `bitnami/keycloak` (deployed first)  |
| ArgoCD       | GitOps CD             | `argo/argo-cd` + OIDC                 |
| Gitea        | Git hosting           | `gitea-charts/gitea` + OAuth2        |
| Jenkins      | CI                    | `jenkins/jenkins` + oic-auth (JCasC) |
| Artifactory  | Artifact repository   | `jfrog/artifactory-oss` + OIDC       |
| Jira (mock)  | Issue tracker API     | FastAPI mock (no free self-hosted)   |
| Artifactory mock | Fallback artifact API | FastAPI mock (if OSS too heavy)  |

All services authenticate against the Keycloak **`devops`** realm. The in-cluster
issuer URL embedded everywhere is:

```
http://keycloak.keycloak.svc.cluster.local/realms/devops
```

## Layout

```
scripts/        00-install-k3s · 01-install-helm · 02-build-mocks · 03-deploy-all
namespaces.yaml 8 namespaces (incl. demo)
helmfile.yaml   5 Helm releases (keycloak gated first via `needs`)
helm-values/    per-service values, OIDC pre-wired
keycloak/       realm-export.json + configure-realm.sh
mock-services/  jira/ and artifactory/ FastAPI apps + Dockerfiles + k8s manifests
demo-project/   Flask app + tests + Dockerfile + Jenkinsfile + Helm chart + ArgoCD App
```

## Quick start

```bash
scripts/00-install-k3s.sh       # k3s + kubeconfig
scripts/01-install-helm.sh      # helm, helmfile, chart repos
scripts/02-build-mocks.sh       # build + side-load mock images into k3s
scripts/03-deploy-all.sh        # namespaces -> helmfile -> realm import -> mocks
```

`03-deploy-all.sh` deploys Keycloak first, waits for it, imports the realm, then
brings up everything else and the mocks.

## Verify

```bash
kubectl get pods -A                         # all Running

# Keycloak admin (admin/admin) + realm
kubectl port-forward svc/keycloak -n keycloak 8084:80

# Per-service SSO logins
kubectl port-forward svc/argocd-server -n argocd 8080:443
kubectl port-forward svc/gitea-http    -n gitea  3000:3000
kubectl port-forward svc/jenkins       -n jenkins 8081:8080
kubectl port-forward svc/artifactory   -n artifactory 8083:8082

# Mock APIs (Swagger UI at /docs)
kubectl port-forward svc/jira-mock        -n jira-mock        8082:8080
kubectl port-forward svc/artifactory-mock -n artifactory-mock 8085:8080
```

### Test users (realm `devops`)

| User      | Password  | Role      |
|-----------|-----------|-----------|
| admin     | admin     | admin     |
| developer | developer | developer |
| viewer    | viewer    | viewer    |

## Demo pipeline

`demo-project/` is a Flask "hello world" wired through the whole stack. Its
`Jenkinsfile` runs: **Checkout → Test → Build → Push to Artifactory → Create Jira
ticket → Tag → Sync ArgoCD**, and `argocd-app.yaml` deploys the bundled Helm chart
from Gitea into the `demo` namespace via GitOps.

## Notes

- Credentials and OIDC client secrets here are **demo defaults** — rotate them
  before any non-local use.
- The two mocks are side-loaded into k3s containerd (no registry needed).
- The Artifactory mock is a fallback for hardware that can't run the OSS chart;
  it is deployed alongside but the pipeline prefers the real instance when up.
