#!/usr/bin/env bash
# Builds dist/DreamOS-Setup-<v>.exe (Windows, NSIS), dist/dreamos_<v>_all.deb (Ubuntu/Debian) and dist/dreamos-<v>-linux.tar.gz (any Linux).
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT="$(pwd)"; V="$(cat packaging/VERSION)"; OUT="$ROOT/dist"; TMP="$(mktemp -d)"
mkdir -p "$OUT"
# Release gate: nothing is built unless every test passes, including the UI smoke test that clicks through every screen.
if [ "${SKIP_TESTS:-0}" != "1" ]; then
  echo "== tests (release gate) =="
  timeout 600 python3 -m pytest -q tests || { echo "TESTS FAILED — no build. Fix first (SKIP_TESTS=1 only for emergencies)."; exit 1; }
fi
cp packaging/VERSION app/VERSION            # the installed app can read its own version (update check)
payload() {   # $1 = target dir: app code only (no data, no venv, no git, no caches)
  mkdir -p "$1"
  tar -cf - --exclude='__pycache__' --exclude='*.pyc' app run.py requirements.txt requirements-voice.txt requirements-analysis.txt requirements-db.txt README.md | tar -xf - -C "$1"
}
# ---- Windows ----
W="$ROOT/packaging/windows/payload"; rm -rf "$W"; payload "$W"
cp packaging/windows/install.ps1 packaging/windows/tray.ps1 packaging/windows/DreamOS.vbs packaging/windows/stop.vbs packaging/windows/dreamos.ico "$W/"
for f in "$W"/*.vbs "$W"/*.ps1; do sed -i 's/\r$//; s/$/\r/' "$f"; done
(cd packaging/windows && makensis -V2 -DVERSION="$V" dreamos.nsi)
rm -rf "$W"
# ---- Debian/Ubuntu .deb ----
D="$TMP/deb"; payload "$D/opt/dreamos"
install -Dm755 packaging/linux/dreamos "$D/usr/bin/dreamos"
install -Dm644 packaging/linux/dreamos.desktop "$D/usr/share/applications/dreamos.desktop"
install -Dm644 packaging/dreamos.png "$D/usr/share/icons/hicolor/256x256/apps/dreamos.png"
mkdir -p "$D/DEBIAN"
cat > "$D/DEBIAN/control" <<EOC
Package: dreamos
Version: $V
Section: utils
Priority: optional
Architecture: all
Depends: python3 (>= 3.10), python3-venv, python3-pip, git, curl, xdg-utils
Recommends: ffmpeg
Maintainer: Noman (DreamLance IT) <noreply@dreamlanceit.com>
Description: DreamOS personal AI operations system
 Your own AI work agent: code (build/test/fix/deploy to staging), SEO autopilot,
 Google/Meta ad drafts, site monitors, client management, Telegram control.
 Runs on your PC; you approve plans, publishing and payments.
EOC
cat > "$D/DEBIAN/postinst" <<'EOC'
#!/bin/sh
set -e
command -v update-desktop-database >/dev/null && update-desktop-database -q || true
command -v gtk-update-icon-cache >/dev/null && gtk-update-icon-cache -q /usr/share/icons/hicolor || true
echo "DreamOS installed. App menu theke 'DreamOS' kholo, ba terminal e: dreamos open"
EOC
chmod 755 "$D/DEBIAN/postinst"
find "$D/opt/dreamos" -type d -exec chmod 755 {} +; find "$D/opt/dreamos" -type f -exec chmod 644 {} +
dpkg-deb --build --root-owner-group "$D" "$OUT/dreamos_${V}_all.deb" >/dev/null
# ---- any Linux: tar.gz with the script installer ----
L="$TMP/dreamos-$V"; payload "$L"; cp install-linux.sh "$L/"; cp packaging/dreamos.png "$L/"
tar -C "$TMP" -czf "$OUT/dreamos-$V-linux.tar.gz" "dreamos-$V"
rm -rf "$TMP"
ls -la "$OUT"
