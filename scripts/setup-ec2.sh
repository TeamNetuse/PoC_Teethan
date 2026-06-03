#!/usr/bin/env bash
set -euo pipefail

# ═══════════════════════════════════════════════════════════════
# Teethan PoC — One-time EC2 bootstrap
#
# Run as root via AWS Session Manager:
#   sudo su
#   bash scripts/setup-ec2.sh
# ═══════════════════════════════════════════════════════════════

# ── Configuration ──────────────────────────────────────────────
APP_USER="teethan"
APP_GROUP="teethan"
APP_DIR="/opt/teethan-poc/app"
VENV_DIR="${APP_DIR}/.venv"
REPO_URL="https://github.com/teethan-org/teethan-backend.git"
BRANCH="dev"
PYTHON_VERSION="3.11"
ENV_FILE="/etc/teethan-poc.env"
# ───────────────────────────────────────────────────────────────

echo "═══════════════════════════════════════════════════════════"
echo "  Teethan PoC — EC2 Bootstrap"
echo "═══════════════════════════════════════════════════════════"
echo ""

# ── Pre-flight checks ─────────────────────────────────────────
if [ "$(id -u)" -ne 0 ]; then
    echo "ERROR: Run this script as root (sudo su first)."
    exit 1
fi

# ── 1. Install Python + system deps ───────────────────────────
echo "[1/8] Installing Python ${PYTHON_VERSION} and system dependencies..."
apt-get update -qq
apt-get install -y -qq software-properties-common curl git jq
add-apt-repository -y ppa:deadsnakes/ppa
apt-get update -qq
apt-get install -y -qq \
    python${PYTHON_VERSION} \
    python${PYTHON_VERSION}-venv \
    python${PYTHON_VERSION}-dev \
    python3-pip
echo "   Python $(python${PYTHON_VERSION} --version) installed."

# ── 2. Create app user (if not exists) ────────────────────────
echo "[2/8] Ensuring system user '${APP_USER}' exists..."
if ! id "${APP_USER}" &>/dev/null; then
    useradd --system --no-create-home --shell /usr/sbin/nologin "${APP_USER}"
    echo "   Created system user '${APP_USER}'."
else
    echo "   User '${APP_USER}' already exists."
fi

# ── 3. Back up existing app directory and clone ───────────────
echo "[3/8] Preparing app directory..."
if [ -d "${APP_DIR}" ] && [ "$(ls -A "${APP_DIR}" 2>/dev/null)" ]; then
    BACKUP="${APP_DIR}.bak.$(date +%Y%m%d%H%M%S)"
    echo "   Existing app directory found. Backing up to ${BACKUP}..."
    mv "${APP_DIR}" "${BACKUP}"
fi
mkdir -p "$(dirname "${APP_DIR}")"
echo "   Cloning ${REPO_URL} (branch: ${BRANCH})..."
git clone --branch "${BRANCH}" "${REPO_URL}" "${APP_DIR}"

# ── 4. Create virtualenv and install dependencies ─────────────
echo "[4/8] Creating virtualenv and installing dependencies..."
python${PYTHON_VERSION} -m venv "${VENV_DIR}"
"${VENV_DIR}/bin/pip" install --upgrade pip --quiet
"${VENV_DIR}/bin/pip" install -e "${APP_DIR}[dev]" --quiet
echo "   Installed $(("${VENV_DIR}"/bin/pip list --format=json 2>/dev/null | jq 'length') 2>/dev/null || echo '?') packages."

# ── 5. Set up environment file ────────────────────────────────
echo "[5/8] Setting up environment file at ${ENV_FILE}..."
if [ -f "${ENV_FILE}" ]; then
    echo "   ${ENV_FILE} already exists — keeping it."
else
    # Create a minimal env file for initial startup.
    # The full env file will be written by GitHub Actions on first deploy
    # from GitHub Secrets. For now, just create a placeholder.
    cat > "${ENV_FILE}" << EOF
# Placeholder — will be overwritten by GitHub Actions on first deploy.
# For initial testing, add your API key below and start the service.
LLM_PROVIDER=openai
OPENAI_API_KEY=sk-placeholder-replace-me
EOF
    chmod 600 "${ENV_FILE}"
    chown root:root "${ENV_FILE}"
    echo "   Created placeholder ${ENV_FILE}."
    echo "   Replace the API key for initial testing, or let CI/CD handle it."
fi

# ── 6. Set ownership ──────────────────────────────────────────
echo "[6/8] Setting file ownership..."
chown -R "${APP_USER}:${APP_GROUP}" /opt/teethan-poc

# ── 7. Install systemd service ────────────────────────────────
echo "[7/8] Installing systemd service..."
cp "${APP_DIR}/deploy/teethan-poc.service" /etc/systemd/system/teethan-poc.service
systemctl daemon-reload
systemctl enable teethan-poc
echo "   Service installed and enabled (will start on boot)."

# ── 8. Summary ────────────────────────────────────────────────
echo "[8/8] Bootstrap complete."
echo ""
echo "═══════════════════════════════════════════════════════════"
echo "  NEXT STEPS"
echo "═══════════════════════════════════════════════════════════"
echo ""
echo "  1. For initial testing, add your API key to the env file:"
echo "     nano ${ENV_FILE}"
echo "     (Replace sk-placeholder-replace-me with your real key)"
echo ""
echo "  2. Start the service:"
echo "     systemctl start teethan-poc"
echo ""
echo "  3. Verify it's running:"
echo "     systemctl status teethan-poc"
echo "     curl -sf http://127.0.0.1:8000/docs -o /dev/null && echo 'OK'"
echo ""
echo "  4. Check the external URL:"
echo "     curl -sf https://teethan-poc.teethan.com/docs -o /dev/null && echo 'OK'"
echo ""
echo "  5. Set up GitHub Secret DEPLOY_ENV (the full env file content):"
echo "     https://github.com/teethan-org/teethan-backend/settings/secrets/actions"
echo "     Create a secret named DEPLOY_ENV with your full .env content (see .env.example)."
echo "     On first deploy, CI/CD will write it to ${ENV_FILE}."
echo ""
echo "  6. Install the GitHub Actions runner:"
echo "     RUNNER_TOKEN=Axxx... bash /opt/teethan-poc/app/scripts/setup-runner.sh"
echo ""
echo "  7. Find the Caddy config (for reference):"
echo "     find / -name Caddyfile 2>/dev/null"
echo "     caddy environ 2>/dev/null || echo 'caddy not in PATH'"
echo ""
