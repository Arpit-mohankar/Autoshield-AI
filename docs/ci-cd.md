# CI/CD: GitHub Actions + GHCR

Three workflows in `.github/workflows/`:

| Workflow | Runs on | Does |
|---|---|---|
| `ci.yml` | every pull request (and as stage 1 of every deploy) | backend: ruff + pytest against a throwaway Postgres + pgvector; frontend: lint, typecheck, Vitest, build; deploy scripts: shellcheck. No OpenAI calls. |
| `deploy.yml` | every push to `main` (merging a PR), or by hand | CI → build the `app` and `web` images for arm64 on a native ARM runner → push to GHCR → SSH to the server → `deploy.sh` pulls and restarts → smoke test checks the live site serves the new commit |
| `evals.yml` | by hand only (costs OpenAI credit, ~$0.55 for a full run) | seeds a throwaway database, ingests the knowledge base, runs the eval suite; report in the run summary |

```
merge PR ─► CI ─► build app + web (arm64) ─► ghcr.io/<owner>/autoshield-{app,web}:<sha>
                                                     │
            smoke test ◄── deploy.sh on EC2 ◄── ssh "deploy <sha>" (restricted key)
            /health commit == sha, /ready ok    pull, recreate, wait, roll back on failure
```

**Images:** `ghcr.io/<owner>/autoshield-app:<sha>` and `…-web:<sha>`, plus `:latest`. The server
runs the sha tags (pinned in `backend/.env` as `APP_IMAGE` / `WEB_IMAGE`), so every deploy is
exact and a rollback is one command. `/health` reports the commit each image was built from.

## How GitHub gets into the server

GitHub's runners have no fixed IP, so the security group allows SSH (22) from anywhere. Login
is key-only (password login is off on Ubuntu's EC2 images). GitHub has its **own key**, which
`~ubuntu/.ssh/authorized_keys` restricts to one forced command:

```
command="/bin/bash /opt/autoshield/deploy/scripts/deploy.sh",restrict ssh-ed25519 AAAA… autoshield-github-deploy
```

Whatever that key asks for, the server runs only `deploy.sh`, which accepts only
`deploy <sha>` for a commit already on `origin/main`: no shell, no port forwarding, no other
commands. If the key leaked, the worst anyone could do is redeploy a commit of `main`.

The registry token travels on stdin: the job's `GITHUB_TOKEN` (valid only while the job runs),
and `deploy.sh` logs out of GHCR after pulling. No registry credential stays on the server.

## One-time setup

1. **Security group:** EC2 → Security Groups → `autoshield-sg` → Edit inbound rules → SSH rule →
   Source **Anywhere-IPv4** (`0.0.0.0/0`) → Save.
2. **Deploy key** (on your laptop, in the repo):
   ```bash
   ssh-keygen -t ed25519 -N "" -C autoshield-github-deploy -f /tmp/deploy_key
   # server: allow the key to run deploy.sh only
   ssh -i ~/.ssh/autoshield-key.pem ubuntu@<elastic-ip> \
     "echo 'command=\"/bin/bash /opt/autoshield/deploy/scripts/deploy.sh\",restrict $(cat /tmp/deploy_key.pub)' >> ~/.ssh/authorized_keys"
   # GitHub: the private key, the server's host key, the address
   gh secret set DEPLOY_SSH_KEY < /tmp/deploy_key
   ssh-keyscan -t ed25519 <elastic-ip> | gh secret set DEPLOY_KNOWN_HOSTS
   gh variable set DEPLOY_HOST --body <elastic-ip>
   gh variable set DEPLOY_URL --body https://<domain>   # once HTTPS is set up (aws-setup.md step 6)
   rm /tmp/deploy_key /tmp/deploy_key.pub
   ```
3. **Evals** (optional): `gh secret set OPENAI_API_KEY` and paste a low-limit key;
   `gh secret set LANGSMITH_API_KEY` only if you tick "upload".
4. **After the first deploy:** make the two packages public (GitHub → your profile →
   Packages → `autoshield-app` → Package settings → Change visibility → Public; same for
   `autoshield-web`). Deploys work either way; public images also let `deploy.sh` and
   `setup_ec2.sh` pull them by hand for a rollback, and show them on the repo page.

## Day to day

| Task | How |
|---|---|
| Deploy | merge a PR into `main`. Watch it under **Actions → Deploy**. |
| Redeploy `main` | Actions → Deploy → **Run workflow** |
| Roll back | on the server: `bash /opt/autoshield/deploy/scripts/deploy.sh <older-sha>` (as ubuntu, no sudo), or re-run that commit's Deploy run |
| Which commit is live? | `curl http://<elastic-ip>/health` → `"commit"` |
| Run evals | Actions → Evals → **Run workflow** (choose a suite, a limit, upload) |

**What a deploy doesn't change:** the host Nginx site (`deploy/nginx/*.conf`) and the systemd unit (they live outside
Docker and need root). After changing a file in `deploy/nginx/` or
`deploy/systemd/autoshield.service`, run `sudo bash /opt/autoshield/deploy/scripts/setup_ec2.sh`
on the server once; with images pinned, it pulls them instead of building.

**When a deploy fails:**
- *CI or build red:* nothing reached the server. Fix and merge again.
- *"could not pull the images":* nothing changed on the server. Check the packages exist in GHCR.
- *"did not become ready … rolling back":* the server is back on the previous version; the
  job log shows the last 40 lines of the app log.
- *SSH "Permission denied" / "Host key verification failed":* the `DEPLOY_*` secrets don't
  match the server (new instance or new Elastic IP): redo step 2.
