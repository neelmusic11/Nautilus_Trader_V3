#!/usr/bin/env bash
# init-sidecar-certs.sh — generate CA + server + client certs for the
# instrument-provider sidecar (A4.T2, §9.6.2 mTLS).
#
# Generates a self-signed CA, a server cert for the sidecar service, and
# a client cert for strategy containers. Idempotent — existing certs are
# left alone (delete them to regenerate).
#
# Files produced under ./secrets/sidecar/:
#   sidecar_ca.crt        + sidecar_ca.key        — internal CA
#   sidecar_server.crt    + sidecar_server.key    — server cert (CN=instrument-provider)
#   sidecar_client.crt    + sidecar_client.key    — shared client cert
#
# Strategy containers mount sidecar_ca.crt + sidecar_client.{crt,key} read-only;
# the sidecar mounts sidecar_ca.crt + sidecar_server.{crt,key}.

set -euo pipefail
REPO_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$REPO_ROOT"

CERTS_DIR="${REPO_ROOT}/secrets/sidecar"
mkdir -p "$CERTS_DIR"
chmod 700 "$CERTS_DIR"

# Cert validity (years)
CA_VALIDITY_DAYS=3650
SERVER_VALIDITY_DAYS=1825
CLIENT_VALIDITY_DAYS=1825

# Cert subjects
CA_SUBJECT="/CN=NT-V3 sidecar CA"
SERVER_SUBJECT="/CN=instrument-provider"
CLIENT_SUBJECT="/CN=strategy-client"

# Subject Alternative Names for the server cert (docker network names + IP).
SERVER_SAN="DNS:nt-v3-instrument-provider,DNS:instrument-provider,DNS:localhost,IP:127.0.0.1"

GRN='\033[0;32m'; YEL='\033[0;33m'; BLU='\033[0;34m'; RST='\033[0m'
log() { echo -e "${BLU}[sidecar-certs]${RST} $*"; }
ok()  { echo -e "${GRN}[ ok ]${RST} $*"; }
warn(){ echo -e "${YEL}[warn]${RST} $*"; }

write_or_skip() {
  local file="$1"
  if [[ -s "$file" ]]; then
    warn "${file##*/} already exists — keeping. Delete to regenerate."
    return 1
  fi
  return 0
}

# ── 1. Self-signed CA ────────────────────────────────────────────────────────
if write_or_skip "$CERTS_DIR/sidecar_ca.crt"; then
  openssl req -x509 -nodes -newkey rsa:4096 \
    -keyout "$CERTS_DIR/sidecar_ca.key" \
    -out    "$CERTS_DIR/sidecar_ca.crt" \
    -days   "$CA_VALIDITY_DAYS" \
    -subj   "$CA_SUBJECT" \
    >/dev/null 2>&1
  chmod 600 "$CERTS_DIR/sidecar_ca.key"
  chmod 644 "$CERTS_DIR/sidecar_ca.crt"
  ok "Wrote CA cert + key"
fi

# ── 2. Server cert (signed by CA) ────────────────────────────────────────────
if write_or_skip "$CERTS_DIR/sidecar_server.crt"; then
  openssl req -new -nodes -newkey rsa:2048 \
    -keyout "$CERTS_DIR/sidecar_server.key" \
    -out    "$CERTS_DIR/sidecar_server.csr" \
    -subj   "$SERVER_SUBJECT" \
    >/dev/null 2>&1

  openssl x509 -req -in "$CERTS_DIR/sidecar_server.csr" \
    -CA       "$CERTS_DIR/sidecar_ca.crt" \
    -CAkey    "$CERTS_DIR/sidecar_ca.key" \
    -CAcreateserial \
    -out      "$CERTS_DIR/sidecar_server.crt" \
    -days     "$SERVER_VALIDITY_DAYS" \
    -extfile <(printf "subjectAltName=%s" "$SERVER_SAN") \
    >/dev/null 2>&1
  rm -f "$CERTS_DIR/sidecar_server.csr"
  chmod 600 "$CERTS_DIR/sidecar_server.key"
  chmod 644 "$CERTS_DIR/sidecar_server.crt"
  ok "Wrote server cert + key (SAN=$SERVER_SAN)"
fi

# ── 3. Client cert (shared across strategy containers) ───────────────────────
if write_or_skip "$CERTS_DIR/sidecar_client.crt"; then
  openssl req -new -nodes -newkey rsa:2048 \
    -keyout "$CERTS_DIR/sidecar_client.key" \
    -out    "$CERTS_DIR/sidecar_client.csr" \
    -subj   "$CLIENT_SUBJECT" \
    >/dev/null 2>&1

  openssl x509 -req -in "$CERTS_DIR/sidecar_client.csr" \
    -CA       "$CERTS_DIR/sidecar_ca.crt" \
    -CAkey    "$CERTS_DIR/sidecar_ca.key" \
    -CAcreateserial \
    -out      "$CERTS_DIR/sidecar_client.crt" \
    -days     "$CLIENT_VALIDITY_DAYS" \
    >/dev/null 2>&1
  rm -f "$CERTS_DIR/sidecar_client.csr"
  chmod 600 "$CERTS_DIR/sidecar_client.key"
  chmod 644 "$CERTS_DIR/sidecar_client.crt"
  ok "Wrote client cert + key"
fi

# Drop the CA private key permission down: only the cert-rotation operator
# should ever need it; this prevents the sidecar/clients from accidentally
# having signing authority.
chmod 600 "$CERTS_DIR/sidecar_ca.key"

echo ""
ok "Sidecar cert chain ready under ${CERTS_DIR}/"
ls -la "$CERTS_DIR/"
