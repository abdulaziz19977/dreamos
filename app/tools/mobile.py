"""Mobile apps (Flutter) on this PC.
 app setup               what is installed (Flutter, Android SDK, Java) and the exact steps for what is missing
 app new: <brief>        new Flutter app in the project folder (flutter create + screens built + flutter test)
 app build <folder>      flutter pub get -> flutter test -> flutter build apk --release -> the APK with a ⬇ button
iPhone (iOS) builds need macOS + Xcode (or a cloud Mac service like Codemagic); Play Store / App Store upload is yours."""
import re
import shutil
import subprocess
from pathlib import Path
from .. import db

SETUP_LINUX = """1. Flutter: `sudo snap install flutter --classic` tarpor `flutter --version`
2. Android: Android Studio install (snap: `sudo snap install android-studio --classic`), khule SDK + "Android SDK Command-line Tools" install
3. `flutter doctor --android-licenses` (sob y), tarpor `flutter doctor` — Android toolchain ✓ hole ready
4. Phone-e test: Developer options > USB debugging, phone USB-te lagiye `flutter devices`"""
SETUP_WIN = """1. Flutter: flutter.dev theke Windows zip, C:\\src\\flutter e unzip, PATH-e C:\\src\\flutter\\bin
2. Android Studio install, SDK + Command-line Tools
3. `flutter doctor --android-licenses`, tarpor `flutter doctor`"""


def _sh(cmd, cwd=None, timeout=1800):
    r = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout, shell=isinstance(cmd, str))
    return r.returncode, (r.stdout or "") + (r.stderr or "")


def setup_status():
    import sys
    fl = shutil.which("flutter")
    lines = ["📱 Mobile app setup:"]
    if not fl:
        lines += ["❌ Flutter nai", SETUP_WIN if sys.platform.startswith("win") else SETUP_LINUX]
        return "\n".join(lines), False
    code, out = _sh([fl, "doctor"], timeout=300)
    ok_android = bool(re.search(r"\[✓\] Android toolchain", out))
    lines.append("✅ Flutter ache")
    lines.append("✅ Android toolchain ready" if ok_android else "❌ Android toolchain thik nai — `flutter doctor` dekho:\n" + "\n".join(l for l in out.splitlines() if "Android" in l or "✗" in l or "!" in l)[:800])
    lines.append("ℹ️ iPhone build: Mac + Xcode lage (ba Codemagic-er moto cloud Mac). Ei PC theke Android APK hobe.")
    return "\n".join(lines), ok_android


def build_apk(ctx, folder):
    p = Path(folder.strip().strip('"')).expanduser()
    if not (p / "pubspec.yaml").is_file():
        return f"Eta Flutter project na (pubspec.yaml nai): {p}"
    fl = shutil.which("flutter")
    if not fl:
        return setup_status()[0]
    if not ctx.need("shell.run", f"flutter build apk ({p})", f"'{p}' e: flutter pub get → flutter test → flutter build apk --release"):
        return "DENIED"
    ctx.log("1/3 flutter pub get…")
    code, out = _sh([fl, "pub", "get"], cwd=p, timeout=900)
    if code:
        return "❌ pub get fail:\n" + out[-1500:]
    if (p / "test").is_dir():
        ctx.log("2/3 flutter test…")
        code, out = _sh([fl, "test"], cwd=p, timeout=1800)
        if code:
            return "❌ Test fail, tai APK banai ni:\n" + out[-2000:] + f"\n\nFix korate: `code {p}: flutter test fail thik koro`"
    ctx.log("3/3 flutter build apk --release (prothom bar 5-15 minute)…")
    code, out = _sh([fl, "build", "apk", "--release"], cwd=p, timeout=3600)
    apk = p / "build" / "app" / "outputs" / "flutter-apk" / "app-release.apk"
    if code or not apk.is_file():
        return "❌ APK build fail:\n" + out[-2000:]
    dst = db.DATA / "exports" / f"{p.name}-{apk.stat().st_mtime:.0f}.apk"
    dst.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(apk, dst)
    return (f"✅ Android APK ready ({apk.stat().st_size // 1048576} MB)\n[[path:{dst}]]\n"
            "Phone-e install: APK phone-e niye 'Install unknown apps' allow kore kholo. Play Store-e upload tumi korba "
            "(release-er jonno nijer signing key lage: android/key.properties).")


def new_app(ctx, brief, llm):
    from .. import projects
    fl = shutil.which("flutter")
    if not fl:
        return "Flutter install nai, tai shudhu plan banabo.\n\n" + projects.build(ctx, "mobile app: " + brief, llm)
    ws = projects.get(ctx.ws_id) or {"name": "DreamLance IT", "id": ctx.ws_id}
    root = projects._pick_root(ctx, ws)
    if not root:
        return "Kothay rakhbo pai ni."
    name = re.sub(r"[^a-z0-9_]", "_", projects.folder_name(brief, "app").replace("-", "_"))[:40].strip("_") or "dream_app"
    if not name[0].isalpha():
        name = "app_" + name
    target = root / name
    if target.exists():
        return f"'{target}' age thekei ache. `app build {target}` ba `code {target}: ...`"
    if not ctx.need("shell.run", f"flutter create {target}", f"Notun Flutter app: flutter create --org com.dreamlanceit {name}"):
        return "DENIED"
    root.mkdir(parents=True, exist_ok=True)
    code, out = _sh([fl, "create", "--org", "com.dreamlanceit", "--project-name", name, str(target)], timeout=900)
    if code:
        return "❌ flutter create fail:\n" + out[-1500:]
    if not ws.get("folder") and ws.get("id"):
        db.x("UPDATE workspaces SET folder=? WHERE id=?", (str(root), ws["id"]))
    from . import ship
    res = ship.ship(ctx, str(target), "Build this Flutter app: " + brief + "\nUse Material 3, clean folder structure (lib/screens, lib/widgets, lib/models, lib/services), "
                    "Bangla text support, responsive layouts, and widget tests in test/. Keep `flutter test` passing.", "flutter test")
    return f"📱 Flutter app: {target}\n\n{res[-1500:]}\n\nAPK banate: `app build {target}`"


def detect(text):
    if re.match(r"^\s*(app setup|mobile setup|flutter setup|flutter doctor)\s*$", text, re.I):
        return ("app_setup",)
    m = re.match(r"^\s*(?:app|apk|mobile app|android app)\s+build\s+(.+)$", text, re.I)
    if m:
        return ("app_build", m.group(1).strip())
    m = re.match(r"^\s*(?:app new|new app|mobile app banao|android app banao|app banao)\s*[:\-]\s*(.+)$", text, re.I | re.S)
    if m:
        return ("app_new", m.group(1).strip())
    return None
