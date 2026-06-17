# Cluster Reference — k3s DevOps Homelab

> Purpose: a single document that **other projects/teams** can read to understand
> what this cluster runs, how to reach each service, how auth works, and how to
> ship an app onto it. For operational/recovery details (restarts, port-forwards,
> known bugs) see `CLAUDE.md`.

## At a glance

| Property        | Value                                                        |
|-----------------|-------------------------------------------------------------|
| Distribution    | k3s `v1.35.x` (single node, host `vulcan`)                   |
| Node role       | `control-plane` (also runs workloads — no dedicated workers) |
| Pod CIDR        | `10.42.0.0/16` (Flannel `cni0` gateway = `10.42.0.1`)        |
| Service CIDR    | `10.43.0.0/16`                                               |
| Ingress         | **None** — access is via NodePort (Keycloak) + port-forward  |
| Storage         | `local-path` provisioner (RWO, node-local PVCs)              |
| GitOps          | ArgoCD watches a Gitea repo and deploys the `demo` app       |
| SSO             | Keycloak (OIDC), realm **`devops`**                          |

> **RAM constraint:** the host runs a **lite stack only**. Keycloak, ArgoCD,
> Gitea, the two mocks, and the demo app run; **Jenkins and Artifactory-OSS are
> intentionally NOT deployed** (they're in `helmfile.yaml` but excluded). The
> Jira/Artifactory *mocks* below replace the heavyweight originals.

## What's running

| Component         | Namespace          | In-cluster Service DNS                          | Port  | Notes                          |
|-------------------|--------------------|------------------------------------------------|-------|--------------------------------|
| Keycloak          | `keycloak`         | `keycloak.keycloak.svc.cluster.local`          | 80    | Also **NodePort 30084**        |
| ArgoCD API/UI     | `argocd`           | `argocd-server.argocd.svc.cluster.local`       | 80    | **HTTP only** (`insecure`)     |
| Gitea (HTTP)      | `gitea`            | `gitea-http.gitea.svc.cluster.local`           | 3000  | headless svc (ClusterIP None)  |
| Gitea (SSH)       | `gitea`            | `gitea-ssh.gitea.svc.cluster.local`            | 22    | git over SSH                   |
| Jira mock         | `jira-mock`        | `jira-mock.jira-mock.svc.cluster.local`        | 8080  | FastAPI                        |
| Artifactory mock  | `artifactory-mock` | `artifactory-mock.artifactory-mock.svc...`     | 8080  | FastAPI                        |
| demo app          | `demo`             | `demo.demo.svc.cluster.local`                  | 80    | deployed by ArgoCD             |

Backing Postgres instances (`keycloak-postgresql`, `gitea-postgresql`) live in
their respective namespaces on port `5432` and are **not** meant for external use.

## How to reach services

### From inside the cluster
Use the Service DNS names above (e.g. another pod calls the Jira mock at
`http://jira-mock.jira-mock.svc.cluster.local:8080`).

### From the host / a browser
Keycloak is on **NodePort 30084**. Everything else is ClusterIP, so start
port-forwards (see `CLAUDE.md` → Links for the supervisor snippet):

| Service          | Local URL                    | Login                                                |
|------------------|------------------------------|------------------------------------------------------|
| Keycloak admin   | http://localhost:30084       | `admin` / `admin`                                    |
| ArgoCD           | http://localhost:8080        | SSO, or `admin` / `admin123`                          |
| Gitea            | http://localhost:3000        | SSO, or `gitea_admin` / `gitea_admin123`             |
| Jira mock        | http://localhost:8082/docs   | none (open API)                                       |
| Artifactory mock | http://localhost:8085/docs   | none (open API)                                       |

## Authentication (SSO / OIDC)

- **Provider:** Keycloak, realm **`devops`**.
- **Issuer (use this everywhere):** `http://10.42.0.1:30084/realms/devops`
  This URL resolves from **both** pods and the host browser and is **stable
  across host IP changes** (it's the `cni0` gateway + Keycloak NodePort). Do NOT
  use `keycloak.keycloak.svc.cluster.local` for browser-facing OIDC flows — the
  browser can't resolve cluster DNS.
- **Discovery:** `http://10.42.0.1:30084/realms/devops/.well-known/openid-configuration`
- **Test users** (username / password): `admin` / `admin`, `developer` /
  `developer`, `viewer` / `viewer`.
- **Registered OIDC clients:** `gitea`, `argocd` (each with the `email`,
  `profile`, and `groups` scopes as defaults).

### Adding a new OIDC client for your project
1. Create a `confidential` client in the `devops` realm (Keycloak admin console
   or admin REST API), with your app's redirect URI.
2. Request scopes `openid email profile` (and `groups` if you need role mapping).
3. Point your app's issuer/discovery at the issuer URL above.
4. Gotcha: Gitea-style "username collides with a reserved name" — the Keycloak
   `admin` user maps to Gitea's reserved `admin`; it is pre-linked to the existing
   `gitea_admin` account. Pick non-reserved usernames for new SSO identities.

## Mock service APIs

These mimic the real products closely enough for CI/CD wiring and integration
tests. Both expose Swagger UI at `/docs` and a `/health` endpoint.

### Jira mock (`jira-mock:8080`) — Jira REST API v2 subset
```
GET  /rest/api/2/myself
GET  /rest/api/2/project
POST /rest/api/2/project
POST /rest/api/2/issue
GET  /rest/api/2/issue/{key}
PUT  /rest/api/2/issue/{key}
GET  /rest/api/2/issue/{key}/transitions
POST /rest/api/2/issue/{key}/transitions
GET  /rest/api/2/search
GET  /rest/api/2/issuetype | /priority | /status
```

### Artifactory mock (`artifactory-mock:8080`) — Artifactory REST API subset
```
GET  /artifactory/api/system/ping
GET  /artifactory/api/repositories
PUT  /artifactory/api/repositories/{key}      # create repo
GET  /artifactory/api/storage/{repo}/{path}   # item metadata
POST /artifactory/api/search/artifact
PUT  /artifactory/{repo}/{path}               # upload artifact
GET  /artifactory/{repo}/{path}               # download artifact
```

> These are in-memory mocks — data does **not** persist across pod restarts.

## GitOps / how to deploy an app here

The cluster follows a **Git → ArgoCD → cluster** flow, demonstrated by the
`demo` app (`demo-project/` in this repo):

1. **Code + Helm chart** live in a Gitea repo (`demo-project/chart/` is the
   reference: a minimal Deployment + Service chart with `values.yaml`).
2. **Build** the container image (`demo-project/Dockerfile`). On this single node,
   images are built locally and made available to k3s' containerd (see
   `scripts/02-build-mocks.sh` for the pattern; there is no external registry —
   the Artifactory mock does not store real layers).
3. **Register an ArgoCD Application** pointing at the chart path in Gitea
   (`demo-project/argocd-app.yaml` is the template). ArgoCD syncs it into a target
   namespace.
4. ArgoCD reconciles automatically; check status with
   `kubectl get applications -n argocd`.

To add **your** app: create a Gitea repo with a Helm chart, copy
`demo-project/argocd-app.yaml`, repoint `source.repoURL`/`path` and
`destination.namespace`, and `kubectl apply` it. Add the namespace to
`namespaces.yaml` first if it's new.

> A `Jenkinsfile` exists in `demo-project/` for reference, but **Jenkins is not
> deployed** in the lite stack — CI is illustrative only.

## Repository layout

```
helmfile.yaml            # all releases (lite subset is what's actually applied)
helm-values/             # per-release Helm values (argocd, gitea, keycloak, ...)
namespaces.yaml          # namespace definitions
keycloak/                # realm-export.json + configure-realm.sh (realm bootstrap)
mock-services/           # jira & artifactory FastAPI mocks (+ k8s manifests)
demo-project/            # sample app: code, Dockerfile, Helm chart, ArgoCD app
scripts/00..03           # install order: k3s -> helm -> build mocks -> deploy
CLAUDE.md                # operational runbook (recovery, port-forwards, links)
CLUSTER.md               # this file — consumer-facing cluster reference
```

## Quick connectivity test

```bash
export KUBECONFIG="$HOME/.kube/config"
kubectl get nodes                                   # node Ready?
kubectl get pods -A                                 # all 1/1 Running?
kubectl get applications -n argocd                  # demo Synced/Healthy?
curl -s http://10.42.0.1:30084/realms/devops/.well-known/openid-configuration | head -c 200
```
