#!/usr/bin/env bash
# Linux & macOS Workstation Installer for AiP Clinical Studio
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
INSTALL_DIR="${AIP_INSTALL_DIR:-$HOME/.local/share/aip-clinical-studio}"
DATA_DIR="${AIP_DATA_DIR:-$INSTALL_DIR/data}"

echo "=== AiP Clinical Studio Installer (Linux/macOS) ==="
echo "Installing to: $INSTALL_DIR"

command -v python3 >/dev/null 2>&1 || { echo "Error: python3 (3.11+) is required."; exit 1; }

if [ ! -f "$ROOT_DIR/frontend/dist/index.html" ]; then
  echo "Building frontend bundle..."
  (cd "$ROOT_DIR/frontend" && [ -d node_modules ] || npm install; npm run build)
fi

mkdir -p "$INSTALL_DIR/backend" "$INSTALL_DIR/frontend/dist" "$DATA_DIR"
cp -R "$ROOT_DIR/backend/app" "$INSTALL_DIR/backend/"
cp "$ROOT_DIR/backend/requirements.txt" "$INSTALL_DIR/backend/"
cp -R "$ROOT_DIR/frontend/dist/." "$INSTALL_DIR/frontend/dist/"
cp "$ROOT_DIR/ai_prosthetic_socket_architecture_explorer.html" "$INSTALL_DIR/"

if [ ! -d "$INSTALL_DIR/.venv" ]; then
  python3 -m venv "$INSTALL_DIR/.venv"
fi
"$INSTALL_DIR/.venv/bin/pip" install --upgrade pip --quiet
"$INSTALL_DIR/.venv/bin/pip" install -r "$INSTALL_DIR/backend/requirements.txt" --quiet

LAUNCHER="$INSTALL_DIR/launch-aip.sh"
cat > "$LAUNCHER" <<EOF
#!/usr/bin/env bash
set -euo pipefail
export AIP_DATA_DIR="$DATA_DIR"
PORT="\$(python3 -c 'import socket; s=socket.socket(); s.bind(("127.0.0.1",0)); print(s.getsockname()[1]); s.close()')"
export AIP_CORS_ORIGINS="http://127.0.0.1:\$PORT,http://localhost:\$PORT"
cd "$INSTALL_DIR/backend"
"$INSTALL_DIR/.venv/bin/python" -m uvicorn app.main:app --host 127.0.0.1 --port "\$PORT" &
SERVER_PID=\$!
trap 'kill "\$SERVER_PID" 2>/dev/null || true' EXIT INT TERM
for _ in \$(seq 1 40); do
  if curl -sf "http://127.0.0.1:\$PORT/api/health" >/dev/null 2>&1; then break; fi
  sleep 0.25
done
URL="http://127.0.0.1:\$PORT/"
if command -v xdg-open >/dev/null 2>&1; then
  xdg-open "\$URL" >/dev/null 2>&1 || true
elif command -v open >/dev/null 2>&1; then
  open "\$URL" || true
fi
wait "\$SERVER_PID"
EOF
chmod +x "$LAUNCHER"

if [ -d "$HOME/.local/share/applications" ]; then
  cat > "$HOME/.local/share/applications/aip-clinical-studio.desktop" <<EOF
[Desktop Entry]
Name=AiP Clinical Studio
Comment=Prosthetic Socket AI & Parametric CAD Studio
Exec=$LAUNCHER
Terminal=false
Type=Application
Categories=MedicalSoftware;Science;
EOF
fi

echo "Install complete! Run: $LAUNCHER"
