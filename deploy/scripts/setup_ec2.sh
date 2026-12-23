#!/usr/bin/env bash
# Prepare an AWS EC2 Ubuntu 26.04 (or 24.04) instance (t4g.small, arm64, 2 GB RAM) and deploy
# AutoShield on it. Step-by-step console guide: docs/aws-setup.md
#
# First run (on the instance):
#   curl -fsSL https://raw.githubusercontent.com/<user>/<repo>/<branch>/deploy/scripts/setup_ec2.sh \
#     | sudo bash -s -- https://github.com/<user>/<repo>.git <branch>
#
# Safe to re-run. A later run pulls the latest code, rebuilds and restarts:
#   sudo bash /opt/autoshield/deploy/scripts/setup_ec2.sh
#
# HTTPS: point a domain at the server's IP, then run once with it (saved in backend/.env,
# so later runs keep HTTPS without repeating it):
#   sudo DOMAIN=autoshield.duckdns.org bash /opt/autoshield/deploy/scripts/setup_ec2.sh
#
# What it does:
#   1. adds a swap file (SWAP_GB, default 4): the stack runs in ~300 MB, but building
#      the images needs more than the instance's 2 GB of RAM
#   2. installs Docker Engine + compose plugin, Nginx, certbot, git
#   3. clones the repo to /opt/autoshield (or pulls it)
#   4. creates backend/.env with a random Postgres password (never overwrites it)
#   5. installs the Nginx site (HTTPS with a Let's Encrypt certificate when DOMAIN is set)
#      and the systemd unit
#   6. builds the images and starts the stack, then waits for /ready
# Ports are opened in the EC2 security group, not on the instance: Ubuntu's EC2 images
# have no host firewall rules, and ufw is left off (it conflicts with Docker's rules).
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/autoshield}"
SWAP_GB="${SWAP_GB:-4}"
DEPLOY_USER="${SUDO_USER:-ubuntu}"
[[ $DEPLOY_USER == root ]] && DEPLOY_USER=ubuntu
ENV_FILE="$APP_DIR/backend/.env"
NGINX_SITE=/etc/nginx/sites-available/autoshield
NGINX_SNIPPET=/etc/nginx/snippets/autoshield-common.conf
ACME_ROOT=/var/www/certbot
UNIT=/etc/systemd/system/autoshield.service

log() { printf '\n\033[1;32m==> %s\033[0m\n' "$*"; }
warn() { printf '\033[1;33mWARNING: %s\033[0m\n' "$*" >&2; }
die() { printf '\033[1;31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }
as_user() { sudo -u "$DEPLOY_USER" -H "$@"; }
compose() { docker compose -f "$APP_DIR/deploy/docker-compose.yml" --env-file "$ENV_FILE" "$@"; }

preflight() {
  [[ $EUID -eq 0 ]] || die "run it with sudo"
  # shellcheck source=/dev/null
  . /etc/os-release
  [[ ${ID:-} == ubuntu ]] || die "this script expects Ubuntu (found ${ID:-unknown})"
  id "$DEPLOY_USER" >/dev/null 2>&1 || die "user $DEPLOY_USER does not exist"
  if [[ -z $REPO_URL && ! -d $APP_DIR/.git ]]; then
    die "usage: sudo bash setup_ec2.sh <repo-url> [branch]"
  fi
  export DEBIAN_FRONTEND=noninteractive
}

add_swap() {
  if [[ $SWAP_GB == 0 ]]; then
    log "SWAP_GB=0: skipping swap"
  elif [[ -n $(swapon --show --noheadings) ]]; then
    log "Swap already on: $(swapon --show --noheadings | awk '{ print $1, $3 }' | paste -sd ' ')"
  else
    log "Adding a ${SWAP_GB} GB swap file"
    fallocate -l "${SWAP_GB}G" /swapfile
    chmod 600 /swapfile
    mkswap /swapfile >/dev/null
    swapon /swapfile
    grep -q '^/swapfile ' /etc/fstab || echo '/swapfile none swap sw 0 0' >>/etc/fstab
  fi
  # Prefer RAM and use swap only under pressure (Ubuntu's default of 60 swaps sooner).
  echo 'vm.swappiness=10' >/etc/sysctl.d/99-autoshield-swap.conf
  sysctl -q -p /etc/sysctl.d/99-autoshield-swap.conf
}

install_packages() {
  log "Installing base packages"
  apt-get update -q
  apt-get install -y -q ca-certificates curl git openssl nginx certbot python3-certbot-nginx
}

install_docker() {
  if ! command -v docker >/dev/null 2>&1; then
    log "Installing Docker Engine"
    install -m 0755 -d /etc/apt/keyrings
    curl -fsSL https://download.docker.com/linux/ubuntu/gpg -o /etc/apt/keyrings/docker.asc
    chmod a+r /etc/apt/keyrings/docker.asc
    # shellcheck source=/dev/null
    . /etc/os-release
    echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.asc]" \
      "https://download.docker.com/linux/ubuntu ${UBUNTU_CODENAME:-$VERSION_CODENAME} stable" \
      >/etc/apt/sources.list.d/docker.list
    apt-get update -q
    apt-get install -y -q docker-ce docker-ce-cli containerd.io docker-buildx-plugin \
      docker-compose-plugin
  else
    log "Docker already installed: $(docker --version)"
  fi
  systemctl enable --now docker
  # Lets you run `docker compose ...` without sudo after your next SSH login.
  usermod -aG docker "$DEPLOY_USER"
}

fetch_code() {
  if [[ -d $APP_DIR/.git ]]; then
    [[ -z $BRANCH ]] && BRANCH=$(as_user git -C "$APP_DIR" rev-parse --abbrev-ref HEAD)
    log "Updating $APP_DIR to the latest $BRANCH"
    as_user git -C "$APP_DIR" fetch --prune origin
    as_user git -C "$APP_DIR" checkout "$BRANCH"
    as_user git -C "$APP_DIR" pull --ff-only origin "$BRANCH"
  else
    BRANCH=${BRANCH:-main}
    log "Cloning $REPO_URL ($BRANCH) into $APP_DIR"
    install -d -o "$DEPLOY_USER" -g "$DEPLOY_USER" "$APP_DIR"
    as_user git clone --branch "$BRANCH" "$REPO_URL" "$APP_DIR"
  fi
  [[ -f $APP_DIR/deploy/docker-compose.yml ]] ||
    die "$BRANCH has no deploy/docker-compose.yml: is it the right branch?"
}

create_env() {
  if [[ -f $ENV_FILE ]]; then
    log "Keeping existing backend/.env"
  else
    log "Creating backend/.env with a random Postgres password"
    local pw
    pw=$(openssl rand -hex 24)
    sed -e "s/change-me-to-a-long-random-string/${pw}/g" \
      -e "s/^APP_ENV=.*/APP_ENV=production/" \
      "$APP_DIR/backend/.env.example" >"$ENV_FILE"
  fi
  chown "$DEPLOY_USER:$DEPLOY_USER" "$ENV_FILE"
  chmod 600 "$ENV_FILE"
}

env_value() { sed -n "s/^$1=//p" "$ENV_FILE" | tail -1; }

set_env_value() { # KEY VALUE: replace the line, or append it
  if grep -q "^$1=" "$ENV_FILE"; then
    sed -i "s|^$1=.*|$1=$2|" "$ENV_FILE"
  else
    printf '%s=%s\n' "$1" "$2" >>"$ENV_FILE"
  fi
}

reload_nginx() {
  nginx -t
  systemctl enable nginx
  systemctl reload nginx 2>/dev/null || systemctl restart nginx
}

# Let's Encrypt certificate for $DOMAIN through the HTTP-01 challenge, served by the HTTP
# site from $ACME_ROOT. certbot.timer renews it; the deploy hook (saved in certbot's renewal
# config) reloads Nginx so the new certificate is used.
get_certificate() {
  local ip resolved
  ip=$(public_ip)
  resolved=$(getent ahostsv4 "$DOMAIN" | awk 'NR == 1 { print $1 }')
  [[ -n $resolved ]] || die "$DOMAIN does not resolve yet: point it at ${ip:-the Elastic IP} and retry"
  [[ -z $ip || $resolved == "$ip" ]] ||
    die "$DOMAIN points at $resolved, but this server is $ip: fix the DNS record and retry"
  log "Getting a Let's Encrypt certificate for $DOMAIN"
  certbot certonly --webroot -w "$ACME_ROOT" -d "$DOMAIN" --non-interactive --agree-tos \
    --register-unsafely-without-email --deploy-hook "systemctl reload nginx"
}

install_nginx_site() {
  DOMAIN="${DOMAIN:-$(env_value DOMAIN)}"
  if [[ -n $DOMAIN ]]; then
    [[ $DOMAIN =~ ^[A-Za-z0-9.-]+$ ]] || die "DOMAIN must be a bare host name, e.g. autoshield.duckdns.org"
    set_env_value DOMAIN "$DOMAIN"
  fi
  log "Installing the Nginx site${DOMAIN:+ for $DOMAIN}"
  install -d -m 0755 "$ACME_ROOT"
  install -m 0644 "$APP_DIR/deploy/nginx/autoshield-common.conf" "$NGINX_SNIPPET"
  ln -sf "$NGINX_SITE" /etc/nginx/sites-enabled/autoshield
  rm -f /etc/nginx/sites-enabled/default # also claims default_server on port 80

  local cert="/etc/letsencrypt/live/$DOMAIN/fullchain.pem"
  if [[ -n $DOMAIN && ! -f $cert ]]; then
    # The HTTP site first: it answers the certificate challenge.
    install -m 0644 "$APP_DIR/deploy/nginx/autoshield.conf" "$NGINX_SITE"
    reload_nginx
    get_certificate
  fi
  if [[ -n $DOMAIN ]]; then
    sed "s/__DOMAIN__/$DOMAIN/g" "$APP_DIR/deploy/nginx/autoshield-https.conf" >"$NGINX_SITE"
    chmod 0644 "$NGINX_SITE"
  else
    install -m 0644 "$APP_DIR/deploy/nginx/autoshield.conf" "$NGINX_SITE"
  fi
  reload_nginx
}

install_unit() {
  log "Installing the systemd unit"
  sed "s|/opt/autoshield|${APP_DIR}|g" "$APP_DIR/deploy/systemd/autoshield.service" >"$UNIT"
  chmod 0644 "$UNIT"
  systemctl daemon-reload
  systemctl enable autoshield
}

keys_missing() {
  grep -q "PASTE-YOUR-KEY-HERE" "$ENV_FILE" || ! grep -q '^OPENAI_API_KEY=..' "$ENV_FILE"
}

start_stack() {
  if grep -q '^APP_IMAGE=' "$ENV_FILE"; then
    # CI/CD (deploy.yml + deploy.sh) has pinned prebuilt GHCR images: pull, don't build.
    # Private images need a `docker login ghcr.io` first; see docs/ci-cd.md.
    log "Pulling the CI-built images pinned in backend/.env"
    compose pull app web
  else
    log "Building the images (the first build on a t4g.small takes about 10 minutes)"
    # One image at a time: building both in parallel doubles the peak memory on 2 GB.
    compose build --pull app
    compose build --pull web
  fi
  if systemctl is-active --quiet autoshield; then
    log "Recreating changed containers"
    compose up -d --remove-orphans
  else
    log "Starting the stack"
    systemctl start autoshield
  fi
}

public_ip() {
  # EC2 instance metadata (IMDSv2: get a session token first). Empty if unavailable.
  local token
  token=$(curl -fsS -m 2 -X PUT http://169.254.169.254/latest/api/token \
    -H "X-aws-ec2-metadata-token-ttl-seconds: 60" 2>/dev/null) || return 0
  curl -fsS -m 2 -H "X-aws-ec2-metadata-token: $token" \
    http://169.254.169.254/latest/meta-data/public-ipv4 2>/dev/null || true
}

wait_ready() {
  log "Waiting for the app (first boot loads the knowledge base, about a minute)"
  local body="" ip
  for _ in $(seq 1 60); do
    # Straight to the app: with HTTPS, port 80 only redirects.
    if body=$(curl -fsS http://127.0.0.1:8000/ready 2>/dev/null); then
      log "AutoShield is up: $body"
      if [[ -n ${DOMAIN:-} ]]; then
        echo "Open https://${DOMAIN}/ in your browser."
      else
        ip=$(public_ip)
        echo "Open http://${ip:-<public-ip>}/ in your browser."
      fi
      return 0
    fi
    sleep 5
  done
  warn "not ready after 5 minutes. Check: docker compose -f $APP_DIR/deploy/docker-compose.yml --env-file $ENV_FILE logs app --tail 100"
  return 1
}

main() {
  REPO_URL="${1:-${REPO_URL:-}}"
  BRANCH="${2:-${BRANCH:-}}"
  preflight
  add_swap
  install_packages
  install_docker
  fetch_code
  create_env
  install_nginx_site
  install_unit
  if keys_missing; then
    log "Almost done: add your API keys, then run this script again"
    echo "  nano $ENV_FILE        # set OPENAI_API_KEY (and LANGSMITH_* if you want tracing)"
    echo "  sudo bash $APP_DIR/deploy/scripts/setup_ec2.sh"
    exit 0
  fi
  start_stack
  wait_ready
}

# Wrapped in main so bash reads the whole file before running: a re-run pulls new code,
# which may replace this very script mid-run.
main "$@"
