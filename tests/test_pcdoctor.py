"""PC Doctor: checks find real problems, every fix asks first, admin fixes go through UAC, security is never turned off,
software comes only from official sources, and computer complaints are not mistaken for website fixes."""
import pytest
import re
from app import pcdoctor as P, agent, followup, agentcore, agenttools

WINGET = """Name                       Id                         Version     Match           Source
--------------------------------------------------------------------------------------------
VLC media player           VideoLAN.VLC               3.0.21                      winget
VLC                        XPDM1ZW6815MQM             Unknown                     msstore
VLC Plus Player            ImplexSoft.VLCPlusPlayer   1.2.0       Tag: vlc        winget
"""


class Ctx:
    def __init__(self, allow=True):
        self.allow, self.asked = allow, []

    def need(self, scope, target, why):
        self.asked.append((scope, target, why))
        return self.allow

    def ask_input(self, q, d=""):
        return "VideoLAN.VLC"


def test_parse_winget_table():
    rows = P.parse_winget_table(WINGET)
    assert [r["id"] for r in rows] == ["VideoLAN.VLC", "XPDM1ZW6815MQM", "ImplexSoft.VLCPlusPlayer"]
    assert rows[0]["name"] == "VLC media player" and rows[1]["source"] == "msstore"
    assert P.parse_winget_table("No package found matching input criteria.") == []


def test_parse_json_with_warnings():
    assert P.parse_json('WARNING: x\n{"a": 1}\nmore') == {"a": 1}
    assert P.parse_json("") is None


@pytest.mark.parametrize("text,want", [
    ("pc check", ("pc_check", "all")),
    ("computer check virus", ("pc_check", "virus")),
    ("pc fix flush_dns", ("pc_fix", "flush_dns")),
    ("install: vlc", ("pc_install", "vlc")),
    ("chrome install kore dao", ("pc_install", "chrome")),
    ("software update koro", ("pc_upgrade",)),
    ("npm install", None),
    ("plugin install kore dao", None),
])
def test_detect(text, want):
    assert P.detect(text) == want


def test_findings_map_to_fixes():
    r = {"system": {"info": {"ram_free_gb": 0.4, "cpu": 20, "uptime_h": 300}},
         "disk": [{"DeviceID": "C:", "free_gb": 3.0, "size_gb": 237.0}],
         "devices": [{"FriendlyName": "Realtek Audio", "Class": "MEDIA", "Status": "Error"}],
         "defender": {"RealTimeProtectionEnabled": False, "AntivirusEnabled": True, "AntivirusSignatureAge": 9, "QuickScanAge": 2},
         "threats": [{"threat": "Trojan:Win32/X", "ActionSuccess": False, "file": "C:\\x.exe"}],
         "firewall": [{"Name": "Public", "Enabled": "False"}],
         "network": {"ping": True, "dns": False},
         "sound": [{"Name": "Audiosrv", "Status": "Stopped"}]}
    found = P.problems(r)
    fixes = [f for _, _, f in found]
    assert found[0][0] == "critical"
    for f in ("clean_temp", "drivers", "defender_on", "defender_update", "defender_remove", "firewall_on", "flush_dns", "restart_audio"):
        assert f in fixes, f
    txt = P.render(r)
    assert txt.startswith("🔴") and "[[details]]" in txt and "pc fix" in txt
    assert P.render({}).startswith("✅")


def test_fixes_never_weaken_security():
    bad = ("DisableRealtimeMonitoring $true", "-Enabled False", "Clear-RecycleBin", "reg delete", "Remove-Item C:\\", "bcdedit",
           "Set-ExecutionPolicy Unrestricted", "format ", "del /s", "rm -rf /")
    for k, f in P.FIXES.items():
        for cmd in (f.get("win") or "", f.get("linux") or ""):
            for b in bad:
                assert b.lower() not in cmd.lower(), (k, b)
        assert f["what"]


def test_fix_asks_first_and_uses_uac_for_admin(monkeypatch):
    calls = []
    monkeypatch.setattr(P, "WIN", True)
    monkeypatch.setattr(P, "ps", lambda s, t=120: calls.append(("ps", s)) or (0, "ok"))
    monkeypatch.setattr(P, "elevated_ps", lambda s, t=1800: calls.append(("uac", s)) or (0, "Windows Resource Protection did not find any integrity violations."))
    assert P.fix(Ctx(allow=False), "sfc") == "DENIED" and not calls
    c = Ctx()
    out = P.fix(c, "sfc")
    assert out.startswith("✅") and len(calls) == 1 and calls[0][0] == "uac" and calls[0][1].endswith("sfc /scannow")
    assert "Checkpoint-Computer" in calls[0][1]                                 # restore point first
    assert c.asked[0][0] == "pc.fix" and "UAC" in c.asked[0][2]
    calls.clear()
    P.fix(Ctx(), "flush_dns")
    assert calls == [("ps", "ipconfig /flushdns")]                 # no admin needed → no UAC prompt
    assert "nai" in P.fix(Ctx(), "format_c")


def test_fix_reports_failure_honestly(monkeypatch):
    monkeypatch.setattr(P, "WIN", True)
    monkeypatch.setattr(P, "ps", lambda s, t=120: (1, "Access is denied."))
    assert P.fix(Ctx(), "defender_update").startswith("⚠️")


def test_install_official_only(monkeypatch):
    runs = []
    monkeypatch.setattr(P, "WIN", True)
    monkeypatch.setattr(P.shutil, "which", lambda n: "C:/winget.exe" if n == "winget" else None)

    def fake(argv, timeout=120, shell=False):
        runs.append(argv)
        if argv[1] == "search":
            return 0, WINGET
        return 0, "Successfully installed"
    monkeypatch.setattr(P, "_run", fake)
    r = P.install_software(Ctx(), "vlc")
    assert r.startswith("CHOOSE:") and "VideoLAN.VLC" in r                   # several matches → the user picks
    c = Ctx()
    r = P.install_software(c, "VLC media player")
    assert r.startswith("✅")
    inst = runs[-1]
    assert inst[:4] == ["winget", "install", "--id", "VideoLAN.VLC"] and "--exact" in inst and "--silent" in inst
    assert c.asked[0][0] == "pc.install"
    assert P.install_software(Ctx(), "x", "bad id; rm -rf") == "package id thik na"
    assert P.install_software(Ctx(allow=False), "vlc", "VideoLAN.VLC") == "DENIED"


def test_install_dispatch_asks_which(monkeypatch):
    monkeypatch.setattr(P, "WIN", True)
    monkeypatch.setattr(P.shutil, "which", lambda n: "winget")
    monkeypatch.setattr(P, "_run", lambda argv, timeout=120, shell=False: (0, WINGET) if argv[1] == "search" else (0, "Successfully installed"))
    assert P.dispatch(Ctx(), ("pc_install", "vlc")).startswith("✅")


def test_search_shortens_long_names(monkeypatch):
    seen = []
    monkeypatch.setattr(P, "_search_once", lambda n: seen.append(n) or ([{"name": "Zoom", "id": "Zoom.Zoom", "version": "", "source": "winget"}] if n == "zoom" else []))
    assert P.search_software("zoom installer niye")[0]["id"] == "Zoom.Zoom"
    assert seen == ["zoom installer niye", "zoom installer", "zoom"]


def test_linux_check_runs_here():
    r = P.check("disk")
    assert "disk" in r
    assert isinstance(P.render(r), str)


def test_routing(monkeypatch):
    for t in ("amar computer onek slow hoye geche", "awaz ashe na", "virus ache kina dekho", "driver problem hoise", "internet cholche na"):
        assert agent.detect(t)[0] == "agent", t
    assert agent.detect("pc check")[0] == "pc_check"
    assert agent.detect("install: vlc")[0] == "pc_install"
    monkeypatch.setattr(followup, "last", lambda ws, *a: {"path": "/tmp", "kind": "website"})
    assert followup.detect("awaz ashe na", 1) is None                         # the computer, not the last website
    assert followup.detect("button ashe na", 1) is not None


def test_agent_has_pc_tools(tmp_path, monkeypatch):
    c = Ctx()
    c.ws_id, c.log, c.event = 1, (lambda *a, **k: None), (lambda *a, **k: None)
    T = agenttools.registry(agentcore.Job(c, "x", str(tmp_path)))
    for n in ("pc_check", "pc_fix", "install_software", "uninstall_software"):
        assert n in T, n
    assert "sfc" in T["pc_fix"]["spec"]["description"] if "spec" in T["pc_fix"] else True
    monkeypatch.setattr(P, "fix", lambda ctx, f: "✅ " + f)
    assert T["pc_fix"]["fn"]({"fix_id": "flush_dns"}) == "✅ flush_dns"


def test_short_command_after_greeting_is_not_a_mood_reply():
    from app import persona
    import time
    persona.STATE[7] = {"ts": time.time()}
    assert persona.followup(7, "pc check") is None
    persona.STATE[7] = {"ts": time.time()}
    assert persona.followup(7, "bhalo achi") is not None


@pytest.fixture
def mem_db(monkeypatch, tmp_path):
    from app import db
    store = {}
    monkeypatch.setattr(db, "get_setting", lambda k, d=None: store.get(k, d))
    monkeypatch.setattr(db, "set_setting", lambda k, v: store.__setitem__(k, v))
    monkeypatch.setattr(db, "DATA", tmp_path)
    return store


def test_score_and_record_skip_empty(mem_db):
    assert P.score([]) == 100 and P.score([("critical", "x", ""), ("high", "y", "")]) == 55
    assert P.record({"system": {"info": None}, "disk": None}) is None          # nothing read → no fake 100
    pt = P.record({"disk": [{"DeviceID": "C:", "free_gb": 3.0, "size_gb": 237.0}]})
    assert pt["score"] == 85 and P.history()[-1]["score"] == 85


def test_watch_alerts_only_on_new(mem_db, monkeypatch):
    sent = []
    base = {"system": {"info": {"ram_free_gb": 6, "cpu": 10, "uptime_h": 5}}, "startup": [{"Name": "OneDrive"}]}
    monkeypatch.setattr(P, "check", lambda a="all": dict(base))
    P.watch(lambda t, b: sent.append((t, b)))
    assert not sent                                                              # first scan: healthy, startup list remembered
    base["defender"] = {"RealTimeProtectionEnabled": False, "AntivirusEnabled": True}
    base["startup"] = [{"Name": "OneDrive"}, {"Name": "WeirdMiner"}]
    P.watch(lambda t, b: sent.append((t, b)))
    assert len(sent) == 1 and "Defender" in sent[0][1] and "WeirdMiner" in sent[0][1] and "Health" in sent[0][0]
    P.watch(lambda t, b: sent.append((t, b)))
    assert len(sent) == 1                                                        # same problem again → no repeat alert


def test_tick_interval_and_off(mem_db, monkeypatch):
    ran = []
    monkeypatch.setattr(P, "watch", lambda n=None: ran.append(1))
    assert P.tick(None, now=100_000) is True
    import time as _t
    for _ in range(50):
        if ran:
            break
        _t.sleep(0.02)
    assert P.tick(None, now=100_000 + 3600) is False                            # within 6 h
    mem_db["pc_watch"] = "off"
    assert P.tick(None, now=100_000 + 7 * 3600) is False


def test_restore_point_before_risky_admin_fix(monkeypatch):
    sent = []
    monkeypatch.setattr(P, "WIN", True)
    monkeypatch.setattr(P, "elevated_ps", lambda s, t=1800: sent.append(s) or (0, "RP_OK: 2026-11-15 20:40\nDRV_BACKUP: C:\\Users\\n\\DreamOS-driver-backup\\x\nok"))
    out = P.fix(Ctx(), "drivers")
    assert "Checkpoint-Computer" in sent[0] and "Export-WindowsDriver" in sent[0] and sent[0].rstrip().endswith("Status")
    assert "pc undo" in out and "driver-er backup" in out
    sent.clear()
    monkeypatch.setattr(P, "elevated_ps", lambda s, t=1800: sent.append(s) or (0, "RP_NONE\nok"))
    assert "restore_on" in P.fix(Ctx(), "sfc")
    sent.clear()
    P.fix(Ctx(), "restart_audio")
    assert "Checkpoint-Computer" not in sent[0]                                  # small fixes don't wait for a restore point


def test_selftest_reports_each_check(mem_db, monkeypatch):
    monkeypatch.setattr(P, "WIN", True)
    monkeypatch.setattr(P, "ps", lambda c, t=120: (1, "Get-MpComputerStatus : not recognized") if "MpComputer" in c else (0, "5"))
    monkeypatch.setattr(P, "_run", lambda a, timeout=120, shell=False: (0, "v1.9"))
    monkeypatch.setattr(P, "check", lambda a="all": {"disk": [{"DeviceID": "C:", "free_gb": 100, "size_gb": 200}]})
    out = P.selftest()
    assert out.startswith("⚠️") and "Windows Defender" in out.split("[[details]]")[0] and "Health 100/100" in out
    assert (mem_db and (P.history()[-1]["score"] == 100))
    import json as _j
    from app import db
    assert len(_j.loads((db.DATA / "pcdoctor_selftest.json").read_text())["rows"]) == len(P.WIN_PROBES) + 1


def test_new_commands(mem_db):
    assert P.detect("pc doctor test") == ("pc_selftest",)
    assert P.detect("pc health") == ("pc_health",)
    assert P.detect("pc watch off") == ("pc_watch", False)
    assert P.detect("pc undo") == ("pc_undo",)
    assert "nai" in P.dispatch(Ctx(), ("pc_health",)) or "Ekhono" in P.dispatch(Ctx(), ("pc_health",))
    assert "bondho" in P.dispatch(Ctx(), ("pc_watch", False)) and mem_db["pc_watch"] == "off"


def test_deep_security_findings():
    r = {"hosts": {"count": 2, "entries": ["1.2.3.4 facebook.com", "5.6.7.8 bank.com"]},
         "proxy": {"enabled": True, "server": "1.2.3.4:8080"},
         "bad_startup": [{"Name": "x", "Command": "%temp%\\a.vbs"}]}
    found = P.problems(r)
    fixes = [f for _, _, f in found]
    assert found[0][0] == "critical"                       # suspicious startup is critical
    for f in ("hosts_clean", "proxy_off", "startup_apps"):
        assert f in fixes, f


def test_hardware_findings():
    r = {"battery": {"wear_pct": 42}, "smart": [{"disk": "SSD", "temp_c": 65, "wear_pct": 85}], "boot": {"boot_sec": 120}}
    txts = " ".join(t for _, t, _ in P.problems(r))
    assert "Battery 42%" in txts and "gorom" in txts and "khoye geche" in txts and "boot hote 120" in txts


def test_bsod_shows_code():
    r = {"bsod": [{"TimeCreated": "x", "code": "0xDEADBEEF"}, {"TimeCreated": "y", "code": "0xDEADBEEF"}]}
    t = [x for x in P.problems(r) if "blue screen" in x[1]][0]
    assert "0xDEADBEEF" in t[1] and t[2] == "sfc"


def test_new_security_fixes_are_safe_and_reversible():
    for k in ("startup_apps", "proxy_off", "hosts_clean"):
        f = P.FIXES[k]
        assert f["what"]
    # proxy_off only touches HKCU (no admin), hosts_clean backs up first and keeps localhost
    assert P.FIXES["proxy_off"]["admin"] is False
    assert "dreamos-bak" in P.FIXES["hosts_clean"]["win"] and P.FIXES["hosts_clean"].get("rp")
    # never disables Defender/firewall anywhere (re-checked for the new entries)
    for k in ("startup_apps", "proxy_off", "hosts_clean"):
        cmd = (P.FIXES[k].get("win") or "").lower()
        assert "disablerealtime" not in cmd and "-enabled false" not in cmd


@pytest.mark.parametrize("text,want", [
    ("apps backup", ("pc_apps_backup",)),
    ("apps restore: my.json", ("pc_apps_restore", "my.json")),
    ("apps restore ~/x.json", ("pc_apps_restore", "~/x.json")),
    ("new pc setup", ("pc_new_setup",)),
    ("notun pc setup", ("pc_new_setup",)),
    ("pc check hardware", ("pc_check", "hardware")),
    ("pc check deepsec", ("pc_check", "deepsec")),
])
def test_phase3_routing(text, want):
    assert P.detect(text) == want


def test_apps_backup_restore_official_only(monkeypatch, tmp_path):
    runs = []
    monkeypatch.setattr(P, "WIN", True)
    monkeypatch.setattr(P.shutil, "which", lambda n: "winget")
    monkeypatch.setattr(P, "_apps_dir", lambda: tmp_path)

    def fake(argv, timeout=120, shell=False):
        runs.append(argv)
        if argv[1] == "export":
            (tmp_path / "out.json").write_text('{"Sources":[{"Packages":[{"PackageIdentifier":"A"},{"PackageIdentifier":"B"}]}]}')
            # winget writes to the -o path
            import shutil as sh
            sh.copy(tmp_path / "out.json", argv[3])
            return 0, "Exported"
        return 0, "imported"
    monkeypatch.setattr(P, "_run", fake)
    out = P.apps_backup(Ctx())
    assert out.startswith("✅") and "2 ta app" in out and runs[0][:2] == ["winget", "export"]
    # restore needs the pc.install approval and uses winget import
    bk = next(tmp_path.glob("dreamos-apps-*.json"))
    c = Ctx()
    r = P.apps_restore(c, str(bk))
    assert r.startswith("✅") and runs[-1][:2] == ["winget", "import"] and c.asked[0][0] == "pc.install"
    assert P.apps_restore(Ctx(allow=False), str(bk)) == "DENIED"
    assert "pelam na" in P.apps_restore(Ctx(), str(tmp_path / "nope.json"))


def test_new_pc_setup_batch_asks_once(monkeypatch):
    monkeypatch.setattr(P, "WIN", True)
    monkeypatch.setattr(P.shutil, "which", lambda n: "winget")
    installs = []
    monkeypatch.setattr(P, "_run", lambda a, timeout=120, shell=False: installs.append(a[3]) or (0, "Successfully installed"))
    c = Ctx()
    out = P.new_pc_setup(c)
    assert out.startswith("✅") and len(installs) == len(P.ESSENTIALS) and c.asked.count(c.asked[0]) == 1
    assert all(re.fullmatch(r"[\w.+\-]+", pid) for _, pid in P.ESSENTIALS)   # real-looking winget ids
    assert P.new_pc_setup(Ctx(allow=False)) == "DENIED"


def test_speedtest_reports_and_handles_failure(monkeypatch):
    import io
    class Resp:
        def __init__(self, total): self.rem = total
        def read(self, n):
            if self.rem <= 0: return b""
            c = min(n, self.rem); self.rem -= c; return b"x" * c
        def __enter__(self): return self
        def __exit__(self, *a): return False
    monkeypatch.setattr(P, "_tcp_ok", lambda: True)
    import socket
    monkeypatch.setattr(socket, "create_connection", lambda *a, **k: type("S", (), {"close": lambda s: None})())
    import urllib.request
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: Resp(2_000_000))
    out = P.speedtest(2_000_000)
    assert "Mbps" in out and "latency" in out
    # failure path stays honest
    monkeypatch.setattr(urllib.request, "urlopen", lambda *a, **k: (_ for _ in ()).throw(OSError("no net")))
    assert "hoy ni" in P.speedtest(1000)


def test_crash_detail_needs_windows():
    assert "Windows" in P.crash_detail()


def test_crash_detail_uses_debugger_when_present(monkeypatch):
    monkeypatch.setattr(P, "WIN", True)
    monkeypatch.setattr(P, "ps_json", lambda *a, **k: [{"FullName": "C:\\Windows\\Minidump\\a.dmp", "when": "2026-11-15 10:00"}])
    monkeypatch.setattr(P, "check", lambda area="all": {"bsod": [{"code": "0xA"}]})
    monkeypatch.setattr(P, "_debugger", lambda: "cdb.exe")
    monkeypatch.setattr(P, "_run", lambda a, timeout=120, shell=False: (0, "... IMAGE_NAME:  nvlddmkm.sys ...\nFAILURE_BUCKET_ID: X"))
    out = P.crash_detail()
    assert "nvlddmkm.sys" in out and "0xA" in out
    # without a debugger: honest, points to installing the tools
    monkeypatch.setattr(P, "_debugger", lambda: None)
    assert "Debugging Tools" in P.crash_detail()
    # no dumps at all
    monkeypatch.setattr(P, "ps_json", lambda *a, **k: [])
    assert P.crash_detail().startswith("✅")


def test_error_fix_goal_is_official_and_safe():
    g = P.error_fix_goal("fix this", "0x80070002 update error")
    assert "official" in g.lower() and "pc_fix" in g and "Defender" in g and "unofficial" in g.lower()


@pytest.mark.parametrize("text,want", [
    ("pc speedtest", ("pc_speedtest",)),
    ("speed test", ("pc_speedtest",)),
    ("internet speed", ("pc_speedtest",)),
    ("pc crash", ("pc_crash",)),
    ("bsod", ("pc_crash",)),
    ("blue screen driver", ("pc_crash",)),
])
def test_phase4_routing(text, want):
    assert P.detect(text) == want
