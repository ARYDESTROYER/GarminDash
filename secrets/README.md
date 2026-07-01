# GarminDash Secrets (SOPS + age)

All application secrets are stored **encrypted** in git as `secrets/app.env.enc`
using [SOPS](https://github.com/getsops/sops) v3.13.x with an
[age](https://github.com/FiloSottile/age) key. The plaintext `app.env` and your
age private key are **never** committed (`.gitignore` denies everything except
`*.env.enc`, `.sops.yaml`, `README.md`, `.gitignore`).

> This directory intentionally contains **no real secrets**. Follow the steps
> below on first setup to generate your own key and encrypt a real `app.env`.

## 1. Install tooling

```sh
# macOS
brew install sops age
# Linux
#   see https://github.com/getsops/sops/releases (sops v3.13.x)
#   see https://github.com/FiloSottile/age/releases
```

## 2. Generate an age key (once)

The private key lives **outside the repo** at the SOPS default path, mode 0600,
and must be backed up offline (age has no recovery — a lost key is total loss).

```sh
mkdir -p ~/.config/sops/age
age-keygen -o ~/.config/sops/age/keys.txt
chmod 600 ~/.config/sops/age/keys.txt
# Print the PUBLIC key (starts with age1...):
grep -o 'age1[0-9a-z]*' ~/.config/sops/age/keys.txt
```

Copy that public key into `secrets/.sops.yaml` under `age:` (replace the
placeholder). Commit `.sops.yaml`.

## 3. Author and encrypt `app.env`

Create a plaintext `secrets/app.env` (it is git-ignored) with the required keys.
Secret values are encrypted; the keys whitelisted by `unencrypted_regex` in
`.sops.yaml` (TZ, ports, hosts, DB name/user, log level, flags) stay readable.

Required keys (values are placeholders — set your own):

```dotenv
# --- Postgres / TimescaleDB ---
POSTGRES_DB=garmindash
POSTGRES_USER=garmindash
POSTGRES_PASSWORD=change-me

# --- Grafana read-only datasource (grafana/provisioning/datasources/garmin.yaml) ---
GRAFANA_DB_HOST=timescaledb
GRAFANA_DB_NAME=garmindash
GRAFANA_DB_USER=grafana_ro
GRAFANA_DB_PASSWORD=change-me
GF_SECURITY_ADMIN_PASSWORD=change-me

# --- App auth (§11.4) — SESSION_SECRET MUST be >= 32 bytes ---
SESSION_SECRET=change-me-to-at-least-32-random-bytes

# --- LLM (cloud opt-in only; local Ollama needs no key) ---
ANTHROPIC_API_KEY=
OPENAI_API_KEY=

# --- Backups (§11.3) ---
RESTIC_PASSWORD=change-me
RESTIC_REPOSITORY=/data/backups/restic

# --- Non-secrets (left cleartext by unencrypted_regex) ---
TZ=UTC
NODE_ENV=production
NEXT_TELEMETRY_DISABLED=1
LOG_LEVEL=info
```

Encrypt it (SOPS reads `.sops.yaml` for the recipient + rules):

```sh
sops --encrypt --input-type dotenv --output-type dotenv \
  secrets/app.env > secrets/app.env.enc
git add secrets/app.env.enc secrets/.sops.yaml
# NEVER: git add secrets/app.env
```

## 4. Edit later

```sh
sops secrets/app.env.enc      # decrypts in-place in your $EDITOR, re-encrypts on save
```

## 5. Inject into the stack at runtime

Decrypt to an ephemeral fifo/file and hand it to Compose as `--env-file` — the
plaintext never touches disk in the repo:

```sh
sops exec-file --no-fifo --input-type dotenv --output-type dotenv \
  secrets/app.env.enc 'docker compose --env-file {} up -d'
```

## 6. Rotation & multi-recipient

```sh
sops rotate -i secrets/app.env.enc          # rotate the data key on compromise
sops updatekeys secrets/app.env.enc         # apply recipient changes from .sops.yaml
```

## Guardrails

- A **gitleaks** pre-commit hook should be enabled repo-wide to catch any
  accidental plaintext secret.
- Do **not** use Docker Compose `secrets:` for at-rest storage (writes plaintext
  0444 files under `/run/secrets`).
- Back up `~/.config/sops/age/keys.txt` offline. Without it, `*.env.enc` is
  unrecoverable.
