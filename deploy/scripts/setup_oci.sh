#!/usr/bin/env bash
# Prepare an OCI Ubuntu 24.04 VM (Ampere A1, arm64) and deploy AutoShield on it.
# Step-by-step console guide: docs/oci-setup.md
#
# First run (on the VM):
#   curl -fsSL https://raw.githubusercontent.com/<user>/<repo>/<branch>/deploy/scripts/setup_oci.sh \
#     | sudo bash -s -- https://github.com/<user>/<repo>.git <branch>
#
# Safe to re-run. A later run pulls the latest code, rebuilds and restarts:
#   sudo bash /opt/autoshield/deploy/scripts/setup_oci.sh
#
# What it does:
#   1. installs Docker Engine + compose plugin, Nginx, certbot, git
#   2. opens ports 80/443 in the VM's iptables (Oracle's Ubuntu images block them
#      even when the VCN security list allows them; ufw is not used, it conflicts)
#   3. clones the repo to /opt/autoshield (or pulls it)
#   4. creates backend/.env with a random Postgres password (never overwrites it)
#   5. installs the Nginx site and the systemd unit
#   6. builds the images and starts the stack, then waits for /ready
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/autoshield}"
DEPLOY_USER="${SUDO_USER:-ubuntu}"
[[ $DEPLOY_USER == root ]] && DEPLOY_USER=ubuntu
ENV_FILE="$APP_DIR/backend/.env"
NGINX_SITE=/etc/nginx/sites-available/autoshield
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
    die "usage: sudo bash setup_oci.sh <repo-url> [branch]"
  fi
  export DEBIAN_FRONTEND=noninteractive
}

install_packages() {
  log "Installing base packages"
  # Don't let iptables-persistent snapshot the current rules on install.
  echo "iptables-persistent iptables-persistent/autosave_v4 boolean false" | debconf-set-selections
  echo "iptables-persistent iptables-persistent/autosave_v6 boolean false" | debconf-set-selections
  apt-get update -q
  apt-get install -y -q ca-certificates curl git openssl nginx certbot python3-certbot-nginx \
    iptables-persistent
}

open_port() {
  local port=$1
  local rule=(-p tcp -m state --state NEW -m tcp --dport "$port" -j ACCEPT)
  # Live rule: insert before Oracle's catch-all REJECT, or it never matches.
  if ! iptables -C INPUT "${rule[@]}" 2>/dev/null; then
    local pos
    pos=$(iptables -L INPUT --line-numbers -n | awk '$2 == "REJECT" { print $1; exit }')
    if [[ -n $pos ]]; then iptables -I INPUT "$pos" "${rule[@]}"; else iptables -A INPUT "${rule[@]}"; fi
  fi
  # Persist by editing rules.v4 instead of `netfilter-persistent save`, which would
  # also save Docker's own chains and break Docker networking after a reboot.
  local file=/etc/iptables/rules.v4 line="-A INPUT ${rule[*]}"
  if [[ -f $file ]] && ! grep -qF -- "$line" "$file"; then
    if grep -q '^-A INPUT -j REJECT' "$file"; then
      sed -i "0,/^-A INPUT -j REJECT/s//${line}\n&/" "$file"
    else
      warn "no REJECT rule in $file: port $port is open now but may not survive a reboot"
    fi
  fi
}

open_firewall() {
  log "Opening ports 80 and 443 in iptables"
  open_port 80
  open_port 443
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

install_nginx_site() {
  # Phase 11's certbot edits this file to add HTTPS: never overwrite it after that.
  if [[ -f $NGINX_SITE ]] && grep -q "managed by Certbot" "$NGINX_SITE"; then
    log "Nginx site has certbot's HTTPS config: leaving it unchanged"
  else
    log "Installing the Nginx site"
    install -m 0644 "$APP_DIR/deploy/nginx/autoshield.conf" "$NGINX_SITE"
  fi
  ln -sf "$NGINX_SITE" /etc/nginx/sites-enabled/autoshield
  rm -f /etc/nginx/sites-enabled/default # also claims default_server on port 80
  nginx -t
  systemctl enable nginx
  systemctl reload nginx 2>/dev/null || systemctl restart nginx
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
  log "Building the images (first build on the VM takes a few minutes)"
  compose build --pull
  if systemctl is-active --quiet autoshield; then
    log "Recreating changed containers"
    compose up -d --remove-orphans
  else
    log "Starting the stack"
    systemctl start autoshield
  fi
}

wait_ready() {
  log "Waiting for the app (first boot loads the knowledge base, about a minute)"
  local body=""
  for _ in $(seq 1 60); do
    if body=$(curl -fsS http://127.0.0.1/ready 2>/dev/null); then
      log "AutoShield is up: $body"
      echo "Open http://<your VM's public IP>/ in your browser."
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
  install_packages
  open_firewall
  install_docker
  fetch_code
  create_env
  install_nginx_site
  install_unit
  if keys_missing; then
    log "Almost done: add your API keys, then run this script again"
    echo "  nano $ENV_FILE        # set OPENAI_API_KEY (and LANGSMITH_* if you want tracing)"
    echo "  sudo bash $APP_DIR/deploy/scripts/setup_oci.sh"
    exit 0
  fi
  start_stack
  wait_ready
}

# Wrapped in main so bash reads the whole file before running: a re-run pulls new code,
# which may replace this very script mid-run.
main "$@"
