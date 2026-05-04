# Binance API Setup — step by step

Complete walkthrough for generating Binance API credentials and getting them into NT-V3's secret files. Two paths:

- **Demo (paper trading)** — required to start, no real money. Uses `demo-api.binance.com` and `demo-fapi.binance.com`. Account is your normal Binance account in "Demo Trading" mode.
- **Live (real funds)** — only set up once you trust your strategy. Uses `api.binance.com` / `fapi.binance.com`. Same account, different key with real-money permissions.

> NOT to be confused with **Binance Testnet** (`testnet.binance.vision` / `testnet.binancefuture.com`). Testnet is a separate sandbox with fake instruments and is NOT the same thing as Demo Trading. NT-V3 ships configured for **Demo**.

---

## Choose your signature scheme

Binance accepts three types of API key signatures:

| Type | Pros | Cons | Recommendation |
|---|---|---|---|
| **HMAC-SHA256** | Simplest. One 64-char secret string. | No advantage besides simplicity. | Acceptable; pick if you don't want to manage a keypair. |
| **Ed25519** | Faster signature; the private key never leaves your server; lower latency on hot-paths. | You generate the keypair locally; one-time setup hassle. | **Recommended for production.** |
| **RSA** | Supported by NT-V3 but rarely used in practice. | Slowest. | Skip unless you have an existing RSA infra. |

NT-V3's `signing.py` (and NT-core's adapter) auto-detect the type from the secret file content — you don't pre-declare which scheme you're using.

---

## Path A — HMAC-SHA256 (simpler, one-step)

1. Log in to Binance.com → activate **Demo Trading** if you haven't (`https://www.binance.com/en/demo-trading`).
2. Open API Management for the demo account: profile menu → API Management → toggle to "Demo Trading" if your UI segregates them.
3. Click **Create API** → choose **HMAC**.
4. Set permissions:
   - ✅ Enable Spot & Margin Trading
   - ✅ Enable Futures Trading (only if any strategy you'll run trades futures — at-v11-ho does)
   - ❌ Do NOT enable Withdrawals (NT-V3 never withdraws)
5. **IP restriction**: enter your deployment server's egress IP if you have a static one. If your IP rotates (residential ISP, mobile hotspot), choose "Unrestricted (Less Secure)" and rely on the keys being filesystem-locked.
6. Save. Binance shows you the **API Key** and **Secret Key** ONCE — copy both right now (you can't retrieve the Secret again).
7. On the deployment server:

   ```bash
   umask 077
   printf '%s' 'YOUR_API_KEY_64_CHARS' \
     > /path/to/NT-V3/secrets/binance_demo_api_key.secret
   printf '%s' 'YOUR_SECRET_64_CHARS' \
     > /path/to/NT-V3/secrets/binance_demo_api_secret.secret
   chmod 600 /path/to/NT-V3/secrets/binance_demo_api_key.secret \
             /path/to/NT-V3/secrets/binance_demo_api_secret.secret
   ```

8. Verify (see "[Verify your setup](#verify-your-setup)" below).

---

## Path B — Ed25519 (recommended for production)

Ed25519 is asymmetric: you generate a keypair locally; you upload the **public** half to Binance; the **private** half stays on your server and is used to sign requests. **The single most common mistake is uploading the wrong half** — there's a checklist below to prevent it.

### B.1 Generate the keypair

Run on the machine where the **private** key will live (your deployment server, or anywhere if you'll `scp` it later):

```bash
# On a clean working dir of your choice, NOT the NT-V3 repo:
mkdir -p ~/binance-keys && cd ~/binance-keys

openssl genpkey -algorithm ed25519 -out demo_private.pem
openssl pkey -in demo_private.pem -pubout -out demo_public.pem

# Sanity-check both files
openssl pkey -in demo_private.pem -noout -text 2>&1 | head -1
# Expected: "ED25519 Private-Key:"

openssl pkey -pubin -in demo_public.pem -noout -text 2>&1 | head -1
# Expected: "ED25519 Public-Key:"
```

If either header line says something different (`Public-Key` for the private file, or vice versa), regenerate.

### B.2 Upload the PUBLIC key to Binance

1. Binance.com → Demo Trading → API Management → Create API.
2. Choose **Ed25519** (label may say "Self-Generated Ed25519 Keys").
3. Open `demo_public.pem` in a text editor and paste the entire contents into Binance's textbox — including the `-----BEGIN PUBLIC KEY-----` and `-----END PUBLIC KEY-----` lines.
4. Set permissions same as Path A step 4 (Spot ✅, Futures if needed ✅, Withdrawals ❌).
5. Set IP restriction (Path A step 5).
6. Save. Binance shows you the **API Key** string (~64 chars). Copy it; this is the public identifier (different from the public key you just pasted), and it's used in the `X-MBX-APIKEY` HTTP header.

### B.3 Install the keys on the deployment server

```bash
# 1. API key string (the 64-char identifier Binance gave you)
umask 077
printf '%s' 'YOUR_API_KEY_64_CHARS' \
  > /path/to/NT-V3/secrets/binance_demo_api_key.secret
chmod 600 /path/to/NT-V3/secrets/binance_demo_api_key.secret

# 2. Ed25519 PRIVATE key PEM — copy the file you generated
cp ~/binance-keys/demo_private.pem \
   /path/to/NT-V3/secrets/binance_demo_api_secret.secret
chmod 600 /path/to/NT-V3/secrets/binance_demo_api_secret.secret

# 3. Sanity-check the secret file holds the PRIVATE key, not the PUBLIC key
head -1 /path/to/NT-V3/secrets/binance_demo_api_secret.secret
# Expected (REQUIRED): -----BEGIN PRIVATE KEY-----
# WRONG (do not proceed):  -----BEGIN PUBLIC KEY-----

openssl pkey -in /path/to/NT-V3/secrets/binance_demo_api_secret.secret -noout -text 2>&1 | head -1
# Expected: "ED25519 Private-Key:"
```

### B.4 Lock down the source keys

Once the deployment server has the private key, **delete the source `demo_private.pem`** from any machine that doesn't strictly need it (laptop, dev box). The fewer copies, the smaller the blast radius if any one machine is compromised:

```bash
shred -u ~/binance-keys/demo_private.pem
# (or simply rm if shred is unavailable)
```

Keep `demo_public.pem` if you want to be able to re-add the public key on Binance after a revoke; or just regenerate the keypair next time.

### Common Path B pitfalls (today's operator incident, fresh evidence)

| Symptom | Likely cause | Fix |
|---|---|---|
| `cryptography ValueError "no BEGIN/END delimiters for a private key found"` | Public key in the secret file slot | Replace with the private key (`-----BEGIN PRIVATE KEY-----`) |
| `-2015 Invalid API-key, IP, or permissions` (signature looks valid) | IP whitelist doesn't include this server's egress IP | Switch to "Unrestricted" or update the whitelist |
| `-2015 Invalid API-key, IP, or permissions` (signing path silent) | Public key was used to sign instead of private (NT-core extracts the wrong 32 bytes; signature is garbage) | Replace with the actual private key — see "Common pitfalls" first row |
| `-1022 Signature for this request is not valid` | Mismatch between the keypair on Binance and what the server is signing with | Regenerate the keypair, re-upload the public, re-install the private |
| Secret file is 0 bytes | Empty `printf ''` or shell redirect ate the content | Re-write with `printf '%s' '...'` (no extra args) and verify `wc -c` reports >0 |

---

## Verify your setup

Whichever path you took, run the verification BEFORE starting the platform. This catches all of "wrong key", "wrong IP", "wrong demo/live account", and "wrong key type" up front.

### Quick smoke-test — direct API call

If the strategy containers are not yet running, run this from the host:

```bash
# Inputs come from the secret files; nothing is echoed except the response.
KEY=$(cat secrets/binance_demo_api_key.secret)
TS=$(($(date +%s%3N)))
QS="timestamp=${TS}&recvWindow=10000"

# Path A (HMAC):
SECRET=$(cat secrets/binance_demo_api_secret.secret)
SIG=$(printf '%s' "$QS" | openssl dgst -sha256 -hmac "$SECRET" -hex | awk '{print $2}')
curl -s -m 10 -H "X-MBX-APIKEY: $KEY" \
  "https://demo-api.binance.com/api/v3/account?${QS}&signature=${SIG}" \
  | head -c 400; echo

# Path B (Ed25519): see scripts/verify-binance-key.sh helper
```

### Expected response

```json
{"makerCommission":...,"canTrade":true,"accountType":"SPOT","balances":[...]}
```

`canTrade=true` and a non-empty `balances` array means the credentials are working.

### Common error responses

| Code | Meaning | Action |
|---|---|---|
| `-2015` | Invalid API-key, IP, or permissions | Check key format, IP whitelist, demo-vs-live mismatch |
| `-1022` | Signature mismatch | Path A: HMAC secret incorrect. Path B: PEM doesn't match the public key uploaded to Binance |
| `-2014` | Bad API-key format | Whitespace/newline in the key file. Re-write with `printf` |
| `-1021` | Timestamp drift | Server clock skew or recvWindow too tight. NT-V3 defaults to 10000ms — should be fine. Check `timedatectl status` |
| Connection timeout | Network blocked or wrong host | Verify egress to `demo-api.binance.com` from the host (`curl -m 10 https://demo-api.binance.com/api/v3/ping` should return `{}`) |

---

## After credentials are installed

1. Re-run preflight to confirm: `./scripts/preflight.sh`
2. Bring up (or restart) the platform: `./scripts/start.sh`
3. The dashboard will show strategies online with `canTrade=true`. Watch the first 5 minutes of logs:

   ```bash
   docker logs -f nt-v3-ns4dca-ctl 2>&1 | grep -E '\-2015|\-1022|\-1021|connected|RUNNING'
   ```

   You want zero `-2015 / -1022 / -1021` and at least one `RUNNING` per strategy.

If something fails despite this guide, see [TROUBLESHOOTING.md](TROUBLESHOOTING.md) and the `## After incident: rotate the keys` section below.

---

## Rotating keys

Reasons to rotate: scheduled hygiene, suspected exposure (logs, screenshots, accidentally pushed to git), suspected venue-side compromise, or moving to a new server.

```bash
# 1. On Binance: revoke the old API key (immediate)
# 2. Create a new key (Path A or B depending on previous setup)
# 3. Update the secret files (printf '%s' '...')
# 4. Restart the affected strategy containers — Docker secrets do NOT
#    hot-reload; the container picks up the new secret only at start time:
docker restart nt-v3-ns4dca-ctl nt-v3-s1-vd nt-v3-s1-vd-v12-bidir nt-v3-at-v11-ho
```

A full rolling restart with zero downtime requires running each strategy on N≥2 nodes; for the default single-node deploy, one restart cycle ≈30s of order-routing pause per strategy (open positions stay safe; new orders queue at the SDK layer).

---

## Going to live trading

Only do this once you've watched a strategy run on demo for at least one full session of your strategy's typical horizon (a day for intraday, a week for swing). Then:

1. Generate a NEW keypair for live (Path B) or HMAC pair (Path A) — DO NOT reuse demo keys.
2. Apply the same permission policy (Spot/Futures only, no Withdrawals).
3. **Set the IP whitelist** — for live trading, "Unrestricted" is much higher risk; use a static IP and the firewall.
4. Install into `binance_live_api_key.secret` and `binance_live_api_secret.secret` (note the `_live_` infix).
5. Set `BINANCE_MODE=live` in `.env`.
6. Restart the strategies.

The compose layer routes `${BINANCE_MODE}` into the correct secret name at container-start, so the live keys are only loaded when `BINANCE_MODE=live`. Switching modes is a `.env` edit + restart, not a redeployment.
