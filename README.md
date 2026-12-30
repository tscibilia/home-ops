<div align="center">

<img src="https://avatars.githubusercontent.com/u/61287648?s=200&v=4" align="center" width="144px" height="144px" alt="kubernetes"/>

## Home-Ops Kubernetes Repository

_... managed by Flux, Renovate and GitHub Actions_ :robot:

</div>

<br/>

<div align="center">

[![Talos](https://kromgo.t0m.co/badges/talos_version)](https://talos.dev)&nbsp;&nbsp;
[![K8s](https://kromgo.t0m.co/badges/kubernetes_version)](https://kubernetes.io)&nbsp;&nbsp;
[![Flux](https://kromgo.t0m.co/badges/flux_version)](https://fluxcd.io)&nbsp;&nbsp;
[![Renovate](https://img.shields.io/github/actions/workflow/status/tscibilia/home-ops/renovate.yaml?branch=main&label=&logo=renovatebot&style=for-the-badge&color=blue)](https://github.com/tscibilia/home-ops/actions/workflows/renovate.yaml)

</div>

<div align="center">

[![Home-Internet](https://img.shields.io/endpoint?url=https%3A%2F%2Fhealthchecks.io%2Fb%2F3%2F725515d4-5fdc-41ab-9e25-6c2b90732fb2.shields&style=for-the-badge&logo=ubiquiti&logoColor=white&label=Home%20Internet)](https://status.t0m.co)&nbsp;&nbsp;
[![Alertmanager](https://img.shields.io/endpoint?url=https%3A%2F%2Fhealthchecks.io%2Fb%2F3%2F69edc917-4cd9-491b-ae51-18a25e193964.shields&style=for-the-badge&logo=prometheus&logoColor=white&label=Alertmanager)](https://status.t0m.co)&nbsp;&nbsp;
[![renovate](https://img.shields.io/badge/renovate-enabled-brightgreen?style=for-the-badge&logo=renovatebot&logoColor=white)](https://github.com/renovatebot/renovate)

</div>

<div align="center">

[![Age](https://kromgo.t0m.co/badges/cluster_birth_age)](https://github.com/home-operations/kromgo)&nbsp;&nbsp;
[![Uptime](https://kromgo.t0m.co/badges/cluster_uptime_age)](https://github.com/home-operations/kromgo)&nbsp;&nbsp;
[![Nodes](https://kromgo.t0m.co/badges/cluster_node_count)](https://github.com/home-operations/kromgo)&nbsp;&nbsp;
[![Pods](https://kromgo.t0m.co/badges/cluster_pod_count)](https://github.com/home-operations/kromgo)&nbsp;&nbsp;
[![CPU](https://kromgo.t0m.co/badges/cluster_cpu_usage)](https://github.com/home-operations/kromgo)&nbsp;&nbsp;
[![Memory](https://kromgo.t0m.co/badges/cluster_memory_usage)](https://github.com/home-operations/kromgo)&nbsp;&nbsp;
[![Power](https://kromgo.t0m.co/badges/rack_power_usage)](https://github.com/home-operations/kromgo)&nbsp;&nbsp;
[![Alerts](https://kromgo.t0m.co/badges/cluster_alert_count)](https://github.com/home-operations/kromgo)

</div>

👋 Welcome to my Home Operations repository. This is a mono repository for my home infrastructure and Kubernetes cluster. I try to adhere to Infrastructure as Code (IaC) and GitOps practices using tools like [Ansible](https://www.ansible.com/), [Kubernetes](https://kubernetes.io/), [Flux](https://github.com/fluxcd/flux2), [Renovate](https://github.com/renovatebot/renovate) and [GitHub Actions](https://github.com/features/actions).

---

## 🔎 Support

If you like this project, please consider supporting the work of [onedr0p](https://github.com/sponsors/onedr0p?frequency=one-time) and [bjw-s](https://github.com/sponsors/bjw-s?frequency=one-time).

---

## <img src="https://cdn.jsdelivr.net/gh/selfhst/icons/svg/kubernetes.svg" alt="☸️" width="20" height="20"> Kubernetes

My Kubernetes cluster is a hyper-converged cluster deployed with [Talos](https://www.talos.dev) on three bare-metal nodes. Workloads and block storage share the same available resources backed by [Rook Ceph](https://rook.io/) on Samsung SSDs, while I have a separate server with NFS shares for media libraries and backups.

### Core Components

- [actions-runner-controller](https://github.com/actions/actions-runner-controller): Self-hosted Github runners using [Renovate](https://github.com/renovatebot/renovate).
- [cert-manager](https://github.com/cert-manager/cert-manager): Automates SSL/TLS certificate management.
- [cilium](https://github.com/cilium/cilium): eBPF-based Kubernetes CNI.
- [envoy-gateway](https://github.com/envoyproxy/gateway): Envoy Proxy to manage service-to-service communication and proxying.
- [external-dns](https://github.com/kubernetes-sigs/external-dns): Automatically syncs DNS records to my DNS provider.
- [external-secrets](https://github.com/external-secrets/external-secrets): Managed Kubernetes secrets using [aKeyless](https://docs.akeyless.io/docs/kubernetes-plugins).
- [generic-device-plugin](https://github.com/squat/generic-device-plugin): Allocates linux devices to pods (squat.ai/tun).
- [gpu-operator](https://github.com/NVIDIA/gpu-operator): Provides nvidia.com/gpu resource and the container toolkit to pods.
- [kopiur](https://github.com/home-operations/kopiur): Backup and recovery of persistent volume claims.
- [openebs](https://github.com/openebs/openebs): CNI for ephemeral local storage.
- [rook](https://github.com/rook/rook): Distributed block storage for peristent storage.
- [spegel](https://github.com/spegel-org/spegel): Stateless cluster local OCI registry mirror.
- [towonel](https://codeberg.org/towonel/towonel): Self-hosted Zero Trust Tunnel via VPS.
- [tuppr](https://github.com/home-operations/tuppr): Automatic Talos and Kubernetes upgrades.
- [unifi-dns](https://github.com/kashalls/external-dns-unifi-webhook): External-DNS Webhook to manage UniFi DNS Records.

### Observability

- [alertmanager](https://github.com/prometheus/alertmanager): Handles processing and sending alerts.
- [blackbox-exporter](https://github.com/prometheus/blackbox_exporter): Probe external endpoint ports for success/failure.
- [fluent-bit](https://github.com/fluent/fluent-bit): Log processor.
- [gatus](https://github.com/TwiN/gatus): High level status dashboard.
- [grafana](https://github.com/grafana/grafana): Data visualization platform.
- [karma](https://github.com/prymitive/karma): Alertmanager dashboard, based on Cloudflare's unsee.
- [prometheus-adapter](https://github.com/kubernetes-sigs/prometheus-adapter): Exposes metrics (blackbox `probe_success`) so native HPAs can scale.
- [kromgo](https://github.com/kashalls/kromgo): Expose prometheus metrics "safely" to GitHub.
- [silence-operator](https://github.com/giantswarm/silence-operator): Manages Alertmanager silences via custom resources.
- [unpoller](https://github.com/unpoller/unpoller): Collect UniFi Controller data for Prometheus.
- [kube-prometheus-stack](https://github.com/prometheus-community/helm-charts): Prometheus + Grafana + AlertManager stack for metrics.
- [victoriaLogs](https://docs.victoriametrics.com/victorialogs/): Database for logs.

### Cloud Services

- [AirVPN](https://airvpn.org/?referred_by=780171): VPN service.
- [aKeyless](https://akeyless.io/?referred_by=yo919kmwoqTm): Managing secrets via external-secrets.
- [Cloudflare](https://cloudflare.com/): Tunnels for exposing services and DNS provider.
- [Cloudinary](https://cloudinary.com/): Image hosting for plex newsletter posters.
- [Backblaze B2](https://www.backblaze.com/): Daily backups from volsync and cnpg.
- [Amazon SES](https://aws.amazon.com/ses/): Sending system emails.
- [Pushover](https://pushover.net/): Sending push notifications to mobile.

---

## GitOps

[Flux](https://github.com/fluxcd/flux2) watches the clusters in my [kubernetes](./kubernetes/) folder (see Directories below) and makes the changes to my clusters based on the state of my Git repository.

The way Flux works for me here is it will recursively search the `kubernetes/apps` folder until it finds the most top level `kustomization.yaml` per directory and then apply all the resources listed in it. That aforementioned `kustomization.yaml` will generally only have a namespace resource and one or many Flux kustomizations (`ks.yaml`). Under the control of those Flux kustomizations there will be a `HelmRelease` or other resources related to the application which will be applied.

[Renovate](https://github.com/renovatebot/renovate) watches my **entire** repository looking for dependency updates, when they are found a PR is automatically created. When I merge those PRs, Flux applies the changes to my cluster.

[Just](https://github.com/casey/just) files are used to call on repetative commands or batches of commands, grouped into receipes. The root directory has a `.justfile` which imports three modules (bootstrap, kube, and talos) while providing shared logging utilities and enforces bash error handling.

### Directories

This Git repository contains the following directories.

```sh
📁 docker
├── 📁 clonenas                  # docker deployments on clonenas
├── 📁 truenas                   # docker deployments on truenas
└── 📁 vps                       # docker deployments on remote vps
📁 kubernetes
├── 📁 apps                      # applications organized by namespace
├── 📁 bootstrap                 # exactly what it sounds like
│   ├── 📁 cnpg                  # cnpg patch to run at bootstrap
│   ├── 📁 helmfile              # chart sources resolved from app OCIRepositories
│   ├── 📁 kustomize             # bootstrap resources (secrets template)
│   ├── 📁 scripts               # some janky hacks
│   └── 📝 mod.just              # .justfile Bootstrap module
├── 📁 components                # re-useable kustomize components
├── 📁 flux                      # flux system configuration
├── 📁 talos                     # node OS configurations
│   ├── 📁 nodes                 # Per-node overrides (controlplane/ + workers/)
│   ├── 📝 cluster.yaml.j2       # Base configuration template for all nodes
│   ├── 📝 controlplane.yaml.j2  # Control-plane role patch
│   ├── 📝 workers.yaml.j2       # Worker role patch
│   ├── 📝 mod.just              # .justfile Talos module
│   └── 📝 schematic.yaml.j2     # Talos image factory schematic (control-plane flavor)
└── 📝 mod.just                  # .justfile Kubernetes module
📝 .justfile
📝 .mise.toml
📝 kubeconfig
📝 talosconfig
```

---

## <img src="https://cdn.jsdelivr.net/gh/selfhst/icons@main/svg/buildbot.svg" alt="⚙" width="20" height="20"> Hardware

### Main Kubernetes Cluster

| Name   | Device               | CPU       | OS Disk    | Local Disk | Rook Disk  | RAM  | OS    | Purpose           |
| ------ | -------------------- | --------- | ---------- | ---------- | ---------- | ---- | ----- | ----------------- |
| k8s-1  | M70q-Gen3            | i7-12700T | 500GB NVMe | -          | 1.92TB SSD | 64GB | Talos | k8s control-plane |
| k8s-2  | M70q-Gen3            | i7-12700T | 512GB NVMe | -          | 1.92TB SSD | 64GB | Talos | k8s control-plane |
| k8s-3  | M70q-Gen3            | i7-12700T | 512GB NVMe | -          | 1.92TB SSD | 64GB | Talos | k8s control-plane |
| ai3090 | Precision Tower 3620 | i7-7700K  | 256GB NVMe | -          | -          | 24GB | Talos | k8s worker (LLM)  |

### Supporting Hardware

| Name     | Device               | CPU         | OS Disk    | Data Disk            | RAM   | OS      | Purpose |
| -------- | -------------------- | ----------- | ---------- | -------------------- | ----- | ------- | ------- |
| TrueNAS  | X10SDV-8C + KTN-STL3 | Xeon D-1541 | 512GB NVMe | 2x18TB 2x14TB 2x10TB | 64GB  | Truenas | NAS/NFS |
| CloneNAS | Dell R510            | Xeon E5640  | 900GB SAS  | Mixture of 12x6TB+   | 64GB  | Truenas | Backup  |
| VPS      | RackNerd KVM VPS     | 2-Cores     | 45GB SSD   | -                    | 2.5GB | Ubuntu  | Tunnel  |

---

### :handshake: Thanks

This cluster comes from the people who have shared their clusters using the [k8s-at-home](https://github.com/topics/k8s-at-home) GitHub topic. Be sure to check out the awesome [Kubesearch](http://kubesearch.dev) tool for ideas on how to deploy applications or get ideas on what you can deploy.

There is a template over at [onedr0p/cluster-template](https://github.com/onedr0p/cluster-template) if you want to try and follow along with some of the practices I use here.

---

### 🔏 License

See [LICENSE](https://github.com/tscibilia/home-ops/blob/main/LICENSE)

---

<div align="center">

[![DeepWiki](https://img.shields.io/badge/deepwiki-purple?label=&logo=deepl&style=for-the-badge&logoColor=white)](https://deepwiki.com/tscibilia/home-ops)

</div>
