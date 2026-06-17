# CLAUDE.md — k3s DevOps Homelab

## "Run the homelab" — what to do

This stack is normally **already installed** on host `vulcan`. "Run the homelab"
means: bring it to a healthy state, then hand the user a list of working links.
Do **not** blindly re-run the install scripts. Work state-aware:

1. **Check what's already there** (don't assume a fresh install):
   ```bash
   export KUBECONFIG="$HOME/.kube/config"
   kubectl get nodes
   kubectl get pods -A
   helm list -A
   ```
2. **If k3s/pods are missing**, install from scratch in order:
   `scripts/00-install-k3s.sh` → `01-install-helm.sh` → `02-build-mocks.sh` →
   `03-deploy-all.sh`. (`helmfile` is NOT on PATH by default; `01` installs it.)
3. **If pods exist but some are unhealthy**, fix in place rather than redeploy
   (see Recovery below).
4. **Start the port-forwards and print the links** (see Links below).

### Lite stack only — do NOT deploy Jenkins or Artifactory-OSS
RAM on `vulcan` is tight (~1.6 GiB free). Only the lite stack runs comfortably:
k3s + Keycloak + ArgoCD + Gitea + both mocks + demo. **Jenkins and
Artifactory-OSS are intentionally NOT deployed** even though `helmfile.yaml`
lists them. If running helmfile, only apply the lite releases.

Expected healthy pods (all `1/1 Running`): keycloak (+postgresql), argocd (6
pods), gitea (+postgresql), jira-mock, artifactory-mock, demo, plus kube-system
coredns + local-path-provisioner.

## Recovery (common post-restart issues)

- **Pods crashloop with `dial 10.43.0.1:443 i/o timeout` after the host changed
  networks** (DHCP/WiFi IP changes): the apiserver advertises a dead node IP.
  Fix: `sudo systemctl restart k3s` (re-detects the current default-route IP).
- **gitea pod stuck `0/1` on the `configure-gitea` init-container BackOff right
  after a k3s/host restart**: transient — postgres wasn't ready yet. It
  self-recovers in 1–2 min; just poll until `1/1`. Don't redeploy.
- **argocd-server caches OIDC config**: after any Keycloak/issuer change, restart
  it by scaling `0→1` (avoid two pods OOMing).

### SSO / OIDC (Keycloak) — known-good wiring
All three of these were live bugs; keep them correct:
- **Browser-reachable issuer.** Every OIDC issuer/discovery URL must resolve from
  BOTH the pod and the host browser. Use `http://10.42.0.1:30084/realms/devops`
  (cni0 gw + Keycloak NodePort). The in-cluster DNS name
  `keycloak.keycloak.svc.cluster.local` makes the browser redirect fail with
  "can't find site". Gitea's value lives in `gitea.oauth[].autoDiscoverUrl` in
  `helm-values/gitea.yaml`; the chart's `configure-gitea` init container rewrites
  the DB login_source from that value on EVERY boot, so a live
  `gitea admin auth update-oauth` is reverted on restart — fix the values file +
  `helm upgrade gitea`, not the DB/CLI.
- **ArgoCD serves plain HTTP** (`server.insecure: true`). Port-forward to the
  service's **http port 80** and browse `http://localhost:8080` — NOT 443/https.
- **Realm must define the `email` + `profile` client scopes.** The imported
  `realm-export.json` historically shipped only `groups`, so Keycloak rejected
  `profile`/`email` with `invalid_scope` and SSO broke for gitea AND argocd. The
  export now defines them as default scopes; if a fresh import regresses, recreate
  them via the admin API and assign as default-client-scopes to gitea + argocd.

See also the auto-memory notes `deploy-environment-gotchas` and
`homelab-sso-oidc-gotchas` for the full list (snap-docker DNS, bitnamilegacy
images, sudo-is-not-passwordless, etc.).

## Links (start port-forwards, then hand these to the user)

Keycloak is exposed via NodePort **30084** (no forward needed). The rest are
ClusterIP — start background port-forwards. Run them under one supervisor so
they survive the shell exiting:

First kill any stale forwards in a SEPARATE command (`pkill -f "port-forward
--address"`) — do NOT put that pkill in the same script that starts them, or its
own command line matches the pattern and it kills its own shell. Then start the
supervisor (note argocd → **80**, not 443):
```bash
export KUBECONFIG="$HOME/.kube/config"
kubectl port-forward --address 127.0.0.1 svc/argocd-server     -n argocd           8080:80   >/tmp/pf-argocd.log 2>&1 &
kubectl port-forward --address 127.0.0.1 svc/gitea-http        -n gitea            3000:3000 >/tmp/pf-gitea.log 2>&1 &
kubectl port-forward --address 127.0.0.1 svc/jira-mock         -n jira-mock        8082:8080 >/tmp/pf-jira.log  2>&1 &
kubectl port-forward --address 127.0.0.1 svc/artifactory-mock  -n artifactory-mock 8085:8080 >/tmp/pf-artif.log 2>&1 &
kubectl port-forward --address 127.0.0.1 svc/oauth2-proxy      -n devops-portal    4180:4180 >/tmp/pf-portal.log 2>&1 &
wait
```
Launch that block with the Bash tool's `run_in_background: true` (a plain `&`
inside a normal Bash call gets killed when the tool returns). Forwards to a
service drop when their backing pod is replaced (e.g. a gitea rollout) — just
restart the supervisor.

| Service          | URL                              | Login                        |
|------------------|----------------------------------|------------------------------|
| Keycloak admin   | http://localhost:30084           | admin / admin                |
| ArgoCD           | http://localhost:8080            | SSO via Keycloak (or admin / admin123) |
| Gitea            | http://localhost:3000            | SSO via Keycloak (or gitea_admin / gitea_admin123) |
| DevOps Portal    | http://localhost:4180            | SSO via Keycloak (admin / admin or developer / developer) |
| Jira mock (API)  | http://localhost:8082/docs       | —                            |
| Artifactory mock | http://localhost:8085/docs       | —                            |

Realm `devops` test users: admin/admin, developer/developer, viewer/viewer.
The OIDC issuer used in-cluster is `http://10.42.0.1:30084/realms/devops`
(cni0 gateway — stable across host IP changes; don't change it to the DHCP IP).
