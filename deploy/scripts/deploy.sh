#!/usr/bin/env bash
# Deploy one commit of main from its prebuilt GHCR images (built by .github/workflows/deploy.yml).
# Runs on the server as the ubuntu user, in two ways:
#
#   1. From GitHub Actions, as the forced command of the deploy key in
#      ~ubuntu/.ssh/authorized_keys (that key can run nothing else):
#        command="/bin/bash /opt/autoshield/deploy/scripts/deploy.sh",restrict ssh-ed25519 AAAA... autoshield-github-deploy
#      The job sends "deploy <sha>" as the command and a registry token on stdin.
#   2. By hand, to roll back or redeploy (as ubuntu, not with sudo):
#        bash /opt/autoshield/deploy/scripts/deploy.sh <sha>    # a commit on main
#        bash /opt/autoshield/deploy/scripts/deploy.sh          # the latest main
#
# Steps: check the commit is on origin/main, move the checkout to it (compose file and
# scripts match the images), point APP_IMAGE / WEB_IMAGE in backend/.env at its images, pull,
# recreate the containers, and wait until /health reports that commit and /ready is ok.
# If the new version doesn't come up, backend/.env and the checkout are put back and the
# previous containers restarted, and the script exits 1.
set -euo pipefail

APP_DIR="${APP_DIR:-/opt/autoshield}"
ENV_FILE="$APP_DIR/backend/.env"
LOCK=/tmp/autoshield-deploy.lock
READY_TIMEOUT=180

log() { printf '==> %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }
compose() { docker compose -f "$APP_DIR/deploy/docker-compose.yml" --env-file "$ENV_FILE" "$@"; }

# The requested commit: from the SSH command ("deploy <sha>") or the first argument.
requested_ref() {
  if [[ -n ${SSH_ORIGINAL_COMMAND:-} ]]; then
    [[ $SSH_ORIGINAL_COMMAND =~ ^deploy\ ([0-9a-f]{7,40})$ ]] ||
      die "this key may only run: deploy <commit-sha>"
    echo "${BASH_REMATCH[1]}"
  elif [[ -n ${1:-} ]]; then
    [[ $1 =~ ^[0-9a-f]{7,40}$ ]] || die "usage: deploy.sh [commit-sha on main]"
    echo "$1"
  else
    echo origin/main
  fi
}

set_env_var() { # KEY VALUE: replace the line, or append it
  if grep -q "^$1=" "$ENV_FILE"; then
    sed -i "s|^$1=.*|$1=$2|" "$ENV_FILE"
  else
    printf '%s=%s\n' "$1" "$2" >>"$ENV_FILE"
  fi
}

wait_for() { # SHA: until the app reports this commit and the knowledge base is loaded
  local commit ready
  for _ in $(seq 1 $((READY_TIMEOUT / 5))); do
    commit=$(curl -fsS -m 5 http://127.0.0.1:8000/health 2>/dev/null |
      sed -n 's/.*"commit":"\([^"]*\)".*/\1/p') || true
    ready=$(curl -fsS -m 5 http://127.0.0.1:8000/ready 2>/dev/null) || true
    if [[ $commit == "$1" && $ready == *'"status":"ok"'* ]]; then
      log "Up: commit ${commit:0:7}, $ready"
      return 0
    fi
    sleep 5
  done
  return 1
}

main() {
  [[ $EUID -ne 0 ]] || die "run as ubuntu, not root: bash $0 <sha>"
  exec 9>"$LOCK"
  flock -w 600 9 || die "another deploy is still running"

  local ref sha old_head owner prefix token=""
  ref=$(requested_ref "${1:-}")
  # A registry token on stdin (from Actions). Skipped for a manual run in a terminal.
  if [[ ! -t 0 ]]; then read -r -t 5 token || true; fi

  cd "$APP_DIR"
  git fetch -q origin main
  sha=$(git rev-parse --verify -q "$ref^{commit}") || die "unknown commit: $ref"
  git merge-base --is-ancestor "$sha" origin/main || die "$sha is not on origin/main"
  log "Deploying ${sha:0:7}: $(git log -1 --format=%s "$sha")"

  owner=$(git remote get-url origin | sed -E 's#.*github\.com[:/]([^/]+)/.*#\1#' | tr '[:upper:]' '[:lower:]')
  prefix="ghcr.io/$owner/autoshield"

  # Remember what runs now, to put it back if the new version fails.
  old_head=$(git rev-parse HEAD)
  cp -p "$ENV_FILE" "$ENV_FILE.before-deploy"

  [[ $(git rev-parse --abbrev-ref HEAD) == main ]] || git checkout -q main
  git reset -q --keep "$sha"
  set_env_var APP_IMAGE "$prefix-app:$sha"
  set_env_var WEB_IMAGE "$prefix-web:$sha"

  if [[ -n $token ]]; then
    printf '%s' "$token" | docker login ghcr.io -u "$owner" --password-stdin >/dev/null
    trap 'docker logout ghcr.io >/dev/null 2>&1 || true' EXIT
  fi
  log "Pulling images"
  if ! compose pull --quiet app web; then
    mv "$ENV_FILE.before-deploy" "$ENV_FILE"
    git reset -q --keep "$old_head"
    die "could not pull the images for ${sha:0:7} (nothing was changed)"
  fi
  [[ -z $token ]] || docker logout ghcr.io >/dev/null

  log "Recreating changed containers"
  compose up -d --remove-orphans
  if wait_for "$sha"; then
    rm -f "$ENV_FILE.before-deploy"
    # Unused images older than a week (rollbacks can pull them again from GHCR).
    docker image prune -af --filter "until=168h" >/dev/null || true
    log "Deployed ${sha:0:7}"
    return 0
  fi

  printf 'ERROR: %s did not become ready in %ss; rolling back\n' "${sha:0:7}" "$READY_TIMEOUT" >&2
  compose logs app --tail 40 >&2 || true
  mv "$ENV_FILE.before-deploy" "$ENV_FILE"
  git reset -q --keep "$old_head"
  compose up -d --remove-orphans
  exit 1
}

# One line: bash has read "exit" before main runs, so a deploy that replaces this file
# (git reset above) can't make bash continue with the new file's bytes.
main "$@"; exit
