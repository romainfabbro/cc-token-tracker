#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BIN_DIR="${HOME}/.local/bin"
SHARE_DIR="${HOME}/.local/share/cc-track"

echo "Installing cc-track dependencies..."
if command -v uv &>/dev/null; then
    uv pip install --system rich typer 2>/dev/null \
        || uv pip install rich typer 2>/dev/null \
        || pip3 install --user rich typer
else
    pip3 install --user rich typer
fi

mkdir -p "${BIN_DIR}" "${SHARE_DIR}"

cat > "${BIN_DIR}/cc-track" <<EOF
#!/usr/bin/env bash
export PYTHONPATH="${SCRIPT_DIR}/src:\${PYTHONPATH:-}"
exec python3 "${SCRIPT_DIR}/src/cc_track/cli.py" "\$@"
EOF
chmod +x "${BIN_DIR}/cc-track"

echo ""
echo "✓ cc-track installed to ${BIN_DIR}/cc-track"

if [[ ":${PATH}:" != *":${BIN_DIR}:"* ]]; then
    echo ""
    echo "  ~/.local/bin is not in your PATH. Add this to ~/.bashrc or ~/.zshrc:"
    echo "  export PATH=\"\${HOME}/.local/bin:\${PATH}\""
fi

echo ""
echo "Usage:"
echo "  cc-track              # latest session report"
echo "  cc-track list         # all sessions"
echo "  cc-track live         # live dashboard (Ctrl+C to exit)"
echo "  cc-track trends       # efficiency trends"
echo "  cc-track --help       # full help"
