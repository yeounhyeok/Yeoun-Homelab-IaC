<div align="center">

# 🏰 Yeoun Homelab IaC (`The Iron Fortress` & `ino`)

**Hybrid Cloud, Edge Server & AI Compute Infrastructure as Code**

<kbd>Ansible IaC</kbd> &nbsp;·&nbsp; <kbd>Docker Compose V2</kbd> &nbsp;·&nbsp; <kbd>Tailscale + WireGuard</kbd> &nbsp;·&nbsp; <kbd>Cloudflare Tunnel</kbd> &nbsp;·&nbsp; <kbd>Authentik SSO</kbd> &nbsp;·&nbsp; <kbd>PyTorch CUDA 12.8</kbd>

*Declarative host convergence, zero-trust overlay networking, and reproducible GPU research environments across cloud, edge, and workstation nodes.*

</div>

---

## 1. Architecture Overview

This repository manages a multi-node hybrid infrastructure that separates **24/7 cloud & edge services** from **dedicated deep learning compute**, enforcing a strict boundary between **declarative host convergence** and **explicit application-state restoration**.

```mermaid
flowchart TB
    Internet((Public Internet)) -->|HTTPS / Zero-Trust| CF[Cloudflare Edge & Tunnel]
    CF -->|Encrypted Tunnel| NPM[n4000: Nginx Proxy Manager]
    NPM -->|Forward Auth| Auth[arm: Authentik SSO]
    NPM --> Apps[Self-Hosted Stack<br/>Immich · Navidrome · Jellyfin · Open WebUI · Quartz · Vaultwarden]

    subgraph Mesh [Private Tailscale & WireGuard Overlay Mesh]
        direction LR
        ARM[arm · OCI Chuncheon ARM VM<br/>Control Plane · Hermes Agent · Vaultwarden · Canonical Vault]
        N4000[n4000 · Celeron Mini-PC<br/>Edge Ingress · Media Storage · PostgreSQL]
        N4200[n4200 · Headless Laptop<br/>Web Apps · Home Assistant · Open WebUI]
        LAB[lab · Campus Gateway Node<br/>Subnet Router · GTX 1050 2GB Serving]
        INO[ino · AI Compute Workstation<br/>RTX 4060 Ti 16GB · PyTorch CUDA 12.8]
        PC[pc · Local Dev Desktop<br/>Ryzen 5 9600X · RTX 5060 8GB · Ollama]
    end

    ARM <--> N4000
    ARM <--> N4200
    ARM <--> LAB
    ARM <--> INO
    N4000 -->|Wake-on-LAN| PC
    LAB -->|Portproxy NFSv4| N4000
    INO <-->|rclone FUSE + Write Cache| GDrive[(5TB Cloud Storage)]
```

---

## 2. Node Inventory & Hardware Specifications

> [!NOTE]
> Nodes `arm`, `n4000`, `n4200`, and `pc` are wholly personal assets. For campus-hosted nodes, `lab` runs on an institutional desktop chassis, while `ino` combines a personally owned **RTX 4060 Ti 16 GB** GPU and memory module with a shared lab chassis, PSU, and base motherboard/CPU.

| Node | Platform & OS | CPU | Memory | Storage | GPU / Accelerator | Primary Workload |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| **`arm`** | OCI Chuncheon VM<br>`Ubuntu` | Ampere Neoverse-N1<br>*(2 OCPU)* | 12 GB | 200 GB Block Volume | — | Ansible control plane, autonomous ops agent (`Hermes`), Authentik SSO, Vaultwarden, canonical knowledge vault |
| **`n4000`** | Mini-PC<br>`Ubuntu` | Intel Celeron N4000<br>*(2C / 2T)* | 6 GB DDR4 | 128 GB eMMC +<br>1 TB USB3 HDD | Intel UHD 600 | Public ingress (`cloudflared` + NPM), AdGuard DNS, Immich, Navidrome, primary PostgreSQL |
| **`n4200`** | Headless Laptop<br>`Ubuntu` | Intel Pentium N4200<br>*(4C / 4T)* | 4 GB +<br>1.8 GB zram | 119 GB SATA SSD | Intel HD 505 | Static & docs hosting (Astro, Quartz), Open WebUI, Home Assistant, Vikunja |
| **`lab`** | Campus Desktop<br>`Win 11 + WSL2` | Intel Core i5-6500<br>*(4C @ 3.2 GHz)* | 12 GB DDR4 | 119 GB SATA SSD | **NVIDIA GTX 1050 2 GB** | Tailscale subnet router, SSH jump host, Jellyfin NVENC transcoding, Immich ML inference |
| **`ino`** | Lab AI Workstation<br>`Ubuntu 26.04` | Intel Core i5-6500<br>*(4C @ 3.2 GHz)* | 11 GiB +<br>15 GiB Swap | 256 GB SATA SSD +<br>5 TB `rclone` FUSE | **NVIDIA RTX 4060 Ti 16 GB**<br>*(PCIe Gen 3.0 x8)* | Dedicated ML/DL training, model ablation, and batch inference |
| **`pc`** | Personal Desktop<br>`Win 11 + WSL2` | AMD Ryzen 5 9600X<br>*(6C / 12T)* | 32 GB DDR5 | 1 TB NVMe SSD | **NVIDIA RTX 5060 8 GB** | Primary workstation, on-demand local LLM inference (Ollama) via Wake-on-LAN |

---

## 3. Network, Ingress & Security Architecture

* **Zero Open Inbound Ports:** Residential nodes sit behind ISP NAT with zero router port forwarding. External traffic enters exclusively via **Cloudflare Tunnel** (`cloudflared`) terminated at **Nginx Proxy Manager (NPM)** on `n4000`.
* **Identity-Aware Proxy & Split DNS:** Internal web apps and administrative endpoints are gated by **Authentik** forward authentication and resolved over private overlay routes via AdGuard Home DNS rewrites.
* **Overlay Mesh & Subnet Routing:** Inter-node traffic runs over peer-to-peer **Tailscale** (`100.64.0.0/10`), complemented by a self-hosted **WireGuard** gateway (`wg0`) on `arm` for mobile split-tunneling and a campus subnet router on `lab`.

### Repository Safety Contract

| Scope | Managed by IaC (`Yeoun-Homelab-IaC`) | Explicitly Excluded (Out-of-Band / Encrypted) |
| :--- | :--- | :--- |
| **System & Runtime** | Ubuntu baseline, timezone, `sysctl` panic-reboot, SSH policy, `fail2ban`, `zram`, Docker Engine & Compose V2, bounded logs | Disk partitioning or formatting (`mkfs`), `/var/lib/docker` state copying, container overlay metadata |
| **Network & Storage** | Tailscale enrollment/reconciliation, verified UUID disk mounts, `rclone` FUSE units, Windows `portproxy` guards | Tailscale node identity keys, automatic discovery/startup of arbitrary directories |
| **Secrets & State** | Encrypted `host_vars` via **Ansible Vault**, deterministic dependency lockfiles (`requirements.lock`) | Plaintext `.env`, SSH private keys, OAuth tokens, tunnel credentials, raw database dumps (`docs/n4000-preservation-manifest.yml`) |

---

## 4. AI / ML Compute Workstation (`ino`)

The `ino` node is provisioned via isolated playbooks (`inventory-ino.ini`) so campus workstation maintenance never interferes with core homelab convergence (`site.yml`).

### Reproducible PyTorch Runtime & Tensor Core Optimization
* **Isolated Environment (`roles/ino_research`):** Bootstrapped with a SHA-256 checksum-verified `uv` binary, managed Python 3.12, and a hash-locked `requirements.lock` (**PyTorch `2.11.0+cu128`**, CUDA `12.8`).
* **FP32-Accumulation Unlock (`gpu_unlock` + `sitecustomize.py`):** Early-boot kernel module initialization (`ss0=0x88888888`, `ss1=0x8` prior to NVIDIA driver load) removes the GeForce Ada FP32-accumulation tensor throughput cap. Because PyTorch defaults to `allow_fp16/bf16_reduced_precision_reduction = True`—which masks the unlocked tensor path—`roles/ino_research` deploys a venv-level `sitecustomize.py` hook to disable reduced-precision reduction globally.

| Benchmark (`8192³` Sustained GEMM) | PyTorch Default (`reduced_precision=True`) | Unlocked + `sitecustomize.py` (`False`) | Speedup |
| :--- | :---: | :---: | :---: |
| **BF16 Matrix Multiply** | `33.64 TFLOPS` | **`77.15 TFLOPS`** (`44°C` @ `118 W`) | **2.29×** |
| **FP16 Matrix Multiply** | `33.14 TFLOPS` | **`78.43 TFLOPS`** (`46°C` @ `120 W`) | **2.37×** |
| **FP32 Matrix Multiply** | `10.44 TFLOPS` | `10.44 TFLOPS` | — |

### Two-Tier Storage Design
Because the legacy `HP 2B5E` motherboard lacks M.2 NVMe storage slots, storage is split across two tiers:
1. **Local Fast Scratch (`256 GB` SATA SSD):** Holds Ubuntu 26.04 LTS, isolated Python virtual environments, and active caches (`~180 GB` free).
2. **Cloud Bulk Tier (`~/VILAB`, `5 TB` Google Drive via `rclone` FUSE):** Managed by a user `systemd` unit (`ino-vilab.service`, `Linger=yes`) with a `16 GB` local write-back cache for datasets and completed checkpoints.

---

## 5. Engineering & Troubleshooting Highlights

* **Kernel-Level Bad Memory Frame Isolation (`n4000`):** Traced recurring multi-process `SIGSEGV` crashes on a Celeron node to specific physical DRAM page frames and isolated them permanently via GRUB `memmap` kernel reservations, eliminating corruption across 15+ consecutive stress rounds.
* **Custom ACPI Initrd Overlay Patch (`n4200`):** Resolved a firmware hang during `poweroff`/`reboot` on a headless laptop by injecting a custom ACPI `_PTS` SSDT override into `initramfs` with automated post-kernel-update hooks.
* **WSL2 `portproxy` NFSv4 Media Pipeline (`lab`):** Routed `n4000:/mnt/usb` NFS traffic through a guarded Windows `portproxy` (`PortproxyGuard` + 5-minute `systemd` mount timer), doubling WSL2 throughput from `~5 MB/s` (WSL NAT) to `~9.8 MB/s` for GTX 1050 NVENC Jellyfin transcoding.
* **Mountpoint Immutability & Backup Integrity:** Hardened external drive mountpoints with `chattr +i` and `create_host_path: false` to prevent Docker from filling root eMMC on disconnect, paired with weekly logical DB dumps (`pg_dumpall`, `mariadb-dump`, SQLite online backups) verified with `pipefail` checks.

---

## 6. Repository Structure

```text
Yeoun-Homelab-IaC/
├── ansible.cfg                    # Inventory defaults, Vault password pointer, SSH pipelining
├── site.yml                       # Core homelab host convergence playbook
├── inventory.ini                  # Core nodes (arm, n4000, n4200, lab, lab-win)
├── inventory-ino.ini              # Isolated inventory for the ino AI workstation
├── group_vars/ & host_vars/       # Node parameters & Ansible Vault encrypted secrets
├── playbooks/
│   ├── ino.yml                    # ino workstation user & access provisioning
│   ├── ino_research.yml           # Hash-locked PyTorch CUDA 12.8 environment
│   ├── ino_drive.yml              # Private rclone FUSE cloud storage mount
│   ├── n4000_rebuild.yml          # Clean n4000 bootstrap with opt-in disk mount
│   ├── n4000_restore_services.yml # Explicit allow-list Compose restoration
│   ├── lab_media.yml              # Windows portproxy + WSL2 NFS media pipeline
│   ├── lab_gpu_jobs.yml           # On-demand GTX 1050 job runner (gpu-run / gpu-status)
│   ├── tailscale_enroll.yml       # Tailnet enrollment & route reconciliation
│   └── backup_job.yml             # Weekly cross-node database & config backup cron
├── roles/                         # Modular roles (common, ino_workstation, ino_research, n4000_rebuild, ...)
├── compose/                       # Version-controlled Docker Compose stacks per host
└── docs/                          # Preservation manifests & legacy removal records
```

---

## 7. Operational Workflows & Validation

<details>
<summary><strong>1. Syntax & Lint Verification</strong></summary>

```bash
ansible-galaxy collection install -r collections/requirements.yml
ansible-lint roles/ playbooks/
ansible-playbook --syntax-check site.yml
ansible-playbook -i inventory-ino.ini --syntax-check playbooks/ino.yml playbooks/ino_research.yml playbooks/ino_drive.yml
```

</details>

<details>
<summary><strong>2. Provisioning <code>ino</code> AI Research Environment</strong></summary>

```bash
# 1. Converge workstation user & SSH access
ansible-playbook -i inventory-ino.ini playbooks/ino.yml -l ino

# 2. Provision hash-locked PyTorch venv + sitecustomize.py tensor optimization
ansible-playbook -i inventory-ino.ini playbooks/ino_research.yml -l ino

# 3. Verify CUDA runtime & tensor accumulation defaults
ssh ino '~/ino-research/.venv/bin/python ~/ino-research/check_cuda.py'
```

</details>

<details>
<summary><strong>3. Clean <code>n4000</code> Bootstrap & Allow-List Restore</strong></summary>

```bash
cp inventory/bootstrap.ini.example inventory/bootstrap.ini

# 1. Bootstrap base OS while keeping external HDD unmounted until UUID verification
ansible-playbook -i inventory/bootstrap.ini playbooks/n4000_rebuild.yml --limit n4000

# 2. Opt in to external disk mount after verifying model & UUID
ansible-playbook -i inventory/bootstrap.ini playbooks/n4000_rebuild.yml --limit n4000 -e n4000_mount_data_disk=true

# 3. Restore explicit service allow-list from encrypted archives & DB dumps
ansible-playbook playbooks/n4000_restore_services.yml --limit n4000 \
  -e '{"compose_restore_services":["adguardhome","nginx-proxy-manager"]}'
```

</details>
