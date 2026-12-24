# SENTINEL Intel Network: public-read pilot backend

This is a low-volume pilot service with public aggregate lookup and individually keyed contributions, not a production-hardened backend. It uses Node.js 24 and its built-in HTTP and SQLite modules (no npm install, no external database needed). The operator has confirmed the initial key administration portal works on the VPS; subsequent backend updates still need deployment and acceptance. The initial SQLite choice keeps this pilot isolated; MariaDB migration can be planned once traffic and retention needs are known.

## Local trial

From the repository's `intel-server` directory, using Node.js 24:

```sh
node --test test.mjs admin.test.mjs
python3 check-client.py
node server.mjs issue-key
node server.mjs
```

The first two commands test it (including the Python client), the third prints a randomly generated 43-character access key once, the fourth listens on **127.0.0.1:8787** only. Store the key privately. The running service does not log or persist the key in plaintext. Repeat issuance for each trusted pilot; do not share one token among clients. The default database is `./state/intel.sqlite`; use the same working directory or absolute `SENTINEL_DB` for issuing keys and running the process. Keys are issued only for contribution; reading aggregate risk does not require a key. The client contribution toggle is a consent control.

Health: `curl http://127.0.0.1:8787/v1/health`. HTTP is permitted by the client only for loopback development. In SENTINEL 0.1.13-alpha, apply the matching API origin under Intel > Intel Network. Automatic risk retrieval is on by default and needs no key. Enter an issued reporting key and explicitly enable incident reporting only if you intend to contribute. Existing deployments must replace server.mjs with this updated version and restart the service; the existing database schema is unchanged.

## VPS setup

Use a dedicated non-root service account and a private persistent directory. Install Node 24. Copy `intel-server/server.mjs` to `/opt/sentinel-intel/server.mjs`, owned by root and read-only to the service user. Example commands on Ubuntu, assuming a fresh dedicated account (adapt existing account/path):

```sh
sudo useradd --system --home /var/lib/sentinel-intel --shell /usr/sbin/nologin sentinel-intel
sudo install -d -m 0700 -o sentinel-intel -g sentinel-intel /var/lib/sentinel-intel
sudo install -d -m 0755 /opt/sentinel-intel
sudo install -m 0644 server.mjs /opt/sentinel-intel/server.mjs
command -v node
sudo -u sentinel-intel env SENTINEL_DB=/var/lib/sentinel-intel/intel.sqlite node /opt/sentinel-intel/server.mjs issue-key
```

Example `/etc/systemd/system/sentinel-intel.service` (adjust `ExecStart` to the actual system-wide Node 24 binary):

```ini
[Unit]
Description=REDLINE SENTINEL private Intel API
After=network.target

[Service]
User=sentinel-intel
Group=sentinel-intel
Environment=PORT=8787
Environment=INTEL_READS_PER_MINUTE=600
Environment=SENTINEL_DB=/var/lib/sentinel-intel/intel.sqlite
ExecStart=/usr/bin/node /opt/sentinel-intel/server.mjs
Restart=on-failure
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/var/lib/sentinel-intel

[Install]
WantedBy=multi-user.target
```

```sh
sudo systemctl daemon-reload
sudo systemctl enable --now sentinel-intel
curl http://127.0.0.1:8787/v1/health
```

Expose only the intended HTTPS hostname through your existing Cloudflare Tunnel or HTTPS reverse proxy, routing to `http://127.0.0.1:8787`. Do not expose port 8787 directly. Do not cache POSTs, log Authorization headers or bodies, or collect lookup routes. Configure edge per-client rate limiting for public reads and unauthenticated traffic, and size limits. Keep reporting keys restricted to trusted testers, monitor connection/load and review CIG terms and your privacy notice before expanding. These instructions are a suggested deployment, not a deployed or penetration-tested service.

If a key is leaked, revoke it using stdin (avoid shell history/argument exposure):

```sh
read -rs -p "Key to revoke: " SENTINEL_KEY; echo
printf '%s' "$SENTINEL_KEY" | sudo -u sentinel-intel env SENTINEL_DB=/var/lib/sentinel-intel/intel.sqlite node /opt/sentinel-intel/server.mjs revoke-key
unset SENTINEL_KEY
```

Revocation removes that key and its current incident rows.

## Administrator key portal (optional, recommended for the operator)

The portal uses a **separate loopback listener** on port 8788, not the public
API port 8787. It is disabled unless an HTTPS origin and administrator password
digest are configured. It can issue individual reporting keys with optional
operator labels, list credential fingerprints/issue dates and revoke keys
(including legacy keys). Only the issue response shows a new key. The existing
SQLite database is reused and its additional metadata table is created
automatically. No desktop update or public registration is required.
Use neutral pilot labels, not personal information.

On the VPS, first install the current **both** `server.mjs` and `admin.mjs`
from this directory into `/opt/sentinel-intel`, with root ownership and mode
0644. Back up the DB using a SQLite-consistent backup when required; do not
copy only the live main file while WAL is active. The original CLI still works.
The following assumes the dedicated runtime from the VPS walkthrough at
`/opt/sentinel-node24/bin/node`; adjust if using another system-wide Node 24.

Generate a random administrator password once:

```sh
/opt/sentinel-node24/bin/node /opt/sentinel-intel/admin.mjs generate-password
```

Save the displayed administrator password in your password manager. The second
line is the SHA-256 digest setting, not the password. Set the configuration
in a root-only environment file:

```sh
sudo install -m 0600 /dev/null /etc/sentinel-intel-admin.env
sudo nano /etc/sentinel-intel-admin.env
```

Only run the install command for a new file, not when updating an existing
configuration. Add these three lines, replacing the placeholder with the
generated digest (no plaintext password in the environment file):

```ini
SENTINEL_ADMIN_ORIGIN=https://sentinel-admin.redline-arsenal.net
SENTINEL_ADMIN_PORT=8788
SENTINEL_ADMIN_PASSWORD_SHA256=PASTE_GENERATED_DIGEST_HERE
```

Add the environment file to the existing service with a systemd drop-in:

```sh
sudo systemctl edit sentinel-intel
```

```ini
[Service]
EnvironmentFile=/etc/sentinel-intel-admin.env
```

```sh
sudo systemctl daemon-reload
sudo systemctl restart sentinel-intel
sudo systemctl status sentinel-intel --no-pager
curl -fsS http://127.0.0.1:8787/v1/health
curl -fsS -H 'Host: sentinel-admin.redline-arsenal.net' http://127.0.0.1:8788/ -o /dev/null
```

Before exposing the portal, create a Cloudflare Zero Trust **self-hosted
Access application** for the exact hostname
`sentinel-admin.redline-arsenal.net`, allowing only your administrator email
or identity group. Do not apply a login requirement to the public
`sentinel-api.redline-arsenal.net` hostname. Add the separate published
application route to the existing Tunnel, pointing the admin hostname to
`http://127.0.0.1:8788`, preserving the original Host. Do not open either
listener port to the Internet. Enforce HTTPS, bypass cache for the entire
admin hostname, avoid proxy/body/cookie logging, and rate-limit unauthenticated
requests at the edge. For Cloudflare setup refer to
[Access self-hosted applications](https://developers.cloudflare.com/cloudflare-one/access-controls/applications/http-apps/self-hosted-public-app/).
Access is an additional perimeter control; the portal enforces its own password
and does not trust identity headers as authentication.

Browse to **https://sentinel-admin.redline-arsenal.net/**, authenticate through
Access and sign in using the generated administrator password. Generate and
copy a reporting key, give it privately to a tester, and revoke it from the
portal when no longer needed. Check that the normal API remains keyless on
the public hostname and the portal is blocked by Access for a non-admin.
The portal does not store plaintext reporting keys, passwords or session cookies.
It uses bounded two-hour in-memory sessions, Secure/HttpOnly/SameSite=Strict
cookies, exact Host/Origin checks, a CSRF request header, login throttling
and no-store responses. Admin labels and timestamps are retained until
revocation; old keys display as unlabelled with unknown issue dates.

To rotate the administrator password, invoke generate-password again, replace
only the digest line in the root-owned environment file and restart the
service. Restart invalidates active portal sessions; existing player keys
remain valid. To disable the portal, remove the admin environment file
directive, reload/restart and remove the admin Tunnel route and Access
application. Do not expose the portal before verifying Access restrictions.
This is a pilot and has not undergone independent penetration testing.

## 0.1.14-alpha upgrade: fixed minima and coverage

Replace **both** /opt/sentinel-intel/server.mjs and /opt/sentinel-intel/admin.mjs
with the matching updated files and restart sentinel-intel. Keep the existing
database, environment file, ports and Cloudflare Access configuration.
The database automatically adds the risk_minima table; existing credentials
and incidents are preserved. No new service or DNS route is required.

The admin portal has a **Fixed risk minima** section. Enter an exact CIG
system record ID and optionally an exact location record ID, a neutral label,
and LOW, ELEVATED, HIGH or CRITICAL. A blank location sets a system-wide minimum
inherited by every exact destination in the system. A location rule may raise
that minimum but cannot reduce it. Rules apply on all shards; they are not
incident reports and do not expire. Edit a minimum to update its exact scope,
or remove it. Only put verified IDs in the portal; display names and UEX
IDs are not interchangeable with CIG record IDs. In SENTINEL 0.1.14-alpha, use the Intel page’s Copy risk rule record IDs button to copy the currently reported system/location and destination IDs (no shard ID). No fixed areas are seeded.
LOW can only be an explicit operator baseline, never a conclusion from a
lack of reports. Fixed ratings require a successful API lookup.

Optional system coverage is a separate explicit opt-in in the desktop app.
Authenticated POST /v1/heartbeat accepts exactly shard (digest) and system
(record ID), no location, coordinates or name. One heartbeat per minute per
client; server limits updates to 30-second intervals and stores one current
system/shard association per key, in RAM only, max 1000, expiring after 150
seconds. Revocation removes coverage. A server restart resets coverage.
Counts are active credentials, not proven independent players or safety.
Desktop labels 1-2 Limited, 3-5 Moderate, 6+ Strong, zero None. No confidence
claim is made about an individual location.

The public v1 response preserves level (live-only) and original report
counts/age, and adds minimum_level (UNKNOWN if no operator baseline) to
system and location and contributors (system only). Desktop 0.1.14-alpha
shows the higher of the live level and minimum. Older clients still parse
the original fields without displaying the minima/coverage. New clients
can read older backend replies but do not display minima or coverage and
cannot send heartbeats until the backend is updated.

## API v1

All POST endpoints accept application/json. `/v1/incidents`, `/v1/manual-incidents` and `/v1/heartbeat` require `Authorization: Bearer <issued-key>`. Public lookup ignores Authorization; even reporting clients omit this header on reads. Requests are capped at 2 KiB. IDs use a conservative ASCII record-ID format (max 160 chars); unknown/invalid identifiers are not guessed. The shard field is the shared SHA-256 digest of UTF-8 `sentinel-shard-v1:<official shard_id>`, not raw shard ID. The server never accepts player names, position, timestamps, arbitrary event descriptions, or raw data.

- `GET /v1/health`: readiness, no game data.
- `POST /v1/intel`: exact keys `shard, system, location`. Public aggregate counts for that system and (if provided) exact location ID in that shard; no reporter identities, individual incidents or credentials returned. Independent global budget of 600 public lookups/minute by default (`INTEL_READS_PER_MINUTE`), configurable for deployment; 429 when exceeded. Configure edge per-client throttling; the service does not trust forwarded IP headers.
- `POST /v1/incidents`: same keys plus `kind` = `radar_lock` or `missile`. Location may be empty when only the system is known. Timestamp is server receipt.
- Counts reflect reports and separately issued keys, **not confirmed enemy players or actual missiles**. 90-second duplicate suppression per reporter/scope/type; max 6 reports/minute, 40/15 minutes per key, plus 45 total authenticated calls/minute. Expire reports after 15 minutes. A periodic purge and query/insert pruning remove expired rows; the DB caps queried recent rows at 10,000 per system/shard. Host logs/backups are the operator's responsibility.
- UNKNOWN = no evidence, ELEVATED = one or more reports, HIGH = at least two sources with missile reports or at least three reports, CRITICAL = missile reports from at least three sources. There is no inferred LOW/safe rating because active credentials do not prove safety; LOW is permitted only as an operator minimum. A credential is not proof of an independent or honest pilot. No public registration, identity proof, per-location coverage or public dashboard yet.

Use the supplied tests, then test with two distinct pilot keys on the same live shard. Risk must be UNKNOWN before any reports, remain isolated by shard and system, and expire. Keep this private until rollout/abuse and compliance checks are complete.


## 0.1.17-alpha: manual dashboard reports

Replace the existing `/opt/sentinel-intel/server.mjs` with the matching repository file and restart `sentinel-intel`. Keep your existing SQLite database, keys, environment and Cloudflare routes. If the 0.1.14 update was not yet deployed, also replace `admin.mjs` from the same commit.

- `POST /v1/manual-incidents`: requires existing issued bearer key, exact keys `shard, system, location, kind`; kind is `radar_lock`, `missile`, `hostile_activity`, `gate_camping` or `piracy`. Same quota, deduplication and 15-minute expiry as inferred incidents.
- Manual observations are stored as distinct manual-prefixed kinds in the existing incidents table. The original v1 inferred counts/level/age remain unchanged for older clients. Additional `manual_total`, `manual_reporters`, `manual_level` and `manual_last_age_seconds` fields are optional for older clients. One credential = ELEVATED, two or more = HIGH; manual-only evidence never yields CRITICAL. The updated desktop shows the higher of inferred risk, manual risk and operator minimum.
- A manual submission is a claim by a key holder, not telemetry verification. A location can be omitted (system-only). No names, coordinates, free text or arbitrary event types. Old backend versions reject the manual route; automatic lookups and inferred submissions still work.
