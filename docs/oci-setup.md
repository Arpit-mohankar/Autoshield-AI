# Deploying AutoShield on Oracle Cloud (Always Free)

AutoShield runs on one **Ampere A1 VM** (ARM, 2 OCPU / 12 GB RAM, Ubuntu 24.04), inside
Oracle Cloud's Always Free limits. Docker Compose runs the three containers (React `web`,
FastAPI `app`, Postgres + pgvector `db`), and the host's Nginx is the only public entry point.

```
Internet ──► VCN security list (22 from your IP, 80, 443)
         ──► VM iptables (80, 443 opened by setup_oci.sh)
         ──► host Nginx :80/:443 ─┬─ /api, /health, /ready ──► app  127.0.0.1:8000 ──► db (internal)
                                  └─ everything else ─────────► web  127.0.0.1:8080
```

Steps 1 to 5 happen in the OCI console. Step 6 runs one script on the VM. The console UI
changes from time to time, so the labels below may differ slightly.

**Cost:** everything here fits within Always Free (A1 compute up to 4 OCPU / 24 GB, 200 GB of
block storage, the VCN, and 10 TB a month of outbound traffic). Look for the
**"Always Free-eligible"** label when you pick the shape. Set a budget alert before you start
(Billing & Cost Management → Budgets).

---

## Before you start

- An OCI account. A Free Tier account works, but the Pay-As-You-Go upgrade avoids most
  "Out of host capacity" errors, and Oracle never reclaims idle Always Free VMs on it.
- The code pushed to a **public** GitHub repo.
- An SSH key pair on your laptop:
  ```bash
  ssh-keygen -t ed25519 -f ~/.ssh/oci_autoshield -C "autoshield-oci"
  cat ~/.ssh/oci_autoshield.pub      # you paste this into the console in step 4
  ```
- Your laptop's public IP, so SSH is open to you only: `curl -4 ifconfig.me`

## 1. Create a compartment

A compartment keeps the project's resources together and easy to find or delete.

1. ☰ menu → **Identity & Security** → **Compartments** → **Create Compartment**.
2. Name `autoshield`, description `AutoShield AI demo`, parent compartment: your root
   tenancy. Click **Create**.

## 2. Create the network (VCN)

Use the **wizard**, not the plain **Create VCN** button: the plain form makes an empty VCN with
no subnet, gateway or routes.

1. Open the wizard from the console **Home** page: **Build** card → **Networking** →
   **Set up a network with a wizard**. (Or: ☰ menu → **Networking** → **Overview** →
   **Start VCN Wizard**.)
2. Choose **Create VCN with Internet Connectivity** → **Start VCN Wizard**.
3. VCN name `autoshield-vcn`, compartment `autoshield`. Leave the CIDR blocks at their
   defaults. **Next** → **Create**.

The wizard creates a public subnet, a private subnet and the gateways. The VM goes in the
public subnet.

> **Empty lists?** The tabs on the VCN page (Subnets, Security, …) may filter by the root
> compartment. Change the **Compartment** filter to `autoshield` to see the resources.

## 3. Open the ports in the security list

1. Open **autoshield-vcn** → **Security** (or **Security Lists**) →
   **Default Security List for autoshield-vcn** → **Security rules**.
2. **Edit the SSH rule** (destination port 22): change the source CIDR from `0.0.0.0/0` to
   `<your laptop IP>/32`. If your home IP changes later and SSH stops working, update this rule.
3. **Add Ingress Rules**, twice:

   | Source CIDR | IP protocol | Destination port |
   |---|---|---|
   | `0.0.0.0/0` | TCP | `80` |
   | `0.0.0.0/0` | TCP | `443` |

Port 5432 (Postgres) and ports 8000/8080 stay closed: they are only reachable from inside the VM.

## 4. Create the VM

1. ☰ menu → **Compute** → **Instances** → **Create instance**, compartment `autoshield`.
2. **Name:** `autoshield-vm`.
3. **Image:** **Change image** → **Ubuntu** → **Canonical Ubuntu 24.04** (not "Minimal").
4. **Shape:** **Change shape** → **Ampere** → **VM.Standard.A1.Flex**, set **2 OCPUs** and
   **12 GB** memory. It must say **Always Free-eligible**. The console then uses the
   `aarch64` build of the Ubuntu image.
5. **Networking:** existing VCN `autoshield-vcn`, the **public** subnet, and
   **Automatically assign public IPv4 address** turned on.
6. **SSH keys:** **Paste public keys** → paste the line from `~/.ssh/oci_autoshield.pub`.
7. **Boot volume:** leave the default size (about 50 GB).
8. **Create.** After a minute or two the state is **Running** and the instance page shows its
   **public IP address**.

**"Out of host capacity"?** The free A1 shape is in high demand, and Mumbai has a single
availability domain. Options, quickest first:

- **Try 1 OCPU / 6 GB.** Smaller sizes fit gaps more often. Later: stop the VM, edit the shape
  to 2 OCPU / 12 GB, start it again (still free).
- **Let a script retry for you** (below).
- **Upgrade to Pay-As-You-Go.** Paid accounts get much better access to A1, and the VM stays free
  within the Always Free limits.

### Retry script (runs on your laptop)

[`deploy/scripts/oci_create_vm.sh`](../deploy/scripts/oci_create_vm.sh) tries to create the VM
every 2 minutes until it works, then prints the public IP and shows a desktop notification. It
looks up the compartment, subnet and newest Ubuntu 24.04 ARM image by name. It retries only on
capacity and rate-limit errors, stops on anything else, and never creates a second VM.

**One-time setup (about 5 minutes):**

1. Install the OCI CLI: `uv tool install oci-cli` (or `pipx install oci-cli`), then `oci --version`.
2. Create an API key: profile icon (top right) → **My profile** → **API keys** →
   **Add API key** → **Generate API key pair** → **Download private key** → **Add**.
3. The console then shows a **Configuration file preview**. Save it:
   ```bash
   mkdir -p ~/.oci && mv ~/Downloads/*.pem ~/.oci/oci_api_key.pem && chmod 600 ~/.oci/oci_api_key.pem
   nano ~/.oci/config      # paste the preview; set key_file=~/.oci/oci_api_key.pem
   chmod 600 ~/.oci/config
   oci iam region list --output table   # works = the key is set up
   ```
   The API key can manage your whole account: keep `~/.oci/` private and never commit it.

**Run it** from the repo root, and leave the terminal open (the laptop must stay awake):

```bash
bash deploy/scripts/oci_create_vm.sh                       # 2 OCPU / 12 GB, every 120 s
OCPUS=1 MEMORY_GB=6 bash deploy/scripts/oci_create_vm.sh   # better odds; resize later
```

Don't retry a Resource Manager stack at the same time, or you may get two VMs. When the VM is up,
you can delete the API key in the console if you don't need it any more.

## 5. Reserve the public IP (recommended)

The automatically assigned IP stays with the VM until it's terminated, but it doesn't survive
recreating the VM. A reserved IP keeps the address your domain (Phase 11) points to.

1. Check that you have room: ☰ menu → **Governance & Administration** →
   **Limits, Quotas and Usage** → service **Networking** → search `reserved`. The reserved
   public IP count should show at least 1 available. If it shows 0, skip this step.
2. On the instance page: **Networking** (or **Attached VNICs**) → the primary VNIC →
   **IPv4 addresses** → **⋯** on the primary private IP → **Edit**.
3. Set **Public IP type** to **No public IP** → **Update**. You can't switch directly from
   ephemeral to reserved.
4. **Edit** again → **Reserved public IP** → **Create a new reserved IP**, name
   `autoshield-ip` → **Update**. Note the new IP address.

## 6. Run the setup script on the VM

```bash
ssh -i ~/.ssh/oci_autoshield ubuntu@<public-ip>
```

On the VM, replace `<user>`, `<repo>` and `<branch>`. Use the branch that has the code:
`main` once the pull request is merged, `Arpit-changes` before that.

```bash
curl -fsSL https://raw.githubusercontent.com/<user>/<repo>/<branch>/deploy/scripts/setup_oci.sh \
  | sudo bash -s -- https://github.com/<user>/<repo>.git <branch>
```

The first run installs Docker, Nginx and certbot, opens ports 80/443 in the VM's iptables,
clones the repo to `/opt/autoshield` and creates `backend/.env` with a random Postgres
password. It then stops and asks for your API keys:

```bash
nano /opt/autoshield/backend/.env
#   OPENAI_API_KEY=sk-...          required
#   LANGSMITH_TRACING=true         optional, plus LANGSMITH_API_KEY
sudo bash /opt/autoshield/deploy/scripts/setup_oci.sh
```

> Use a **separate OpenAI key** for the public demo, in its own OpenAI project with a low
> monthly limit. Then visitors can't use up your development credit. The app also rate-limits
> each IP (`RATE_LIMIT`, default 20/minute).

The second run builds the images on the VM (about 5 minutes the first time), starts the stack
through systemd, and waits until `/ready` reports the knowledge base loaded. Then open
`http://<public-ip>/` in your browser.

## Day to day

| Task | Command (on the VM) |
|---|---|
| Deploy the latest code | `sudo bash /opt/autoshield/deploy/scripts/setup_oci.sh` |
| Status | `systemctl status autoshield` · `cd /opt/autoshield && docker compose -f deploy/docker-compose.yml --env-file backend/.env ps` |
| App logs | `... logs app --tail 100 -f` (same compose prefix) |
| Restart | `sudo systemctl restart autoshield` |
| Stop | `sudo systemctl stop autoshield` |
| After editing `backend/.env` | `sudo systemctl restart autoshield` (recreates the containers, so the new values load) |

The stack starts at boot, and the containers restart on failure. Container logs are capped at
30 MB each, so they can't fill the disk.

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| Browser times out on `http://<ip>/` | Port 80 is missing from the security list (step 3), or the iptables rule isn't there: `sudo iptables -L INPUT -n --line-numbers` should show 80 and 443 **above** the REJECT line. Re-running the script adds them. |
| `502 Bad Gateway` | Nginx is up, but the app isn't ready yet (first boot loads the knowledge base) or it crashed. Check the app logs. |
| `/ready` says `degraded`, `kb_chunks: 0` | The OpenAI key was missing or wrong at first boot. Fix `.env`, then `sudo systemctl restart autoshield`. |
| SSH hangs | Your laptop's IP changed. Update the port 22 rule (step 3) to your new IP. |
| `Out of host capacity` | See step 4. |
| `permission denied` running `docker` | Log out and back in once: the script added you to the `docker` group. |

HTTPS with your own domain comes next (Phase 11): point the domain at the reserved IP, then run
`certbot --nginx`. The setup script never overwrites a site that certbot has changed.
