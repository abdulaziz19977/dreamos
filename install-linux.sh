#!/usr/bin/env bash
# DreamOS installer for Linux (Ubuntu/Debian/Fedora/Arch). Run from the project folder:  bash install-linux.sh
set -euo pipefail
cd "$(dirname "$0")"
DIR="$(pwd)"
say() { printf '\n\033[1;36m==> %s\033[0m\n' "$*"; }

say "1/5 Python check"
PY="$(command -v python3.12 || command -v python3.11 || command -v python3.10 || command -v python3 || true)"
[ -n "$PY" ] || { echo "python3 nai. Install: sudo apt install python3 python3-venv python3-pip"; exit 1; }
"$PY" -c 'import sys; sys.exit(0 if sys.version_info>=(3,10) else 1)' || { echo "Python 3.10+ lagbe"; exit 1; }
"$PY" -m venv .venv 2>/dev/null || { echo "venv nai. Install: sudo apt install python3-venv"; exit 1; }

say "2/5 Python packages"
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

say "3/5 Browser (Playwright Chromium) - login handoff, video, PDF export"
.venv/bin/python -m playwright install chromium || echo "(!) Chromium install fail - browser feature pore: .venv/bin/python -m playwright install --with-deps chromium"
command -v ffmpeg >/dev/null || echo "(i) ffmpeg nai (optional, local video transcribe er jonno): sudo apt install ffmpeg"

say "4/5 Start script + autostart"
cat > start-linux.sh <<EOS
#!/usr/bin/env bash
cd "$DIR"
exec .venv/bin/python run.py
EOS
chmod +x start-linux.sh
if command -v systemctl >/dev/null && systemctl --user show-environment >/dev/null 2>&1; then
  mkdir -p "$HOME/.config/systemd/user"
  cat > "$HOME/.config/systemd/user/dreamos.service" <<EOS
[Unit]
Description=DreamOS personal AI operations server
After=network-online.target

[Service]
WorkingDirectory=$DIR
ExecStart=$DIR/.venv/bin/python run.py
Restart=on-failure
RestartSec=5
Environment=PYTHONUNBUFFERED=1
# visible browser (login handoff) needs your desktop session:
Environment=DISPLAY=${DISPLAY:-:0}

[Install]
WantedBy=default.target
EOS
  systemctl --user daemon-reload
  systemctl --user enable --now dreamos.service
  loginctl enable-linger "$USER" 2>/dev/null || true
  say "5/5 Service started (auto-start on boot)"
  sleep 4
  systemctl --user --no-pager status dreamos.service | head -5 || true
else
  say "5/5 systemd nai - manual start: ./start-linux.sh"
fi

TOKEN_FILE="$DIR/data/.token"
for _ in 1 2 3 4 5 6 7 8; do [ -f "$TOKEN_FILE" ] && break; sleep 1; done
echo
echo "======================================================="
echo " DreamOS ready:  http://localhost:8000"
echo " ACCESS TOKEN :  $(cat "$TOKEN_FILE" 2>/dev/null || echo '(server start hoyni - ./start-linux.sh chalao)')"
echo " Phone (Tailscale): http://<tailscale-ip>:8000"
echo " Logs: journalctl --user -u dreamos -f   |  Stop: systemctl --user stop dreamos"
echo "======================================================="
