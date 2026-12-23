# Deploying AutoShield on AWS EC2

AutoShield runs on one **EC2 t4g.small** instance (ARM/Graviton, 2 vCPU, 2 GB RAM, Ubuntu
26.04) in **Asia Pacific (Mumbai), `ap-south-1`**. Docker Compose runs the three containers
(React `web`, FastAPI `app`, Postgres + pgvector `db`), and the host's Nginx is the only public
entry point.

```
Internet ──► security group (22 from your IP, 80, 443)
         ──► host Nginx :80/:443 ─┬─ /api, /health, /ready ──► app  127.0.0.1:8000 ──► db (internal)
                                  └─ everything else ─────────► web  127.0.0.1:8080
```

Steps 1 to 4 happen in the AWS console. Step 5 runs one script on the instance. The console UI
changes from time to time, so the labels below may differ slightly.

**Memory:** the running stack uses about 300 MB (measured: app ~195 MB, db ~76 MB, web
~20 MB), so 2 GB is enough. Building the images needs more, so the setup script adds a 4 GB
swap file.

**Cost** (Mumbai, on-demand, before GST; check the AWS pricing calculator for current rates):

| Item | About |
|---|---|
| t4g.small, 24/7 | $8.20 / month |
| Elastic IP (public IPv4, $0.005/hour) | $3.65 / month |
| 30 GB gp3 disk | $2.70 / month |
| Data out (first 100 GB / month free) | $0 |
| **Total** | **~$14.50 / month** |

On the AWS Free plan this comes out of the signup credits ($100, plus up to $100 more from the
"Explore AWS" activities), which covers the plan's 6 months. Set up a zero-spend budget and a
small monthly budget before you start (Billing and Cost Management → Budgets).

---

## Before you start

- An AWS account, with the console region set to **Asia Pacific (Mumbai)** (top right).
- The code pushed to the **public** GitHub repo: the script downloads itself and the code
  from GitHub, so unpushed changes are not deployed.
- An OpenAI API key for the server (see the note in step 5).

## 1. Launch the instance

**EC2** (search bar) → **Instances** → **Launch instances**.

1. **Name:** `autoshield-server`.
2. **Application and OS Images:** **Ubuntu** → **Ubuntu Server 26.04 LTS (HVM), SSD Volume
   Type**. Set **Architecture** to **64-bit (Arm)**.
3. **Instance type:** `t4g.small`. On the Free plan, only types marked *Free tier eligible*
   can be chosen; t4g.small is one of them.
4. **Key pair (login):** **Create new key pair** → name `autoshield-key`, type **ED25519**,
   format **.pem** → **Create key pair**. The browser downloads `autoshield-key.pem`; AWS keeps
   no copy, so don't lose it. On your laptop:
   ```bash
   mv ~/Downloads/autoshield-key.pem ~/.ssh/ && chmod 400 ~/.ssh/autoshield-key.pem
   ```
5. **Network settings** → **Edit**:
   - VPC: the **default VPC**, subnet: **No preference**, **Auto-assign public IP: Enable**.
   - **Create security group**, name `autoshield-sg`, description `AutoShield web + SSH`.
   - Inbound rules:

     | Type | Source | Why |
     |---|---|---|
     | SSH (22) | **My IP** | only your laptop can log in |
     | HTTP (80) | Anywhere (`0.0.0.0/0`) | the website |
     | HTTPS (443) | Anywhere (`0.0.0.0/0`) | the website over HTTPS (step 6) |

   Port 5432 (Postgres) and ports 8000/8080 stay closed: they are only reachable from inside
   the instance.
6. **Configure storage:** **30** GiB, **gp3**.
7. **Advanced details:** leave the defaults. (t4g instances default to *Unlimited* CPU
   credits: if the CPU runs flat out for hours, AWS bills a small surplus. A demo app stays
   far below that.)
8. **Launch instance.** After a minute the **Instance state** is **Running**.

## 2. Give it a fixed IP (Elastic IP)

The automatic public IP changes every time the instance is stopped and started. An Elastic IP
stays the same, so the address you share (and your domain, step 6) keeps working.

1. **EC2** → **Network & Security** → **Elastic IPs** → **Allocate Elastic IP address** →
   **Allocate**.
2. Select it → **Actions** → **Associate Elastic IP address** → **Instance:**
   `autoshield-server` → **Associate**.

Note the address. It replaces the automatic IP, so it doesn't add a second IPv4 charge.
An Elastic IP that is **not attached** to a running instance is still billed: release it if
you ever delete the instance.

## 3. Log in over SSH

```bash
ssh -i ~/.ssh/autoshield-key.pem ubuntu@<elastic-ip>
```

Type `yes` the first time. You are now on the server: the prompt shows `ubuntu@ip-…`.

> **"Connection timed out"?** Your laptop's public IP has changed since you created the
> security group. **EC2** → **Security Groups** → `autoshield-sg` → **Edit inbound rules** →
> SSH rule → Source **My IP** → **Save rules**.

## 4. (Optional) Check the instance

```bash
uname -m          # aarch64 = ARM, as expected
free -h           # about 1.9 GB of memory, no swap yet
df -h /           # about 29 GB of disk
```

## 5. Run the setup script

On the instance (use `main` instead of `Arpit-changes` once the pull request is merged):

```bash
curl -fsSL https://raw.githubusercontent.com/Arpit-mohankar/Autoshield-AI/Arpit-changes/deploy/scripts/setup_ec2.sh \
  | sudo bash -s -- https://github.com/Arpit-mohankar/Autoshield-AI.git Arpit-changes
```

The first run adds 4 GB of swap, installs Docker, Nginx and certbot, clones the repo to
`/opt/autoshield` and creates `backend/.env` with a random Postgres password. It then stops
and asks for your API keys:

```bash
nano /opt/autoshield/backend/.env
#   OPENAI_API_KEY=sk-...          required
#   LANGSMITH_TRACING=true         optional, plus LANGSMITH_API_KEY
sudo bash /opt/autoshield/deploy/scripts/setup_ec2.sh
```

> Use a **separate OpenAI key** for the public demo, in its own OpenAI project with a low
> monthly limit. Then visitors can't use up your development credit. The app also rate-limits
> each IP (`RATE_LIMIT`, default 20/minute).

The second run builds the images on the instance (about 10 minutes the first time, one image
after the other to stay within memory), starts the stack through systemd, and waits until
`/ready` reports the knowledge base loaded. It prints the address to open:
`http://<elastic-ip>/`.

## Day to day

| Task | Command (on the instance) |
|---|---|
| Deploy the latest code | automatic: merging into `main` deploys through GitHub Actions ([ci-cd.md](ci-cd.md)). By hand: `bash /opt/autoshield/deploy/scripts/deploy.sh` |
| Apply Nginx / systemd changes | `sudo bash /opt/autoshield/deploy/scripts/setup_ec2.sh` |
| Status | `systemctl status autoshield` · `cd /opt/autoshield && docker compose -f deploy/docker-compose.yml --env-file backend/.env ps` |
| App logs | `... logs app --tail 100 -f` (same compose prefix) |
| Memory and swap | `free -h` · `docker stats --no-stream` |
| Restart | `sudo systemctl restart autoshield` |
| After editing `backend/.env` | `sudo systemctl restart autoshield` (recreates the containers, so the new values load) |

The stack starts at boot, and the containers restart on failure. Container logs are capped at
30 MB each, so they can't fill the disk.

**Stopping to save credits:** **EC2** → **Instances** → **Instance state** → **Stop** stops
the compute charge (about 55% of the bill); the disk and the Elastic IP are still billed, and
the site is down until you **Start** it again. The Elastic IP keeps the same address.

## Troubleshooting

| Symptom | Likely cause and fix |
|---|---|
| Browser times out on `http://<ip>/` | HTTP (80) is missing from `autoshield-sg` (step 1.5), or you used the old automatic IP instead of the Elastic IP. |
| `502 Bad Gateway` | Nginx is up, but the app isn't ready yet (first boot loads the knowledge base) or it crashed. Check the app logs. |
| `/ready` says `degraded`, `kb_chunks: 0` | The OpenAI key was missing or wrong at first boot. Fix `.env`, then `sudo systemctl restart autoshield`. |
| SSH times out | Your laptop's IP changed. Update the SSH rule (step 3). |
| `Permission denied (publickey)` | Wrong key or user: it must be `-i ~/.ssh/autoshield-key.pem ubuntu@…`, and the key file needs `chmod 400`. |
| Build is very slow or the instance freezes | Memory pressure during the build. Check `free -h` shows the 4 GB swap; re-running the script adds it if it's missing. |
| `permission denied` running `docker` | Log out and back in once: the script added you to the `docker` group. |

## 6. HTTPS with a free DuckDNS name

1. Go to [duckdns.org](https://www.duckdns.org) and sign in (GitHub or Google).
2. Under **domains**, type a name (e.g. `autoshield`) → **add domain**. You get
   `autoshield.duckdns.org`.
3. In the **current ip** field of that row, replace the address DuckDNS filled in (your
   laptop's) with the **Elastic IP** → **update ip**. The Elastic IP never changes, so no
   DuckDNS update script is needed.
4. Check it from your laptop: `getent hosts autoshield.duckdns.org` prints the Elastic IP.
5. On the instance:
   ```bash
   sudo DOMAIN=autoshield.duckdns.org bash /opt/autoshield/deploy/scripts/setup_ec2.sh
   ```
   It checks that the name points at this server, gets a Let's Encrypt certificate
   (`certbot certonly --webroot`, no email needed), and switches Nginx to
   `deploy/nginx/autoshield-https.conf`: HTTP redirects to HTTPS, HTTP/2, TLS 1.2+, HSTS and the
   security headers from `autoshield-common.conf`. The name is saved as `DOMAIN` in
   `backend/.env`, so later runs keep HTTPS.
6. For CI/CD, tell the smoke test the new address:
   `gh variable set DEPLOY_URL --body https://autoshield.duckdns.org`.

Renewal is automatic: `certbot.timer` renews the certificate before its 90 days run out and
reloads Nginx. Check with `sudo certbot renew --dry-run`. Certbot never edits the Nginx
files: the repo stays their source of truth, and `setup_ec2.sh` re-installs them on every run.

## Removing everything

To stop all charges: **terminate** the instance (this deletes its disk), then **release** the
Elastic IP (**Elastic IPs** → **Actions** → **Release Elastic IP addresses**). Delete the
`autoshield-sg` security group and the `autoshield-key` key pair if you no longer need them
(both are free).
