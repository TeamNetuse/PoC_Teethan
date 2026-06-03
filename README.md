# Teethan

FastAPI backend that turns Teethan bite-exam indexes into pattern-based,
non-diagnostic clinical text, guarded by an MDR-safe guardrails layer. A small
static web page (served by the same server) is the demo frontend.

## Use cases

| UC  | Name                     | Endpoint           | What it does |
|-----|--------------------------|--------------------|--------------|
| **UC1** | Clinical Reasoning       | `POST /interpret`        | LLM reads the exam indexes and writes a 2 to 4 sentence **clinical** interpretation for the clinician (pattern-based, non-diagnostic), plus suggested follow-up checks and data-quality feedback. |
| **UC2** | Pattern Intelligence     | `POST /detect_patterns`  | A **deterministic Python detector** flags Annex A patterns (lateral and antero-posterior asymmetry, overload, inhibition, torsional behavior) against confirmed normal ranges; the LLM only phrases a non-prescriptive note plus attention points per detected pattern. Returns empty if signal quality is poor. |
| **UC3** | Patient-Friendly Summary | `POST /interpret`        | Plain-language, reassuring summary **for the patient**, same `/interpret` call as UC1, returned in the `patient_explanation` field. |

All LLM output passes a guardrails pipeline (regex rules, optional LLM judge,
regenerate-then-fallback) so it stays non-diagnostic and MDR-aligned.

## Requirements

- Python 3.11 or newer
- An OpenAI API key (default provider) or an Anthropic API key

## Setup

```bash
# from the repo root
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e ".[dev]"            # installs runtime + test deps

cp .env.example .env               # then fill in your API key
```

Edit `.env`:

```env
LLM_PROVIDER=openai                # or "anthropic"
OPENAI_API_KEY=sk-...              # required when provider=openai
LLM_MODEL_OPENAI=gpt-5-mini
# ANTHROPIC_API_KEY=sk-ant-...     # required when provider=anthropic
```

## Run (backend + frontend)

The frontend is static and served by the backend, so one process runs both.

```bash
source .venv/bin/activate
uvicorn src.api:app --reload --port 8000
```

Then open:

- **Frontend / demo UI**: http://localhost:8000/
- **API docs (Swagger)**: http://localhost:8000/docs
- **OpenAPI schema**: http://localhost:8000/openapi.json

There is no separate frontend server: `web/index.html` is mounted at `/` and the
page calls `/interpret` and `/detect_patterns` on the same origin.

## Quick API check

```bash
curl -s http://localhost:8000/interpret \
  -H 'content-type: application/json' \
  -d '{
    "patient_id": "p1",
    "exam_id": "e1",
    "indexes": {
      "masseter_activity": 85, "temporal_activity": 80, "muscle_ratio": 1.1,
      "torsion_index": 5, "symmetry_index": 92, "barycenter_shift": 3
    },
    "quality": { "noise_level": "low", "signal_drop": false },
    "metadata": { "exam_date": "2026-01-01T10:00:00", "device": "TEETHAN_XT" }
  }' | python -m json.tool
```

## Tests

```bash
pytest
```

## Deployment (EC2 + GitHub Actions)

### Architecture

| Component | Details |
|-----------|---------|
| **EC2 Instance** | Ubuntu, accessed via AWS Session Manager (`ssm-user`) |
| **App user** | `teethan` (system user, runs uvicorn) |
| **App directory** | `/opt/teethan-poc/app` |
| **Env file** | `/etc/teethan-poc.env` (root:root, `chmod 600`) |
| **Service** | `teethan-poc` (systemd, auto-restart on failure) |
| **Reverse proxy** | Caddy — `https://teethan-poc.teethan.com` → `127.0.0.1:8000` |
| **CI** | GitHub Actions on `ubuntu-latest` (lint + test) |
| **CD** | Self-hosted runner on the EC2 (deploy after CI passes) |

### CI/CD flow

```
Push to dev → CI (GitHub-hosted: lint + test)
                   ↓ on success
              Deploy (self-hosted runner on EC2: git pull → pip install → restart → health check)
```

### First-time setup

#### 1. Add GitHub Secrets

Go to **Settings → Secrets and variables → Actions** and create **one secret**:

| Secret name | Value |
|---|---|
| `DEPLOY_ENV` | The **entire content** of your `.env` file (see `.env.example` for the template) |

Example value for the secret:

```
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-proj-...
LLM_MODEL_OPENAI=gpt-5
OPENAI_REASONING_EFFORT=medium
REGENERATE_REASONING_EFFORT=medium
GUARDRAIL_LLM_JUDGE=on
LOG_LEVEL=INFO
```

On every deploy, the workflow writes this secret to `/etc/teethan-poc.env` on the EC2.
You never need to SSH into the server to update env vars — just update the `DEPLOY_ENV` secret.

#### 2. Bootstrap the EC2 (via Session Manager)

```bash
# Connect to the instance via AWS Console:
# EC2 → Instances → teethan-poc-dev → Connect → Session Manager → Connect

# Switch to root
sudo su

# Clone the repo to a temp location and run setup
git clone https://github.com/teethan-org/teethan-backend.git /tmp/teethan-setup
bash /tmp/teethan-setup/scripts/setup-ec2.sh

# Start the service (the .env will be written on first deploy via CI/CD)
# For initial testing before CI/CD is set up, create a minimal env file:
cat > /etc/teethan-poc.env << 'EOF'
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-your-key-here
EOF

systemctl start teethan-poc
systemctl status teethan-poc

# Verify
curl -sf http://127.0.0.1:8000/docs -o /dev/null && echo "OK"
```

#### 3. Install the GitHub Actions runner

```bash
# Get a runner token from:
# https://github.com/teethan-org/teethan-backend/settings/actions/runners/new
# (Click "New self-hosted runner", copy the token)

RUNNER_TOKEN=Axxx... bash /opt/teethan-poc/app/scripts/setup-runner.sh

# Verify the runner shows as "online" at:
# https://github.com/teethan-org/teethan-backend/settings/actions/runners
```

#### 4. Verify the pipeline

Push a small change to `dev` and watch the CI → Deploy flow in the Actions tab.
The first deploy will write `/etc/teethan-poc.env` from the GitHub Secrets you configured.

### Find the Caddy config

```bash
# Option 1: Search for Caddyfile
find / -name Caddyfile 2>/dev/null

# Option 2: Check Caddy's environment
caddy environ

# Option 3: Common locations
cat /etc/caddy/Caddyfile
```

The Caddy config should contain `reverse_proxy localhost:8000` or similar. No changes needed for this deployment.

### Manual deploy (without CI/CD)

```bash
sudo su
cd /opt/teethan-poc/app
sudo -u github-runner bash scripts/deploy.sh
```

### Useful commands

```bash
systemctl status teethan-poc           # service status
journalctl -u teethan-poc -f           # live logs (Ctrl+C to stop)
systemctl restart teethan-poc          # restart the app
curl -sf http://127.0.0.1:8000/docs    # local health check
```
