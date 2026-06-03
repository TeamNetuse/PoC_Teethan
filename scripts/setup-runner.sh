#!/usr/bin/env bash
set -euo pipefail

# ═══════════════════════════════════════════════════════════════
# Teethan PoC — GitHub Actions Self-Hosted Runner Setup
#
# Run as root via AWS Session Manager:
#   sudo su
#   RUNNER_TOKEN=Axxx... bash /opt/teethan-poc/app/scripts/setup-runner.sh
# ═══════════════════════════════════════════════════════════════

# ── Configuration ──────────────────────────────────────────────
RUNNER_USER="github-runner"
APP_USER="teethan"
APP_GROUP="teethan"
APP_DIR="/opt/teethan-poc/app"
REPO_OWNER="teethan-org"
REPO_NAME="teethan-backend"
RUNNER_NAME="teethan-poc-dev"
RUNNER_LABELS="teethan-poc-dev"
RUNNER_DIR="/home/${RUNNER_USER}/actions-runner"
# ───────────────────────────────────────────────────────────────

echo "═══════════════════════════════════════════════════════════"
echo "  GitHub Actions Self-Hosted Runner Setup"
echo "═══════════════════════════════════════════════════════════"
echo ""

# ── Pre-flight checks ─────────────────────────────────────────
if [ "$(id -u)" -ne 0 ]; then
    echo "ERROR: Run this script as root (sudo su first)."
    exit 1
fi

if [ -z "${RUNNER_TOKEN:-}" ]; then
    echo "ERROR: RUNNER_TOKEN is not set."
    echo ""
    echo "Get a token from:"
    echo "  https://github.com/${REPO_OWNER}/${REPO_NAME}/settings/actions/runners/new"
    echo ""
    echo "Then run:"
    echo "  RUNNER_TOKEN=Axxx... bash $0"
    exit 1
fi

# ── 1. Create runner user ────────────────────────────────────
echo "[1/5] Creating runner user '${RUNNER_USER}'..."
if ! id "${RUNNER_USER}" &>/dev/null; then
    useradd --system --create-home --shell /bin/bash "${RUNNER_USER}"
    echo "   Created system user '${RUNNER_USER}'."
else
    echo "   User '${RUNNER_USER}' already exists."
fi

# ── 2. Configure limited sudoers ─────────────────────────────
echo "[2/5] Configuring sudoers for limited systemctl access..."
cat > "/etc/sudoers.d/${RUNNER_USER}" << SUDOEOF
${RUNNER_USER} ALL=(root) NOPASSWD: /usr/bin/systemctl restart teethan-poc
${RUNNER_USER} ALL=(root) NOPASSWD: /usr/bin/systemctl status teethan-poc
${RUNNER_USER} ALL=(root) NOPASSWD: /usr/bin/tee /etc/teethan-poc.env
${RUNNER_USER} ALL=(root) NOPASSWD: /usr/bin/chmod 600 /etc/teethan-poc.env
${RUNNER_USER} ALL=(root) NOPASSWD: /usr/bin/chown root\:root /etc/teethan-poc.env
SUDOEOF
chmod 440 "/etc/sudoers.d/${RUNNER_USER}"
echo "   Sudoers rule installed (restart + status only)."

# ── 3. Grant write access to app directory ────────────────────
echo "[3/5] Granting app directory access to ${RUNNER_USER}..."
usermod -aG "${APP_GROUP}" "${RUNNER_USER}"
# Ensure group has read+write+execute on all dirs and read on files
chmod -R g+rwX "${APP_DIR}"
# Set SGID on directories so new files inherit the group
find "${APP_DIR}" -type d -exec chmod g+s {} +
echo "   ${RUNNER_USER} added to ${APP_GROUP} group with write access."

# ── 4. Download and configure the runner ──────────────────────
echo "[4/5] Downloading and configuring GitHub Actions runner..."

# Detect architecture
ARCH=$(uname -m)
if [ "${ARCH}" = "x86_64" ]; then
    RUNNER_ARCH="x64"
elif [ "${ARCH}" = "aarch64" ]; then
    RUNNER_ARCH="arm64"
else
    echo "ERROR: Unsupported architecture: ${ARCH}"
    exit 1
fi

# Get latest runner version
LATEST_VERSION=$(curl -s https://api.github.com/repos/actions/runner/releases/latest \
    | grep '"tag_name"' | cut -d'"' -f4 | sed 's/v//')
echo "   Latest runner version: ${LATEST_VERSION} (${RUNNER_ARCH})"

# Download and extract as the runner user
sudo -u "${RUNNER_USER}" bash -c "
    set -euo pipefail
    mkdir -p '${RUNNER_DIR}'
    cd '${RUNNER_DIR}'

    # Download
    curl -sL 'https://github.com/actions/runner/releases/download/v${LATEST_VERSION}/actions-runner-linux-${RUNNER_ARCH}-${LATEST_VERSION}.tar.gz' \
        -o runner.tar.gz

    # Extract
    tar xzf runner.tar.gz
    rm runner.tar.gz

    # Configure
    ./config.sh \
        --url https://github.com/${REPO_OWNER}/${REPO_NAME} \
        --token ${RUNNER_TOKEN} \
        --name '${RUNNER_NAME}' \
        --labels '${RUNNER_LABELS}' \
        --work _work \
        --unattended \
        --replace
"
echo "   Runner configured with label '${RUNNER_LABELS}'."

# ── 5. Install as systemd service and start ────────────────────
echo "[5/5] Installing runner as systemd service..."
cd "${RUNNER_DIR}"
./svc.sh install "${RUNNER_USER}"
./svc.sh start
echo "   Runner service installed and started."

echo ""
echo "═══════════════════════════════════════════════════════════"
echo "  Runner Setup Complete"
echo "═══════════════════════════════════════════════════════════"
echo ""
echo "  Runner name:  ${RUNNER_NAME}"
echo "  Runner label: ${RUNNER_LABELS}"
echo "  Runner user:  ${RUNNER_USER}"
echo "  Runner dir:   ${RUNNER_DIR}"
echo ""
echo "  Verify online at:"
echo "    https://github.com/${REPO_OWNER}/${REPO_NAME}/settings/actions/runners"
echo ""
echo "  Service commands:"
echo "    cd ${RUNNER_DIR} && sudo ./svc.sh status"
echo "    cd ${RUNNER_DIR} && sudo ./svc.sh stop"
echo "    cd ${RUNNER_DIR} && sudo ./svc.sh start"
echo ""
