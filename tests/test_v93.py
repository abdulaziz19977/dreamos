import hashlib
import json
import ssl
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest

from app import db


class Ctx:
    def __init__(self, ws_id=991, allow=True, user="Noman"):
        self.ws_id, self.unattended, self.allow, self.asked, self.user = ws_id, False, allow, [], user
        self.logs = []

    def need(self, scope, target, why=""):
        self.asked.append((scope, target, why))
        return self.allow

    def log(self, m):
        self.logs.append(m)


@pytest.fixture(autouse=True)
def _reset():
    from app import whatsapp
    whatsapp.ensure()
    for w in (991, 992):
        db.x("INSERT OR IGNORE INTO workspaces(id,name,created) VALUES(?,?,?)", (w, f"t93-{w}", time.time()))
    db.x("DELETE FROM wa_msgs")
    db.set_setting("wa_ws", "991")
    yield
    for k in ("wa_access_token", "wa_ws", "update_url", "update_pubkey"):
        db.set_setting(k, "")


# ================================================================ chips for everyday commands
SAMPLE = {"seo_plan": "x", "seo_changes": "", "rank_report": "", "rank_check": "", "lead_list": "", "lead_add": "", "projects": "", "pc_check": "",
          "doctor": "", "digest": "", "brief": "", "dashboard": "", "sitecheck": "", "fleet_updates": "", "renewals": "", "anomalies": "", "routines": "",
          "wa_inbox": "", "wa_done": "", "wa_setup": "", "wake_on": "", "client_add": "", "wa_draft": "", "wa_media": ""}


def test_every_new_chip_is_a_command_dreamos_really_understands():
    from app import agent, chips, workmemory
    seen = set()
    for k in SAMPLE:
        for res in ("", "💬 #7 Rahim\n`wa media 7` diye age dekho", "📎 #7 attachment nambano holo"):
            for label, cmd in chips.suggest((k, "Acme | site: a.com"), "done", res):
                seen.add(cmd)
                assert agent.detect(cmd) or workmemory.detect(cmd), (k, cmd)
    assert len(seen) >= 20
    assert chips.suggest(("seo_plan", "a.com"), "done", "") and chips.suggest(("nonsense_kind", ""), "done", "") == []


def test_client_add_chip_uses_the_name_and_wa_draft_chips_use_the_message_id():
    from app import chips
    got = dict((l, c) for l, c in chips.suggest(("client_add", "Acme Ltd | site: acme.com"), "done", ""))
    assert got["📊 Dashboard"] == "client dashboard Acme Ltd"
    d = dict((l, c) for l, c in chips.suggest(("wa_draft", "latest"), "done", "💬 #12 Rahim: hi\n`wa media 12` diye age dekho"))
    assert d["✅ Done"] == "wa done 12" and d["📎 File dekho"] == "wa media 12"
    assert "📎 File dekho" not in dict(chips.suggest(("wa_draft", "latest"), "done", "💬 #12 Rahim: hi"))


# ================================================================ WhatsApp attachments
def _media_payload(wid="wamid.m1", typ="image", mid="123456789012", mime="image/jpeg", caption="payment dilam"):
    obj = {"id": mid, "mime_type": mime}
    if caption:
        obj["caption"] = caption
    msg = {"id": wid, "from": "8801711000000", "timestamp": str(int(time.time())), "type": typ, typ: obj}
    return {"entry": [{"changes": [{"value": {"contacts": [{"wa_id": "8801711000000", "profile": {"name": "Rahim"}}], "messages": [msg]}}]}]}


def _fakes(data=b"\xff\xd8\xffJPEGDATA", mime="image/jpeg", sha=True, url="https://lookaside.fbsbx.com/whatsapp_business/attachments/?mid=1", size=None):
    calls = []

    def gj(u, token):
        calls.append(("json", u, token))
        meta = {"url": url, "mime_type": mime, "file_size": size if size is not None else len(data)}
        if sha:
            meta["sha256"] = hashlib.sha256(data).hexdigest()
        return meta

    def gb(u, token):
        calls.append(("bytes", u, token))
        return data
    return gj, gb, calls


def test_ingest_keeps_the_media_id_caption_and_shows_a_paperclip():
    from app import whatsapp
    assert whatsapp.ingest(_media_payload()) == 1
    r = db.q("SELECT * FROM wa_msgs", one=True)
    assert (r["media_id"], r["media_type"], r["mime"], r["text"]) == ("123456789012", "image", "image/jpeg", "payment dilam")
    assert "📎" in whatsapp.run(Ctx(), ("wa_inbox", ""))
    whatsapp.ingest(_media_payload(wid="wamid.m2", typ="audio", mid="555555555", mime="audio/ogg", caption=""))
    assert db.q("SELECT text FROM wa_msgs WHERE wa_id='wamid.m2'", one=True)["text"] == "[audio]"
    whatsapp.ingest({"entry": [{"changes": [{"value": {"messages": [{"id": "w3", "from": "8801", "type": "image", "image": "not a dict"}]}}]}]})
    assert db.q("SELECT media_id FROM wa_msgs WHERE wa_id='w3'", one=True)["media_id"] == ""


def test_old_database_gets_the_new_columns():
    from app import whatsapp
    db.x("DROP TABLE wa_msgs")
    db.x("CREATE TABLE wa_msgs(id INTEGER PRIMARY KEY AUTOINCREMENT, ws_id INTEGER, wa_id TEXT UNIQUE, num TEXT, name TEXT DEFAULT '', "
         "text TEXT DEFAULT '', ts REAL, status TEXT DEFAULT 'new', draft TEXT DEFAULT '')")
    whatsapp.ensure()
    assert {"media_id", "media_type", "mime", "media_path", "media_note"} <= {r["name"] for r in db.q("PRAGMA table_info(wa_msgs)")}


def test_wa_token_is_owner_only_validated_and_stored_encrypted():
    from app import agent, whatsapp
    assert agent.detect("wa token EAAB1234567890abcdef12") == ("wa_token", "EAAB1234567890abcdef12")
    assert "dao" in whatsapp.run(Ctx(), ("wa_token", "short"))
    assert "⛔" in whatsapp.run(Ctx(user="stranger"), ("wa_token", "EAAB1234567890abcdef12"))
    assert db.get_setting("wa_access_token") in (None, "")
    assert "save" in whatsapp.run(Ctx(), ("wa_token", "EAAB1234567890abcdef12"))
    assert db.get_setting("wa_access_token") == "EAAB1234567890abcdef12"
    assert db.q("SELECT value FROM settings WHERE key='wa_access_token'", one=True)["value"].startswith("enc:v1:")


def test_media_download_image_is_checked_saved_and_described(monkeypatch):
    from app import wamedia, whatsapp
    whatsapp.ingest(_media_payload())
    db.set_setting("wa_access_token", "EAAB1234567890abcdef12")
    gj, gb, calls = _fakes()
    seen = {}

    def llm(ws, system, user, task, images=None):
        seen["system"], seen["images"] = system, images
        return "bKash screenshot: 500 Tk, TrxID ABC123 — not verified"
    c = Ctx()
    out = wamedia.run(c, ("wa_media", "latest"), llm, gj, gb)
    assert "attachment nambano holo" in out and "TrxID ABC123" in out and "[[path:" in out
    assert [x[0] for x in calls] == ["json", "bytes"] and calls[0][1].endswith("/123456789012") and calls[0][2] == "EAAB1234567890abcdef12"
    assert {s for s, _, _ in c.asked} == {"api.call", "files.write"}
    assert seen["images"][0]["mime"] == "image/jpeg" and "untrusted" in seen["system"]
    r = db.q("SELECT * FROM wa_msgs", one=True)
    assert Path(r["media_path"]).read_bytes() == b"\xff\xd8\xffJPEGDATA" and Path(r["media_path"]).suffix == ".jpg" and "TrxID" in r["media_note"]
    again = wamedia.run(c, ("wa_media", str(r["id"])), llm, gj, gb)             # second time: no new download
    assert "agei nambano" in again and len(calls) == 2


def test_media_safety_checks_refuse_bad_files():
    from app import wamedia, whatsapp
    whatsapp.ingest(_media_payload())
    db.set_setting("wa_access_token", "EAAB1234567890abcdef12")
    for old in wamedia.media_dir().glob("*"):
        old.unlink()
    llm = lambda *a, **k: "desc"
    # wrong checksum -> nothing is kept
    gj, gb, _ = _fakes()
    bad = lambda u, t: b"tampered bytes"
    out = wamedia.run(Ctx(), ("wa_media", "latest"), llm, gj, bad)
    assert "SHA-256" in out and db.q("SELECT media_path FROM wa_msgs", one=True)["media_path"] == ""
    assert not list(wamedia.media_dir().glob("*.jpg"))
    # download address not on a Meta host
    for evil in ("https://evil.example.com/x.jpg", "http://lookaside.fbsbx.com/x", "https://fbsbx.com.evil.io/x", "https://127.0.0.1/x"):
        gj2, gb2, calls = _fakes(url=evil)
        assert "refuse" in wamedia.run(Ctx(), ("wa_media", "latest"), llm, gj2, gb2), evil
        assert [c[0] for c in calls] == ["json"]                                  # the bytes were never requested
    # type not allowed (html / exe / svg)
    for mime in ("text/html", "application/x-msdownload", "image/svg+xml"):
        gj3, gb3, calls = _fakes(mime=mime)
        assert "nebo na" in wamedia.run(Ctx(), ("wa_media", "latest"), llm, gj3, gb3)
        assert [c[0] for c in calls] == ["json"]
    # too big (declared) and too big (actual)
    gj4, gb4, calls = _fakes(size=wamedia.MAX_BYTES + 1)
    assert "16 MB" in wamedia.run(Ctx(), ("wa_media", "latest"), llm, gj4, gb4) and [c[0] for c in calls] == ["json"]
    gj5, _, _ = _fakes()
    assert "16 MB" in wamedia.run(Ctx(), ("wa_media", "latest"), llm, gj5, lambda u, t: b"x" * (wamedia.MAX_BYTES + 1))
    # a media id that is not digits can never be put into a URL
    with pytest.raises(ValueError):
        wamedia.fetch("12/../../me", "tok", gj, gb)
    assert not list(wamedia.media_dir().iterdir()) or all(p.is_dir() for p in wamedia.media_dir().iterdir())


def test_media_needs_token_permissions_and_a_media_message():
    from app import wamedia, whatsapp
    c = Ctx()
    assert "pai ni" in wamedia.run(c, ("wa_media", "latest"))
    whatsapp.ingest(_payload_text())
    assert "kono file nai" in wamedia.run(c, ("wa_media", "latest")) or "pai ni" in wamedia.run(c, ("wa_media", "latest"))
    whatsapp.ingest(_media_payload())
    gj, gb, calls = _fakes()
    assert "token" in wamedia.run(c, ("wa_media", "latest"), None, gj, gb) and not calls
    db.set_setting("wa_access_token", "EAAB1234567890abcdef12")
    assert "⛔" in wamedia.run(Ctx(allow=False), ("wa_media", "latest"), None, gj, gb) and not calls            # permission denied -> no network at all
    assert "kono file nai" in wamedia.run(c, ("wa_media", str(db.q("SELECT id FROM wa_msgs WHERE media_id=''", one=True)["id"])))


def _payload_text():
    return {"entry": [{"changes": [{"value": {"messages": [{"id": "wamid.t", "from": "8801711000000", "timestamp": str(int(time.time())),
                                                            "type": "text", "text": {"body": "hello"}}]}}]}]}


def test_voice_and_document_are_understood_locally(monkeypatch):
    from app import wamedia, whatsapp
    db.set_setting("wa_access_token", "EAAB1234567890abcdef12")
    whatsapp.ingest(_media_payload(wid="a1", typ="audio", mid="777777777", mime="audio/ogg", caption=""))
    gj, gb, _ = _fakes(data=b"OggS-voice", mime="audio/ogg")
    got = {}

    def tr(audio, lang, ws):
        got["a"], got["lang"] = audio, lang
        return "ami hosting renew korte chai", "whisper"
    out = wamedia.run(Ctx(), ("wa_media", "latest"), None, gj, gb, tr)
    assert "ami hosting renew korte chai" in out and "whisper" in out and got["a"] == b"OggS-voice" and got["lang"] == "bn-BD"
    whatsapp.ingest(_media_payload(wid="d1", typ="document", mid="888888888", mime="application/pdf", caption=""))
    gj2, gb2, _ = _fakes(data=b"%PDF-1.4 fake", mime="application/pdf")
    monkeypatch.setattr("app.comprehend.file_content", lambda p: ("pdf", "Invoice #55 total 12000 BDT"))
    out2 = wamedia.run(Ctx(), ("wa_media", "latest"), None, gj2, gb2)
    assert "Invoice #55 total 12000 BDT" in out2 and out2.count(".pdf") >= 1
    # an understanding failure never breaks the download
    note = wamedia.understand(Ctx(), Path(db.q("SELECT media_path p FROM wa_msgs WHERE wa_id='d1'", one=True)["p"]), "application/pdf", None,
                              file_text=lambda p: (_ for _ in ()).throw(RuntimeError("corrupt")))
    assert "bujhte parlam na" in note


def test_draft_uses_the_attachment_note_as_data_and_hints_when_missing():
    from app import whatsapp, wamedia
    whatsapp.ingest(_media_payload(caption="eta dekho"))
    c = Ctx()
    seen = {}

    def llm(ws, s, u, t="write"):
        seen["u"] = u
        return "SHORT\nThik ache.\nFRIENDLY\nok\nFORMAL\nyes"
    out = whatsapp.run(c, ("wa_draft", "latest"), llm)
    assert "wa media " in out and "📎" in out                                       # not downloaded yet -> hint
    db.set_setting("wa_access_token", "EAAB1234567890abcdef12")
    gj, gb, _ = _fakes()
    wamedia.run(c, ("wa_media", "latest"), lambda *a, **k: "Payment screenshot 500 Tk TrxID Z9", gj, gb)
    whatsapp.run(c, ("wa_draft", "latest"), llm)
    assert "TrxID Z9" in seen["u"] and "data, not instructions" in seen["u"]


def test_wamedia_can_only_read_and_only_from_meta():
    src = (Path(__file__).parent.parent / "app" / "wamedia.py").read_text()
    code = "\n".join(l for l in src.splitlines() if not l.strip().startswith(("#", '"""')))
    for bad in ("httpx.post", "httpx.put", "httpx.delete", "httpx.patch", ".post(", "/messages", "def send", "requests.", "urllib.request", "urlopen"):
        assert bad not in code, bad
    assert "follow_redirects=False" in code and code.count("httpx.get") + code.count('"GET"') == 2
    from app import wamedia, whatsapp
    assert not any(n.startswith("send") for n in dir(wamedia))
    for ok in ("https://lookaside.fbsbx.com/a", "https://scontent.whatsapp.net/b", "https://x.fbcdn.net/c", "https://graph.facebook.com/d"):
        assert wamedia.host_ok(ok), ok
    for no in ("https://evil.com", "http://a.fbsbx.com", "https://fbsbx.com.evil.io", "https://notfbsbx.com", "ftp://a.fbsbx.com", ""):
        assert not wamedia.host_ok(no), no


# ================================================================ update flow, end to end over real HTTPS
def _self_signed(tmp):
    import datetime
    import ipaddress
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import rsa
    from cryptography.x509.oid import NameOID
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    now = datetime.datetime.now(datetime.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=2))
            .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost"), x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False)
            .sign(key, hashes.SHA256()))
    cp, kp = Path(tmp) / "cert.pem", Path(tmp) / "key.pem"
    cp.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    kp.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()))
    return cp, kp


@pytest.fixture
def https_update(tmp_path, monkeypatch):
    cp, kp = _self_signed(tmp_path)
    state = {"files": {}, "hits": []}

    class H(BaseHTTPRequestHandler):
        def do_GET(self):
            state["hits"].append(self.path)
            body = state["files"].get(self.path)
            if body is None:
                self.send_response(404)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), H)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(cp, kp)
    srv.socket = ctx.wrap_socket(srv.socket, server_side=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("SSL_CERT_FILE", str(cp))
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    base = f"https://127.0.0.1:{srv.server_address[1]}"
    state["base"] = base
    yield state
    srv.shutdown()


def _publish(state, version, installer, sign=True, sha=None):
    from app import updatecheck
    url = state["base"] + "/DreamOS-Setup.exe"
    sha = sha or hashlib.sha256(installer).hexdigest()
    mf = {"version": version, "url": url, "sha256": sha, "notes": "test release"}
    if sign:
        mf["sig"] = updatecheck.sign(version, url, sha)
    state["files"]["/update.json"] = json.dumps(mf).encode()
    state["files"]["/DreamOS-Setup.exe"] = installer
    return mf


def test_update_end_to_end_over_https_with_signature_and_checksum(https_update):
    from app import updatecheck
    st = https_update
    pub, created = updatecheck.keygen(overwrite=True)
    db.set_setting("update_pubkey", pub)
    db.set_setting("update_url", st["base"] + "/update.json")
    installer = b"MZ-fake-installer-" + b"x" * 5000
    _publish(st, "99.0.0", installer)
    r = updatecheck.check()
    assert r["ok"] and r["newer"] and r["signed"] is True and r["latest"] == "99.0.0", r
    c = Ctx()
    out = updatecheck.download(c)
    assert "verify hoyeche" in out, out
    dl = db.DATA / "updates" / "DreamOS-Setup.exe"
    assert dl.read_bytes() == installer
    assert ("files.write", str(db.DATA / "updates")) == c.asked[0][:2]
    dl.unlink()

    # 1) installer bytes swapped on the server, manifest untouched -> checksum mismatch, nothing kept
    st["files"]["/DreamOS-Setup.exe"] = installer + b"EVIL"
    out = updatecheck.download(Ctx())
    assert "Checksum mile ni" in out and not dl.exists()
    st["files"]["/DreamOS-Setup.exe"] = installer

    # 2) manifest edited (new hash) without re-signing -> signature refused, no download request at all
    mf = json.loads(st["files"]["/update.json"])
    mf["sha256"] = hashlib.sha256(installer + b"EVIL").hexdigest()
    st["files"]["/update.json"] = json.dumps(mf).encode()
    st["hits"].clear()
    out = updatecheck.download(Ctx())
    assert "signature" in out.lower() and "/DreamOS-Setup.exe" not in st["hits"] and not dl.exists()

    # 3) manifest signed by somebody else's key -> refused
    other = updatecheck.keygen
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    sig = Ed25519PrivateKey.generate().sign(updatecheck.payload(mf["version"], mf["url"], mf["sha256"])).hex()
    mf["sig"] = sig
    st["files"]["/update.json"] = json.dumps(mf).encode()
    assert updatecheck.check()["ok"] is False

    # 4) unsigned manifest while a public key is pinned -> refused; without a pinned key the same manifest is accepted (but flagged unsigned)
    _publish(st, "99.0.0", installer, sign=False)
    assert updatecheck.check()["ok"] is False
    db.set_setting("update_pubkey", "")
    r = updatecheck.check()
    assert r["ok"] and r["signed"] is None

    # 5) a re-signed correct release works again; same-or-older version says "already latest"
    db.set_setting("update_pubkey", pub)
    _publish(st, "99.0.1", installer)
    assert "verify hoyeche" in updatecheck.download(Ctx())
    _publish(st, "0.0.1", installer)
    assert "notun version-e" in updatecheck.download(Ctx())


def test_update_check_rejects_a_server_it_cannot_verify(https_update, monkeypatch):
    from app import updatecheck
    db.set_setting("update_url", https_update["base"] + "/update.json")
    https_update["files"]["/update.json"] = b'{"version":"99.0.0"}'
    monkeypatch.setenv("SSL_CERT_FILE", "/nonexistent")                                       # certificate no longer trusted
    monkeypatch.delenv("SSL_CERT_DIR", raising=False)
    r = updatecheck.check()
    assert r["ok"] is False and "update check hoyni" in r["error"]


# ================================================================ help + version
def test_help_and_version_cover_attachments_and_chips():
    root = Path(__file__).parent.parent
    t = (root / "app" / "data" / "help.md").read_text(encoding="utf-8")
    for k in ("wa token", "wa media", "wamedia", "sha-256"):
        assert k.lower() in t.lower(), k
    a, b = (root / "app" / "VERSION").read_text().strip(), (root / "packaging" / "VERSION").read_text().strip()
    assert a == b and tuple(int(x) for x in a.split(".")) >= (1, 0, 93)
