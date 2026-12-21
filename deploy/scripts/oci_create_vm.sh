#!/usr/bin/env bash
# Keep trying to create the Always Free Ampere A1 VM until OCI has capacity.
# Runs on your laptop with the OCI CLI. Setup: docs/oci-setup.md, "Out of host capacity".
#
#   bash deploy/scripts/oci_create_vm.sh                     # 2 OCPU / 12 GB, retry every 120 s
#   OCPUS=1 MEMORY_GB=6 bash deploy/scripts/oci_create_vm.sh # smaller shape fits gaps more often
#   INTERVAL=300 MAX_ATTEMPTS=100 bash deploy/scripts/oci_create_vm.sh
#
# It looks everything up by name (compartment "autoshield", subnet "public subnet-autoshield-vcn",
# the newest non-Minimal Canonical Ubuntu 24.04 image for the A1 shape), retries only on capacity
# and rate-limit errors, and stops on anything else (bad credentials, limits, wrong names).
# It never creates a second VM: it exits if one named $VM_NAME already exists.
set -euo pipefail

COMPARTMENT_NAME="${COMPARTMENT_NAME:-autoshield}"
SUBNET_NAME="${SUBNET_NAME:-public subnet-autoshield-vcn}"
VM_NAME="${VM_NAME:-autoshield-vm}"
SHAPE="VM.Standard.A1.Flex"
OCPUS="${OCPUS:-2}"
MEMORY_GB="${MEMORY_GB:-12}"
SSH_KEY="${SSH_KEY:-$HOME/.ssh/oci_autoshield.pub}"
INTERVAL="${INTERVAL:-120}"
MAX_ATTEMPTS="${MAX_ATTEMPTS:-0}" # 0 = no limit
OCI_CONFIG="${OCI_CLI_CONFIG_FILE:-$HOME/.oci/config}"
PROFILE="${OCI_CLI_PROFILE:-DEFAULT}"

log() { printf '[%s] %s\n' "$(date '+%H:%M:%S')" "$*"; }
die() { printf '\033[1;31mERROR: %s\033[0m\n' "$*" >&2; exit 1; }
notify() {
  printf '\a'
  command -v notify-send >/dev/null 2>&1 && notify-send "AutoShield VM" "$1" 2>/dev/null || true
}

# OCI's free limits are 4 OCPU / 24 GB in total, and A1 needs 1-64 GB per OCPU.
(( OCPUS >= 1 && OCPUS <= 4 && MEMORY_GB >= 1 && MEMORY_GB <= 24 )) ||
  die "OCPUS must be 1-4 and MEMORY_GB 1-24 to stay within Always Free"

command -v oci >/dev/null 2>&1 || die "OCI CLI not found. Install it: uv tool install oci-cli"
[[ -f $OCI_CONFIG ]] || die "no $OCI_CONFIG: create an API key first (docs/oci-setup.md)"
[[ -f $SSH_KEY ]] || die "no SSH public key at $SSH_KEY (ssh-keygen -t ed25519 -f ${SSH_KEY%.pub})"

# Tenancy OCID from the chosen profile in ~/.oci/config.
TENANCY=$(awk -v p="[$PROFILE]" '
  $0 == p { inside = 1; next }
  /^\[/ { inside = 0 }
  inside && $1 ~ /^tenancy/ { sub(/^[^=]*=[ \t]*/, ""); print; exit }' "$OCI_CONFIG")
[[ $TENANCY == ocid1.tenancy.* ]] || die "no tenancy= line in profile [$PROFILE] of $OCI_CONFIG"

q() { oci "$@" --raw-output 2>&1; } # one value from a --query

log "Looking up resources (checks the API key too)"
COMP=$(q iam compartment list --compartment-id "$TENANCY" --compartment-id-in-subtree true --all \
  --name "$COMPARTMENT_NAME" --query 'data[0].id') ||
  die "API call failed. Check ~/.oci/config and the API key:"$'\n'"$COMP"
[[ $COMP == ocid1.compartment.* ]] || die "compartment '$COMPARTMENT_NAME' not found"

AD=$(q iam availability-domain list --compartment-id "$TENANCY" --query 'data[0].name')
SUBNET=$(q network subnet list --compartment-id "$COMP" --display-name "$SUBNET_NAME" \
  --query 'data[0].id')
[[ $SUBNET == ocid1.subnet.* ]] || die "subnet '$SUBNET_NAME' not found in '$COMPARTMENT_NAME'"

IMAGE=$(q compute image list --compartment-id "$COMP" --operating-system "Canonical Ubuntu" \
  --operating-system-version "24.04" --shape "$SHAPE" --sort-by TIMECREATED --sort-order DESC \
  --all --query "data[?!contains(\"display-name\", 'Minimal')] | [0].\"display-name\"")
IMAGE_ID=$(q compute image list --compartment-id "$COMP" --operating-system "Canonical Ubuntu" \
  --operating-system-version "24.04" --shape "$SHAPE" --sort-by TIMECREATED --sort-order DESC \
  --all --query "data[?!contains(\"display-name\", 'Minimal')] | [0].id")
[[ $IMAGE_ID == ocid1.image.* ]] || die "no Ubuntu 24.04 image for $SHAPE found"

log "Compartment: $COMPARTMENT_NAME   AD: $AD"
log "Subnet:      $SUBNET_NAME"
log "Image:       $IMAGE"
log "Shape:       $SHAPE, $OCPUS OCPU / $MEMORY_GB GB"

existing_vm() {
  oci compute instance list --compartment-id "$COMP" --display-name "$VM_NAME" --all \
    --query "data[?\"lifecycle-state\" != 'TERMINATED' && \"lifecycle-state\" != 'TERMINATING'] | [0].id" \
    --raw-output 2>/dev/null || true
}

report_ip() {
  local id=$1 ip
  ip=$(oci compute instance list-vnics --instance-id "$id" --query 'data[0]."public-ip"' \
    --raw-output 2>/dev/null || true)
  log "VM is RUNNING. Public IP: ${ip:-unknown (see the console)}"
  echo "Next: ssh -i ${SSH_KEY%.pub} ubuntu@${ip:-<public-ip>}"
  notify "VM created. Public IP: ${ip:-see console}"
}

id=$(existing_vm)
if [[ $id == ocid1.instance.* ]]; then
  log "A VM named '$VM_NAME' already exists: not creating another."
  report_ip "$id"
  exit 0
fi

attempt=0
while :; do
  attempt=$((attempt + 1))
  log "Attempt $attempt: launching $VM_NAME"
  set +e
  out=$(oci compute instance launch \
    --compartment-id "$COMP" \
    --availability-domain "$AD" \
    --display-name "$VM_NAME" \
    --shape "$SHAPE" \
    --shape-config "{\"ocpus\": $OCPUS, \"memoryInGBs\": $MEMORY_GB}" \
    --image-id "$IMAGE_ID" \
    --subnet-id "$SUBNET" \
    --assign-public-ip true \
    --ssh-authorized-keys-file "$SSH_KEY" \
    --instance-options '{"areLegacyImdsEndpointsDisabled": true}' \
    --wait-for-state RUNNING --wait-for-state TERMINATED \
    --max-wait-seconds 900 \
    --query 'data.{id: id, state: "lifecycle-state"}' 2>&1)
  rc=$?
  set -e

  if [[ $rc -eq 0 && $out == *'"RUNNING"'* ]]; then
    id=$(grep -oE 'ocid1\.instance[^"]+' <<<"$out" | head -1)
    report_ip "$id"
    exit 0
  fi

  wait=$INTERVAL
  case $out in
    *"Out of host capacity"* | *"Out of capacity"* | *InternalError*)
      log "No capacity yet." ;;
    *TooManyRequests*)
      wait=$((INTERVAL * 3))
      log "Rate-limited by OCI: waiting longer." ;;
    *'"TERMINATED"'*)
      log "Launch was accepted but the VM was terminated (capacity). Retrying." ;;
    *LimitExceeded* | *QuotaExceeded*)
      die "a service limit was hit. Another A1 VM may already use the free OCPUs:"$'\n'"$out" ;;
    *)
      die "unexpected error, not retrying:"$'\n'"$out" ;;
  esac

  if (( MAX_ATTEMPTS > 0 && attempt >= MAX_ATTEMPTS )); then
    die "gave up after $attempt attempts"
  fi
  # Someone (the console or a stack Apply) may have created it meanwhile.
  id=$(existing_vm)
  if [[ $id == ocid1.instance.* ]]; then
    log "'$VM_NAME' now exists (created elsewhere): stopping."
    report_ip "$id"
    exit 0
  fi
  log "Next try in ${wait}s (Ctrl+C to stop)"
  sleep "$wait"
done
