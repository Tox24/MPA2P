#!/bin/sh
set -eu

# Use rpc_secret from the mounted /etc/garage.toml so CLI and server always match.
unset GARAGE_RPC_SECRET

GARAGE_BIN="${GARAGE_BIN:-/usr/local/bin/garage}"
if [ ! -x "$GARAGE_BIN" ]; then
    GARAGE_BIN="/garage"
fi

ACCESS_KEY="${GARAGE_ACCESS_KEY:-GK0123456789abcdef01234567}"
SECRET_KEY="${GARAGE_SECRET_KEY:-0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef}"
BUCKET="${GARAGE_BUCKET:-lakehouse}"

echo "[garage-init] Waiting for Garage node readiness..."
NODE_ID=""
i=0
while [ "$i" -lt 60 ]; do
    if STATUS_OUT=$("$GARAGE_BIN" status 2>/dev/null); then
        NODE_ID=$(printf '%s\n' "$STATUS_OUT" | awk 'length($1) >= 16 && $1 ~ /^[0-9a-f]+$/ {print $1; exit}')
        if [ -n "$NODE_ID" ]; then
            break
        fi
    fi
    i=$((i + 1))
    sleep 1
done

if [ -z "$NODE_ID" ]; then
    echo "[garage-init] ERROR: Timed out waiting for Garage node ID." >&2
    exit 1
fi
echo "[garage-init] Discovered node ID: $NODE_ID"

LAYOUT_OUT=$("$GARAGE_BIN" layout show)
CURRENT_VER=$(printf '%s\n' "$LAYOUT_OUT" | awk -F': ' '/Current cluster layout version/ {print $2; exit}')
if [ "${CURRENT_VER:-0}" = "0" ] || printf '%s\n' "$STATUS_OUT" | grep -q "NO ROLE ASSIGNED"; then
    NEXT_VER=$(( ${CURRENT_VER:-0} + 1 ))
    echo "[garage-init] Assigning layout (-z dc1 -c 20G) and applying version $NEXT_VER..."
    "$GARAGE_BIN" layout assign -z dc1 -c 20G "$NODE_ID"
    "$GARAGE_BIN" layout apply --version "$NEXT_VER"
else
    echo "[garage-init] Cluster layout already applied (version ${CURRENT_VER})."
fi

if "$GARAGE_BIN" key info "$ACCESS_KEY" >/dev/null 2>&1; then
    echo "[garage-init] Access key $ACCESS_KEY already exists."
else
    echo "[garage-init] Importing access key $ACCESS_KEY..."
    "$GARAGE_BIN" key import --yes -n mpa2p "$ACCESS_KEY" "$SECRET_KEY"
fi

if "$GARAGE_BIN" bucket info "$BUCKET" >/dev/null 2>&1; then
    echo "[garage-init] Bucket '$BUCKET' already exists."
else
    echo "[garage-init] Creating bucket '$BUCKET'..."
    "$GARAGE_BIN" bucket create "$BUCKET"
fi

echo "[garage-init] Granting read/write/owner permissions on '$BUCKET' to '$ACCESS_KEY'..."
"$GARAGE_BIN" bucket allow --read --write --owner "$BUCKET" --key "$ACCESS_KEY"

echo "[garage-init] Initialization complete."
