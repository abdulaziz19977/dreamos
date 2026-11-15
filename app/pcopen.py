"""Open things on Noman's computer for him: Settings pages, apps, folders / documents, websites (Windows, Linux, macOS).
Only known Settings pages, apps found on this PC, existing folders / documents and http(s) links are opened — never a script or an
.exe from a web page or file. Needs the 'pc.open' permission (low risk: it only opens windows, it changes nothing)."""
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

WIN_SETTINGS = {
    "settings": "", "setting": "", "সেটিং": "", "সেটিংস": "",
    "wifi": "network-wifi", "wi-fi": "network-wifi", "network": "network", "internet": "network", "ethernet": "network-ethernet",
    "bluetooth": "bluetooth", "display": "display", "screen": "display", "brightness": "display", "night light": "nightlight",
    "sound": "sound", "volume": "sound", "audio": "sound", "notification": "notifications", "notifications": "notifications",
    "battery": "batterysaver", "power": "powersleep", "sleep": "powersleep", "storage": "storagesense", "disk": "storagesense",
    "windows update": "windowsupdate", "update": "windowsupdate", "apps": "appsfeatures", "installed apps": "appsfeatures",
    "default apps": "defaultapps", "startup": "startupapps", "privacy": "privacy", "camera": "privacy-webcam", "microphone": "privacy-microphone",
    "mic": "privacy-microphone", "location": "privacy-location", "personalization": "personalization", "wallpaper": "personalization-background",
    "background": "personalization-background", "theme": "themes", "colors": "colors", "dark mode": "colors", "taskbar": "taskbar",
    "mouse": "mousetouchpad", "touchpad": "devices-touchpad", "keyboard": "typing", "typing": "typing", "language": "regionlanguage",
    "bangla keyboard": "regionlanguage", "date": "dateandtime", "time": "dateandtime", "date time": "dateandtime", "printers": "printers",
    "printer": "printers", "devices": "connecteddevices", "accounts": "yourinfo", "account": "yourinfo", "sign-in": "signinoptions",
    "password": "signinoptions", "vpn": "network-vpn", "proxy": "network-proxy", "hotspot": "network-mobilehotspot", "about": "about",
    "system": "about", "security": "windowsdefender", "defender": "windowsdefender", "firewall": "windowsdefender", "backup": "backup",
    "recovery": "recovery", "activation": "activation", "focus": "quiethours", "multitasking": "multitasking", "clipboard": "clipboard",
}
WIN_APPS = {"notepad": "notepad", "calculator": "calc", "calc": "calc", "file explorer": "explorer", "explorer": "explorer", "files": "explorer",
            "task manager": "taskmgr", "control panel": "control", "paint": "mspaint", "cmd": "cmd", "terminal": "wt", "powershell": "powershell",
            "chrome": "chrome", "edge": "msedge", "firefox": "firefox", "word": "winword", "excel": "excel", "powerpoint": "powerpnt",
            "vs code": "code", "vscode": "code", "camera app": "microsoft.windows.camera:", "snipping tool": "snippingtool", "store": "ms-windows-store:",
            "photos": "ms-photos:", "mail": "outlookmail:", "calendar": "outlookcal:", "clock": "ms-clock:", "whatsapp": "whatsapp:", "telegram": "tg:",
            "spotify": "spotify:", "device manager": "devmgmt.msc", "disk management": "diskmgmt.msc", "services": "services.msc",
            "registry": None, "regedit": None}
LINUX_SETTINGS = {"": "", "network-wifi": "wifi", "network": "network", "bluetooth": "bluetooth", "display": "display", "sound": "sound",
                  "notifications": "notifications", "batterysaver": "power", "powersleep": "power", "privacy": "privacy",
                  "personalization-background": "background", "mousetouchpad": "mouse", "typing": "keyboard", "regionlanguage": "region",
                  "dateandtime": "datetime", "printers": "printers", "yourinfo": "user-accounts", "about": "info-overview", "defaultapps": "default-apps"}
LINUX_APPS = {"file explorer": "nautilus", "files": "nautilus", "explorer": "nautilus", "calculator": "gnome-calculator", "notepad": "gedit",
              "terminal": "gnome-terminal", "task manager": "gnome-system-monitor", "chrome": "google-chrome", "vs code": "code", "vscode": "code",
              "firefox": "firefox", "edge": "microsoft-edge", "word": "libreoffice --writer", "excel": "libreoffice --calc"}
DOC_EXT = re.compile(r"\.(pdf|docx?|xlsx?|pptx?|csv|txt|md|png|jpe?g|gif|webp|mp4|mp3|wav|zip|html?)$", re.I)
SETTINGS_WORDS = re.compile(r"settings?|সেটিং|setting", re.I)


def _plat():
    return "win" if os.name == "nt" else ("mac" if sys.platform == "darwin" else "linux")


def resolve(target):
    """-> (kind, value, label) or (None, None, why). kind: settings | app | path | url"""
    t = re.sub(r"\s+", " ", (target or "").strip().strip('"')).strip()
    low = t.lower()
    if not t:
        return None, None, "ki kholbo bolo"
    if re.match(r"^https?://", t):
        return "url", t, t
    p = Path(t).expanduser()
    if (p.is_dir() or (p.is_file() and DOC_EXT.search(p.name))) and len(t) > 2:
        return "path", str(p), p.name or str(p)
    clean = re.sub(r"\b(open|kholo|khulo|khule dao|chalu|start|the|my|amar|er|page|app|application|windows)\b|খুলে দাও|খোলো|খুলো|আমার|এর", " ", low)
    clean = re.sub(r"\s+", " ", clean).strip(" .")
    if SETTINGS_WORDS.search(low):
        key = re.sub(r"\b(settings?)\b|সেটিংস|সেটিং", " ", clean).strip()
        for k, v in sorted(WIN_SETTINGS.items(), key=lambda x: -len(x[0])):
            if k and k in key:
                return "settings", v, f"Settings → {k}"
        return "settings", "", "Settings"
    for k, v in sorted(WIN_SETTINGS.items(), key=lambda x: -len(x[0])):
        if k and clean == k:
            return "settings", v, f"Settings → {k}"
    for k in sorted(set(WIN_APPS) | set(LINUX_APPS), key=len, reverse=True):
        if clean == k or clean.endswith(" " + k) or clean.startswith(k + " "):
            return "app", k, k
    if re.fullmatch(r"[\w .+-]{2,40}", clean) and shutil.which(clean.replace(" ", "")):
        return "app", clean.replace(" ", ""), clean
    return None, None, f"'{t}' chinte parlam na — Settings page, app-er naam, folder path ba website link dao"


def command(kind, value):
    """-> (argv or None, shell_string or None) for this OS. Pure function (tested on every OS)."""
    pl = _plat()
    if kind == "url" or kind == "path":
        if pl == "win":
            return None, value                                   # os.startfile
        return (["open", value] if pl == "mac" else ["xdg-open", value]), None
    if kind == "settings":
        if pl == "win":
            return None, "ms-settings:" + value
        if pl == "mac":
            return ["open", "x-apple.systempreferences:"], None
        panel = LINUX_SETTINGS.get(value, "")
        for exe in ("gnome-control-center", "systemsettings", "xfce4-settings-manager"):
            if shutil.which(exe):
                return [exe] + ([panel] if panel and exe == "gnome-control-center" else []), None
        return None, None
    if kind == "app":
        if pl == "win":
            v = WIN_APPS.get(value, value)
            if v is None:
                return None, None
            return None, v
        if pl == "mac":
            return ["open", "-a", value.title()], None
        v = LINUX_APPS.get(value, value)
        exe = v.split()[0]
        return (v.split() if shutil.which(exe) else None), None
    return None, None


def open_target(ctx, target):
    kind, value, label = resolve(target)
    if not kind:
        return label
    if kind == "app" and WIN_APPS.get(value, "") is None and value in WIN_APPS:
        return f"'{value}' DreamOS khole na (system bodlano jay) — dorkar hole tumi nije kholo."
    if not ctx.need("pc.open", "pc", f"Tomar computer-e kholbe: {label}"):
        return "DENIED"
    argv, startfile = command(kind, value)
    try:
        if startfile is not None and _plat() == "win":
            if kind == "app" and not re.search(r"[:.]", startfile):
                subprocess.Popen(["cmd", "/c", "start", "", startfile], creationflags=0x08000000)
            else:
                os.startfile(startfile)                          # noqa — Windows only
        elif argv:
            subprocess.Popen(argv, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        else:
            return f"Ei computer-e {label} kholar upay pai ni."
    except Exception as ex:
        return f"{label} kholte parlam na: {str(ex)[:120]}"
    return f"opened {label}"
