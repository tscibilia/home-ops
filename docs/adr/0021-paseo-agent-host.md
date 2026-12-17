# Host the Paseo agent daemon in-cluster with scoped credentials

**Status:** accepted
**Date:** 2026-11-18
**Amended:** 2026-11-20 (least-privilege kubeconfig), 2026-12-10 (per-workspace toolchain), 2026-12-11 (dropped the stale "required" wording for mise-ensure), 2026-12-16 (pod delete, workload scaling, ExternalSecret and kopiur reconcile)
**Replaces:** the Paseo architecture, Talos-credential, and kubeconfig ADRs of 2026-11 (#5001, #5003, #5027, #5044)

Paseo is a daemon plus clients: the Windows app, the Linux app, the browser UI, and the phone all attach to one host. A WSL daemon dies with the workstation; the cluster daemon stays up and gives every client the same sessions and worktrees.

## Decision

- Run Paseo in the `ai` namespace on a `ceph-ssd` PVC. `/home/paseo` holds daemon state and is backed up by kopiur; `/workspace` holds git clones and worktrees and is not backed up.
- Build a child image from `ghcr.io/getpaseo/paseo` in a standalone `tscibilia/containers` repo. It bakes the agent runtimes (OMP, OpenCode), Bun, `mise`, the akeyless CLI, the third-party agent skills, and the secret guards; it does not bake the home-ops toolchain. The base image's Node runs the daemon, and an `mise-ensure` plugin wraps every agent and terminal launch to trust and install the repository's `.mise.toml` pins into `MISE_DATA_DIR` on the `paseo` PVC.
- Pin third-party Paseo plugins in `plugins.json`; a `postStart` hook starts the installer detached (log to the container's stdout via `/proc/1/fd/1`) and fails closed if `mise-ensure` is not running after ~120s. Pins land asynchronously after the daemon is up, so readiness does not wait for them.
- Expose the daemon on `envoy-internal` at `paseo.${SECRET_DOMAIN}` with Paseo password auth, and enable the relay for off-LAN and phone use. Native clients authenticate over WebSocket; forward auth breaks that path.
- Give the pod its own `paseo` ServiceAccount and a `paseo-agent` ClusterRole: `get`/`list`/`watch` on the cluster and `patch`/`update` on Flux resources, plus `delete` on pods, `patch`/`update` on the `apps` scale subresources, `patch`/`update` on ExternalSecrets, and `create` on kopiur `Snapshot`/`Restore` objects. The core group is enumerated because RBAC has no deny rules; every other group is wildcarded. **Secrets and ConfigMaps are not readable.** The kubeconfig points `tokenFile` and `certificate-authority` at the projected service-account files, so kubelet rotates the token.
- A `paseo-kopiur-guard` ValidatingAdmissionPolicy denies that ServiceAccount's kopiur objects mover overrides, repository credential projection, and `Restore` `target.streamExec`. Those fields would let the SA run an arbitrary argv in a Pod (reading env and mounted Secrets) or reach the repository credential.
- Give the pod Talos `os:admin` through a `talos.dev/v1alpha1` `ServiceAccount` named `paseo-talosconfig`, projected next to the kubeconfig. `os:reader` cannot run `apply-config`.
- Link `kubeconfig` and `talosconfig` at each worktree root through the `worktree.setup` hook in the tracked `paseo.json`; `.mise.toml` points `KUBECONFIG`/`TALOSCONFIG` there.
- Sign commits with a dedicated SSH signing key on the `obi-pod-kenobi` machine user, push with its fine-grained PAT, and require a signed PR through the branch ruleset. The bot has no bypass.
- Derive the memini namespace from each repository's git remote/toplevel; do not set `MEMINI_NAMESPACE`.

## Why

A human prompt is not a boundary when the agent writes the code being approved. The earlier `tools.approval.eval: prompt` guard prompted on every `eval` call, could not be granted for a session, did not cover `bash` (`kubectl get secret` ran free), and did not cover subagents (they run headless, so a prompt fails or is skipped). RBAC is the boundary; the `secret-guard` pre-hook is defense in depth, not the boundary.

## Considered options

- **Cluster-admin kubeconfig.** Rejected: a prompt injection or malicious dependency reads it and takes over the cluster.
- **Read-only ServiceAccount.** Rejected: it cannot repair the cluster, which is the point of the host.
- **`os:reader` only.** Rejected: `just talos apply-node` calls `apply-config`.
- **Render a talosconfig from the aKeyless CA.** Rejected: it means signing an `os:admin` client certificate from the CA key inside the pod, where an agent can read it.
- **Copy the operator's talosconfig into aKeyless.** Rejected: a static long-lived credential and a second copy of a cluster-wide secret.
- **Forward auth or OIDC.** Rejected: the native clients authenticate to the daemon over WebSocket.

## Consequences

- Blast radius is cluster read, Flux writes, pod delete, workload scaling, ExternalSecret reconcile, kopiur snapshot/restore, and Talos `os:admin` (reboot, reset, reconfigure any node). Treat the host as a privileged operator workstation, not a sandbox.
- Secret metadata inspection from the pod is gone; operators inspect from a workstation or a temporary elevated kubeconfig. On the other hand, `prune-pods`, `scale`, `sync es`, `kopiur snapshot`, and `kopiur restore` work from the pod; `restore` still scales the workload to 0 and overwrites the target PVC from the newest snapshot, which is the point of the recipe. `apply-ks`, `delete-ks`, `node-shell`, `browse-pvc`, `restart-network`, arbitrary `annotate`, and `exec`/`port-forward` still need elevation. Tier 2 pod create/exec/attach/portforward stays deferred (see `docs/context/apps.md`).
- New API groups installed later are unreadable until added to the ClusterRole; the core group is explicit for this reason.
- Worktree creation depends on the `paseo.json` hook. A checkout without it reaches neither Kubernetes nor Talos.
- The image is a maintained artifact; Renovate bumps Paseo, OpenCode, OMP, and Bun. Tool versions are per repository, so image and workspace pins cannot drift.
- The first open of a repository on a fresh PVC blocks on `mise install`; later opens reuse the PVC. A repository without a `.mise.toml` gets only the image baseline, and a tool that is neither pinned nor part of the image baseline is a hard error: mise does not auto-install or fall back to a system binary.
- The wrap applies to providers that declare `launchWrap` (OMP and OpenCode); a provider without it fails to open rather than running unwrapped.
- A plugin pin bump is a GitOps change and needs review: plugins run unsandboxed, and the installer replaces the installed revision on the next start.
- `/workspace` is disposable. Only `/home/paseo` is backed up; repos are recoverable from GitHub. Clone and PVC caveats live in `docs/context/apps.md`.
