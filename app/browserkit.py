"""One way to open a headless browser for DreamOS's own eyes (screenshots, site checks, verify).
Playwright's own Chromium first; if it was never downloaded (common on Windows installs), the Edge or Chrome already on this PC."""


def launch(pw, **kw):
    errs = []
    try:
        return pw.chromium.launch(**kw)
    except Exception as ex:
        errs.append(str(ex).splitlines()[0][:120])
    for ch in ("msedge", "chrome"):
        try:
            return pw.chromium.launch(channel=ch, **kw)
        except Exception as ex:
            errs.append(f"{ch}: {str(ex).splitlines()[0][:80]}")
    raise RuntimeError("Browser kholte parlam na (Chromium / Edge / Chrome kono ta pai ni). Fix: `python -m playwright install chromium`. " + " | ".join(errs[:2]))


def launch_persistent(pw, profile, **kw):
    try:
        return pw.chromium.launch_persistent_context(profile, **kw)
    except Exception:
        for ch in ("msedge", "chrome"):
            try:
                return pw.chromium.launch_persistent_context(profile, channel=ch, **kw)
            except Exception:
                pass
        raise
