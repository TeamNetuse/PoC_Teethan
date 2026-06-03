#!/usr/bin/env bash
set -euo pipefail

# ═══════════════════════════════════════════════════════════════
# Teethan PoC — Deployment Script
#
# Called by the GitHub Actions deploy workflow on the self-hosted
# runner. Can also be run manually:
#   sudo -u github-runner bash /opt/teethan-poc/app/scripts/deploy.sh
# ═══════════════════════════════════════════════════════════════

# ── Configuration ──────────────────────────────────────────────
APP_DIR="/opt/teethan-poc/app"
VENV_DIR="${APP_DIR}/.venv"
ENV_FILE="/etc/teethan-poc.env"
SERVICE_NAME="teethan-poc"
HEALTH_URL="http://127.0.0.1:8000/docs"
HEALTH_TIMEOUT=30
# ───────────────────────────────────────────────────────────────

echo "═══════════════════════════════════════════════════════════"
echo "  Teethan PoC — Deploy"
echo "═══════════════════════════════════════════════════════════"

cd "${APP_DIR}"

# Allow git operations regardless of repo ownership (runner user != repo owner)
git config --global --add safe.directory "${APP_DIR}"

# Authenticate git pulls using GitHub Actions token (if available)
if [ -n "${GITHUB_TOKEN:-}" ]; then
    git -C "${APP_DIR}" remote set-url origin \
        "https://x-access-token:${GITHUB_TOKEN}@github.com/teethan-org/teethan-backend.git"
fi

# ── 1. Pull latest code ───────────────────────────────────────
echo "[1/6] Pulling latest code from origin/dev..."
BEFORE=$(git rev-parse --short HEAD 2>/dev/null || echo "none")
git fetch origin dev
git reset --hard origin/dev
AFTER=$(git rev-parse --short HEAD)
echo "   ${BEFORE} → ${AFTER}"

# ── 2. Write environment file from GitHub Actions Secrets ─────
echo "[2/6] Writing environment file to ${ENV_FILE}..."
if [ -n "${DEPLOY_ENV_CONTENT:-}" ]; then
    # DEPLOY_ENV_CONTENT is passed by the GitHub Actions workflow
    # containing all env vars rendered from secrets
    echo "${DEPLOY_ENV_CONTENT}" | sudo tee "${ENV_FILE}" > /dev/null
    sudo chmod 600 "${ENV_FILE}"
    sudo chown root:root "${ENV_FILE}"
    echo "   Environment file written from GitHub Secrets."
elif [ -f "${ENV_FILE}" ]; then
    echo "   No DEPLOY_ENV_CONTENT provided. ${ENV_FILE} already exists — keeping it."
else
    echo "   ERROR: ${ENV_FILE} not found and no DEPLOY_ENV_CONTENT provided."
    echo "   Either set GitHub Secrets or create ${ENV_FILE} manually."
    exit 1
fi

# ── 3. Install/update dependencies ────────────────────────────
echo "[3/6] Installing dependencies..."
"${VENV_DIR}/bin/pip" install --upgrade pip --quiet
"${VENV_DIR}/bin/pip" install -e "${APP_DIR}" --quiet
echo "   Dependencies updated."

# ── 4. Fix group ownership ────────────────────────────────────
echo "[4/6] Fixing file ownership..."
chgrp -R teethan "${APP_DIR}" 2>/dev/null || true

# ── 5. Restart service ────────────────────────────────────────
echo "[5/6] Restarting ${SERVICE_NAME}..."
sudo systemctl restart "${SERVICE_NAME}"

# ── 6. Health check ───────────────────────────────────────────
echo "[6/6] Running health check..."
ELAPSED=0
until curl -sf "${HEALTH_URL}" -o /dev/null 2>/dev/null; do
    sleep 2
    ELAPSED=$((ELAPSED + 2))
    if [ "${ELAPSED}" -ge "${HEALTH_TIMEOUT}" ]; then
        echo ""
        echo "   ERROR: Health check failed after ${HEALTH_TIMEOUT}s."
        echo "   Service status:"
        sudo systemctl status "${SERVICE_NAME}" --no-pager || true
        exit 1
    fi
done
echo "   Health check passed (${ELAPSED}s)."

echo ""
echo "═══════════════════════════════════════════════════════════"
echo "  Deploy complete: ${AFTER}"
echo "═══════════════════════════════════════════════════════════"
