<div align="center">

# 🏰 Yeoun Homelab IaC

**Declarative Multi-Node Hybrid Cloud, Edge Infrastructure & Dedicated GPU Compute Workstation**

<p>
  <kbd>Ansible IaC</kbd> &nbsp;·&nbsp;
  <kbd>Docker Compose</kbd> &nbsp;·&nbsp;
  <kbd>Tailscale &amp; WireGuard</kbd> &nbsp;·&nbsp;
  <kbd>Cloudflare Tunnel</kbd> &nbsp;·&nbsp;
  <kbd>PyTorch CUDA 12.8</kbd> &nbsp;·&nbsp;
  <kbd>Vaultwarden &amp; Ansible Vault</kbd>
</p>

*End-to-end Infrastructure as Code governing cloud control planes, low-power residential edge nodes, and an unlocked RTX 4060 Ti 16 GB research workstation — operated with zero open router ports.*

---

[Architecture](#-architecture-overview) &nbsp;•&nbsp;
[Node Inventory](#-node-inventory--hardware-specifications) &nbsp;•&nbsp;
[Network & Security](#-network-ingress--security-architecture) &nbsp;•&nbsp;
[AI Compute (`ino`)](#-ai-compute--storage-pipeline-ino) &nbsp;•&nbsp;
[Engineering Highlights](#-key-engineering--troubleshooting-highlights) &nbsp;•&nbsp;
[Entry Points](#-repository-contract--entry-points)

</div>

---

## 🧭 Architecture Overview

The cluster separates workloads across four functional tiers: **Cloud Control Plane**, **Edge Proxy & Bulk Storage**, **Always-On Application / Media Serving**, and **Dedicated AI Compute**.

```mermaid
flowchart TB
    Internet((Public Internet)) -->|HTTPS / Zero-Trust| CF[Cloudflare Edge & Tunnel]
    CF -->|Encrypted Outbound Tunnel| NPM[n4000 · Nginx Proxy Manager]
    NPM -->|Forward Auth| Auth[arm · Authentik SSO]
    NPM --> Apps[Self-Hosted Services<br/>Immich · Navidrome · Jellyfin · Open WebUI · Quartz · Vaultwarden]

    subgraph Mesh ["Private Overlay Mesh · Tailscale & WireGuard (100.64.0.0/10)"]
        direction TB
        ARM["<b>arm</b> · OCI Chuncheon ARM VM<br/>Control Plane · Ansible · Hermes Agent · Vaultwarden · Canonical Vault"]
        N4000["<b>n4000</b> · Celeron Mini-PC<br/>Edge Ingress · AdGuard DNS · Media Storage · PostgreSQL"]
        N4200["<b>n4200</b> · Headless Laptop<br/>Astro · Quartz · Open WebUI · Home Assistant · Vikunja"]
        LAB["<b>lab</b> · Campus Gateway Node<br/>Subnet Router · GTX 1050 2 GB · Jellyfin NVENC · Immich ML"]
        INO["<b>ino</b> · AI Compute Workstation<br/>RTX 4060 Ti 16 GB (77.15 TFLOPS BF16) · PyTorch CUDA 12.8"]
        PC["<b>pc</b> · Local Dev Desktop<br/>Ryzen 5 9600X · 32 GB DDR5 · RTX 5060 8 GB · Ollama"]
    end

    ARM <--> N4000
    ARM <--> N4200
    ARM <--> LAB
    ARM <--> INO
    N4000 -->|Wake-on-LAN| PC
    INO <-->|rclone FUSE + 16 GB Write Cache| GDrive[(5 TB Cloud Storage)]

    classDef cloud fill:#1e293b,stroke:#38bdf8,stroke-width:1.5px,color:#f8fafc;
    classDef edge fill:#1e293b,stroke:#34d399,stroke-width:1.5px,color:#f8fafc;
    classDef gpu fill:#1e293b,stroke:#f472b6,stroke-width:1.5px,color:#f8fafc;
    class ARM,CF cloud;
    class N4000,N4200,NPM,Auth,Apps edge;
    class LAB,INO,PC gpu;
```

---

## 🖥️ Node Inventory & Hardware Specifications

> [!NOTE]
> **Asset Ownership:** `arm`, `n4000`, `n4200`, and `pc` are wholly personal assets. Among campus-hosted nodes, `lab` runs on an institutional desktop, while `ino` pairs a personally owned RTX 4060 Ti 16 GB GPU and RAM module with a shared lab chassis, PSU, and base motherboard/CPU.

| Node | Platform & OS | CPU | Memory | Storage | GPU / Accelerator | Primary Role |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`arm`** | OCI Chuncheon VM<br>`Ubuntu Server` | Ampere Neoverse-N1<br>`2 OCPU` | `12 GB` | `200 GB` Block Volume | — | Primary Ansible controller, autonomous ops agent (`Hermes`), Vaultwarden, Authentik SSO, canonical Obsidian vault |
| **`n4000`** | Mini-PC<br>`Ubuntu Server` | Intel Celeron N4000<br>`2C / 2T` | `6 GB` DDR4 | `128 GB` eMMC +<br>`1 TB` USB3 HDD | Intel UHD 600 | Public ingress (`cloudflared` + NPM), AdGuard DNS, Immich, Navidrome, primary PostgreSQL |
| **`n4200`** | Headless Laptop<br>`Ubuntu Server` | Intel Pentium N4200<br>`4C / 4T` | `4 GB` +<br>`1.8 GB` zram | `119 GB` SATA SSD | Intel HD 505 | Static & web hosting (Astro, Quartz), Open WebUI, Home Assistant, Vikunja |
| **`lab`** | Campus Desktop<br>`Win 11 + WSL2` | Intel Core i5-6500<br>`4C · 3.2 GHz` | `12 GB` DDR4 | `119 GB` SATA SSD | **NVIDIA GTX 1050 2 GB** | Tailscale subnet router (`113.198.80.0/24`), SSH jump host, Jellyfin NVENC transcoding, Immich ML |
| **`ino`** | Lab AI Workstation<br>`Ubuntu 26.04 LTS` | Intel Core i5-6500<br>`4C · 3.2 GHz` | `11 GiB` +<br>`15 GiB` Swap | `256 GB` SATA SSD +<br>`5 TB` `rclone` FUSE | **NVIDIA RTX 4060 Ti 16 GB**<br>`PCIe Gen 3.0 x8` | Dedicated PyTorch model training, ablation studies, and batch inference |
| **`pc`** | Personal Desktop<br>`Win 11 + WSL2` | AMD Ryzen 5 9600X<br>`6C / 12T` | `32 GB` DDR5-5600 | `1 TB` NVMe SSD | **NVIDIA RTX 5060 8 GB** | Primary workstation, on-demand local LLM serving (Ollama) triggered via Wake-on-LAN |

---

## 🔐 Network, Ingress & Security Architecture

* **Zero Open Inbound Ports:** Residential servers operate behind ISP NAT with zero router port forwarding. External traffic enters strictly through outbound **Cloudflare Tunnel** (`cloudflared`) connections terminated at **Nginx Proxy Manager (NPM)** on `n4000`.
* **Identity-Aware Access Control:** Administrative interfaces and internal web apps (e.g., Open WebUI, Syncthing) sit behind **Authentik** `forward_auth` policies alongside split-horizon DNS rewrites on AdGuard Home.
* **Overlay Mesh & Subnet Routing:** All nodes communicate over a peer-to-peer **Tailscale** mesh (`100.64.0.0/10`), backed by a self-hosted **WireGuard** gateway (`wg0`) on `arm` for split-tunnel mobile access and a campus subnet router on `lab`.
* **Secrets Boundary:** Plaintext credentials, `.env` files, SSH private keys, and OAuth tokens never enter Git. Host variables are encrypted via **Ansible Vault**, and runtime secrets are resolved dynamically from **Vaultwarden** via a custom lookup plugin (`lookup_plugins/vaultwarden_fields.py`).

---

## ⚡ AI Compute & Storage Pipeline (`ino`)

`ino` provides an isolated, always-reachable PyTorch compute environment decoupled from daily desktop workloads:

* **Hash-Locked Reproducible Runtime (`roles/ino_research`):** Provisioned declaratively using a SHA-256 verified `uv` binary, managed Python `3.12`, and a hash-locked `requirements.lock` (`PyTorch 2.11.0+cu128`, `CUDA 12.8`).
* **FP32-Accumulation Tensor Core Unlock (`gpu_unlock` + `sitecustomize.py`):**
  * Early-boot kernel module (`gpu_unlock` 2.0.0) unlocks full-rate FP32-accumulating Tensor Core instructions (`ss0=0x88888888`, `ss1=0x8`) prior to NVIDIA driver initialization.
  * A virtualenv-level `sitecustomize.py` automatically sets `allow_fp16_reduced_precision_reduction = False` and `allow_bf16_reduced_precision_reduction = False` across all Python sessions so cuBLAS selects the unlocked FP32-accumulation kernels by default.

| Precision / Mode (`8192 × 8192` Sustained GEMM) | PyTorch Default | Unlocked + `sitecustomize.py` | Gain & Operating Envelope |
| :--- | :---: | :---: | :--- |
| **BF16 (FP32 Accumulation)** | `33.64 TFLOPS` | **`77.15 TFLOPS`** | **+129%** (`2790 MHz`, `118 W / 165 W`, `44 °C`) |
| **FP16 (FP32 Accumulation)** | `33.14 TFLOPS` | **`78.43 TFLOPS`** | **+137%** (`165 W` stock power cap) |
| **FP32 (Single Precision)** | `10.44 TFLOPS` | `10.44 TFLOPS` | Baseline (`120 W`, `46 °C`) |

* **Two-Tier Storage Architecture (`roles/ino_drive`):** Because the `HP 2B5E` motherboard lacks M.2 NVMe storage slots, the local `256 GB` SATA SSD (`180 GB` free) is dedicated to the OS, virtual environments, and active caches, while bulk datasets and completed checkpoints live on a `5 TB` Google Drive mount (`~/VILAB` via `rclone` FUSE with a `16 GB` local write-back cache managed by a user systemd unit).

---

## 🛠️ Key Engineering & Troubleshooting Highlights

* **Kernel-Level Bad DRAM Frame Isolation (`n4000`):** Traced recurring multi-process `SIGSEGV` crashes on a budget Celeron node down to specific physical memory page frames (`0x181200000`, `0x189200000`). Isolated the faulty regions permanently via GRUB `memmap` kernel parameters, eliminating memory corruption across 15+ consecutive validation rounds.
* **Custom ACPI `_PTS` Initrd Overlay (`n4200`):** Resolved a firmware hang during `poweroff` / `reboot` on a repurposed headless laptop by injecting a custom ACPI SSDT override into `initramfs` with automated post-kernel-update hooks.
* **Storage I/O Tiering & Mount Safety (`n4000`):** Co-located stateful PostgreSQL databases onto local eMMC (cutting Immich thumbnail latency from `457 ms` to `45 ms`) while keeping bulk media on external USB3 storage hardened with `chattr +i` and `create_host_path: false` to prevent accidental root disk writes if external storage disconnects.
* **WSL2 ↔ Windows `portproxy` NFS Bridge (`lab`):** Bypassed WSL2's ~5 MB/s virtual NAT bottleneck to `n4000` by routing NFSv4 traffic through a Windows `netsh portproxy` bridge monitored by `PortproxyGuard`, doubling throughput (~10 MB/s) for hardware-accelerated GTX 1050 NVENC transcoding.
* **Automated Backups & Self-Healing Operations:** Scheduled weekly logical database dumps (`pg_dumpall`, `mariadb-dump`, SQLite online backups) with `pipefail` verification alongside Uptime Kuma monitors and webhook-triggered recovery workflows.

---

## 📋 Repository Contract & Entry Points

> [!IMPORTANT]
> **Strict Boundary:** This repository manages **host convergence**, **isolated compute environments**, and **declarative compose definitions**. Disk formatting/partitioning, `/var/lib/docker` raw copies, Tailscale identity state, and plaintext secrets remain strictly outside Git.

### Primary Playbooks

| Playbook | Target | Purpose |
| :--- | :--- | :--- |
| `site.yml` | Core Homelab | Shared Ubuntu baseline, SSH hardening, sysctl `panic=10`, Docker Engine, bounded logs |
| `playbooks/ino.yml` | `ino` | Workstation user provisioning and access controls (`inventory-ino.ini`) |
| `playbooks/ino_research.yml` | `ino` | Hash-locked `uv` + PyTorch CUDA 12.8 venv & `sitecustomize.py` tensor optimization |
| `playbooks/ino_drive.yml` | `ino` | Private `rclone` FUSE mount (`~/VILAB`) with user systemd & write-back cache |
| `playbooks/ino_shared.yml` | `ino` | `labshare` group, `/srv/shared`, home ACLs shared between `yeoun`/`hsshin` |
| `playbooks/ino_qwen4.yml` | `ino` | GPU-free Qwen4 gate (admission control, idle unload) + tailnet relay; source in private repo `ino-qwen4-gate` — see [docs/ino-qwen4-chat.md](docs/ino-qwen4-chat.md) |
| `playbooks/compose_sync.yml` | Multi-node | Verify and synchronize Git-tracked Docker Compose stacks (`43/43` equal check) |
| `playbooks/n4000_rebuild.yml` | `n4000` | Clean eMMC host bootstrap with opt-in external HDD UUID verification |
| `playbooks/n4000_restore_services.yml` | `n4000` | Explicit allow-list service restoration from encrypted backups |
| `playbooks/tailscale_enroll.yml` | Multi-node | Tailnet enrollment and subnet route reconciliation |
| `playbooks/lab_media.yml` / `lab_gpu_jobs.yml` | `lab` / `lab-win` | Windows `portproxy` NFS bridge + on-demand GTX 1050 `gpu-run` CLI |
| `playbooks/backup_job.yml` | `arm` | Weekly cross-node logical database & configuration archive job |

<details>
<summary><b>🔧 Quick Start: Validation & Provisioning Commands</b></summary>

```bash
# Install pinned Ansible collections
ansible-galaxy collection install -r collections/requirements.yml

# Syntax-check core & workstation playbooks
ansible-playbook --syntax-check site.yml
ansible-playbook --syntax-check playbooks/n4000_rebuild.yml
ansible-playbook -i inventory-ino.ini --syntax-check playbooks/ino.yml playbooks/ino_research.yml playbooks/ino_drive.yml

# Provision isolated PyTorch research environment on ino
ansible-playbook -i inventory-ino.ini playbooks/ino_research.yml -l ino --check --diff
ansible-playbook -i inventory-ino.ini playbooks/ino_research.yml -l ino
```

> Vault secrets are resolved at runtime via `.vault_pass` (git-ignored) or `scripts/with-vaultwarden.sh`.

</details>

<details>
<summary><b>💿 Clean Host Bootstrap Workflow (<code>n4000</code>)</b></summary>

```bash
# 1. Reinstall Ubuntu and verify disk model & UUID (never infer eMMC from mmcblk0/1 numbering).
# 2. Copy bootstrap inventory and set temporary LAN IP:
cp inventory/bootstrap.ini.example inventory/bootstrap.ini

# 3. Bootstrap base system (intentionally leaves external HDD unmounted first):
ansible-playbook -i inventory/bootstrap.ini playbooks/n4000_rebuild.yml --limit n4000

# 4. Verify HDD model & UUID, then opt in to mount:
ansible-playbook -i inventory/bootstrap.ini playbooks/n4000_rebuild.yml \
  --limit n4000 -e n4000_mount_data_disk=true

# 5. Restore encrypted configs & native DB dumps for an explicit allow-list:
ansible-playbook playbooks/n4000_restore_services.yml --limit n4000 \
  -e '{"compose_restore_services":["adguardhome","nginx-proxy-manager"]}'
```

</details>

---

## 📁 Repository Structure

```text
Yeoun-Homelab-IaC/
├── inventory.ini                  # Core homelab nodes (arm, n4000, n4200, lab, lab-win)
├── inventory-ino.ini              # Isolated inventory for the ino GPU workstation
├── group_vars/ & host_vars/       # Node parameters & Ansible Vault encrypted variables
├── lookup_plugins/                # Custom Vaultwarden field lookup plugin
├── playbooks/                     # Idempotent playbooks & systemd/helper files
├── roles/
│   ├── common/                    # SSH hardening, sysctl panic-reboot, fail2ban, Docker Engine
│   ├── ino_workstation/           # Workstation admin & access configuration
│   ├── ino_research/              # Hash-locked uv/PyTorch venv & sitecustomize.py optimization
│   ├── compose_sync/ & _restore/  # Declarative Docker Compose drift check & allow-list restore
│   ├── n4000_rebuild/             # Clean eMMC bootstrap & UUID-verified HDD mounting
│   ├── n4200_nfs_guard/           # LAN NFS mount & Jellyfin fallback watchdog
│   ├── lab_windows_net/ & wsl_*/  # Windows portproxy guard, WSL2 NFS mount, GPU job runner
│   ├── tailscale/ & wg_phone_*/   # Overlay mesh enrollment & mobile WireGuard gateway
│   └── wan_probe/ & cloudflared*/ # WAN continuity probe & edge tunnel management
├── compose/                       # Version-controlled Docker Compose stacks per host
├── backup/                        # Weekly cross-node logical DB & config backup scripts
├── docs/                          # Workspace overview, preservation manifest & legacy notes
└── site.yml                       # Shared host baseline entrypoint
```
