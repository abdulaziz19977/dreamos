import base64
import datetime as dt
import hashlib
import hmac
import http.server
import json
import struct
import threading
import time
from pathlib import Path

import pytest

from app import db

WS = 1011


@pytest.fixture(autouse=True)
def _reset():
    db.x("INSERT OR IGNORE INTO workspaces(id,name,created) VALUES(?,?,?)", (WS, "t101", time.time()))
    from app import timetrack, messenger, webpush, market
    timetrack.ensure(); messenger.ensure(); webpush.ensure(); market.ensure()
    db.x("DELETE FROM time_entries WHERE ws_id=?", (WS,))
    db.x("DELETE FROM fb_msgs"); db.x("DELETE FROM push_subs"); db.x("DELETE FROM pagewatch WHERE ws_id=?", (WS,))
    for k in ("fb_app_secret", "wa_app_secret", "fb_ws", "nojor_last_tick", f"gbp_loc_{WS}", f"gbp_cache_{WS}"):
        db.x("DELETE FROM settings WHERE key=?", (k,))
    yield


class Ctx:
    def __init__(self, allow=True, unattended=False):
        self.ws_id, self.unattended, self.allow, self.asked, self.user = WS, unattended, allow, [], "Noman"

    def need(self, scope, target, why=""):
        self.asked.append((scope, target, why))
        return self.allow

    def log(self, m):
        pass


# ------------------------------------------------------------------ time tracking
def test_timer_flow_report_and_invoice():
    from app import timetrack as t
    t0 = time.time() - 7200
    assert "cholche" in t.run(WS, "t_start", "EcomSuite: checkout fix", now=t0)
    assert "30m" in t.run(WS, "t_status", "", now=t0 + 1800)
    out = t.run(WS, "t_start", "DreamSchool", now=t0 + 3600)                 # starting another stops the first
    assert "EcomSuite thamlo (1h 00m)" in out
    assert "DreamSchool: 30m" in t.run(WS, "t_stop", "", now=t0 + 5400)
    assert "cholche na" in t.run(WS, "t_stop", "")
    assert "log holo" in t.run(WS, "add", "2h30m EcomSuite: api kaj")
    assert "Format" in t.run(WS, "add", "abc EcomSuite")
    rep = t.run(WS, "report", "all")
    assert "mot 4h 00m" in rep and "EcomSuite: 3h 30m (88%)" in rep and "DreamSchool: 30m" in rep
    assert "EcomSuite" in t.run(WS, "report", "all ecomsuite") and "DreamSchool" not in t.run(WS, "report", "all ecomsuite")
    inv = t.run(WS, "invoice", "EcomSuite rate 1500")
    assert "5,250 taka" in inv and "DRAFT" in inv
    assert "bill-na-howa kono time nai" in t.run(WS, "invoice", "EcomSuite rate 1500")     # not billed twice
    assert "billed" in t.run(WS, "list", "EcomSuite")


def test_timer_caps_runaway_and_parsing():
    from app import timetrack as t
    t.run(WS, "t_start", "X", now=1000.0)
    out = t.run(WS, "t_stop", "", now=1000.0 + 20 * 3600)
    assert "12h 00m" in out and "12 ghontar beshi" in out
    assert (t.parse_dur("2h30m"), t.parse_dur("90m"), t.parse_dur("1.5h"), t.parse_dur("abc"), t.parse_dur("")) == (9000, 5400, 5400, 0, 0)
    t.run(WS, "t_start", "Y")
    assert "batil" in t.run(WS, "t_cancel", "") and t.running(WS) is None
    assert t.detect("time is money") is None and t.detect("timer stop")[1] == "t_stop"
    assert "yesterday" not in t.run(WS, "add", "1h Z: note yesterday") and db.q("SELECT client FROM time_entries WHERE ws_id=? ORDER BY id DESC LIMIT 1", (WS,), one=True)["client"] == "Z"


# ------------------------------------------------------------------ load test (a real local server)
class H(http.server.BaseHTTPRequestHandler):
    hits = 0

    def do_GET(self):
        H.hits += 1
        code = 500 if self.path.startswith("/bad") else 200
        body = b"<html>ok</html>"
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture
def server():
    s = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    H.hits = 0
    yield f"http://127.0.0.1:{s.server_address[1]}"
    s.shutdown()


def test_loadtest_real_run_permission_and_caps(server):
    from app import loadtest as l
    c = Ctx(allow=False)
    assert "Permission" in l.run(c, server + "/", 5, 2) and H.hits == 0 and c.asked[0][0] == "site.loadtest"
    assert "Background" in l.run(Ctx(unattended=True), server + "/", 5, 2)
    out = l.run(Ctx(), server + "/", 5, 2)
    assert "🟢" in out and "0 fail" in out and H.hits > 10
    assert l.run(Ctx(), "last", 0, 0) == out
    out = l.run(Ctx(), server + "/bad", 5, 5)
    assert "🔴" in out and "nijei thamiye" in out and "500×" in out                      # aborts instead of hammering a failing site
    assert l.detect("loadtest https://a.com users 500 seconds 900") == ("loadtest", "https://a.com", 500, 900)
    c = Ctx(allow=False)
    l.run(c, "https://a.com", 500, 900)
    assert "50 visitor" in c.asked[0][2] and "30 second" in c.asked[0][2]                # hard caps shown and applied
    assert "URL thik na" in l.run(Ctx(), "file:///etc/passwd x", 1, 2) or "URL thik na" in l.run(Ctx(), "https://a b", 1, 2)
    from app import perms
    assert "site.loadtest" in perms.ALWAYS_ASK


# ------------------------------------------------------------------ OCR (real tesseract when installed)
def test_ocr_real_image(tmp_path):
    from app import ocr
    if not ocr.engine():
        assert "install" in ocr.run(Ctx(), "status").lower()
        return
    from PIL import Image, ImageDraw, ImageFont
    img = Image.new("RGB", (900, 200), "white")
    d = ImageDraw.Draw(img)
    try:
        font = ImageFont.truetype("DejaVuSans.ttf", 48)
    except Exception:
        font = ImageFont.load_default(size=48)
    d.text((30, 60), "Invoice 4521 Total 1500 Taka", fill="black", font=font)
    p = tmp_path / "scan.png"
    img.save(p)
    c = Ctx()
    out = ocr.run(c, str(p), "eng")
    assert "4521" in out and "1500" in out and "AI-te jay ni" in out and c.asked[0][0] == "files.read"
    assert "Permission" in ocr.run(Ctx(allow=False), str(p))
    assert "install nai" in ocr.run(Ctx(), str(p), "zzz")
    assert "File nai" in ocr.run(Ctx(), str(tmp_path / "no.png"))
    (tmp_path / "a.txt").write_text("x")
    assert "Shudhu chobi" in ocr.run(Ctx(), str(tmp_path / "a.txt"))
    assert ocr.detect("ocr C:\\x\\a.png lang ben+eng") == ("ocr", "C:\\x\\a.png", "ben+eng") and ocr.detect("ocr status") == ("ocr", "status", "")


# ------------------------------------------------------------------ Messenger inbox
def fb_payload(text="Price koto?", mid="m_1", echo=False):
    m = {"mid": mid, "text": text}
    if echo:
        m["is_echo"] = True
    return {"object": "page", "entry": [{"id": "111", "messaging": [{"sender": {"id": "9876543210"}, "timestamp": int(time.time() * 1000), "message": m}]}]}


def test_messenger_signature_ingest_and_draft():
    from starlette.testclient import TestClient
    from app import main, messenger as m
    cl = TestClient(main.app, client=("203.0.113.4", 1))
    body = json.dumps(fb_payload()).encode()
    assert cl.post("/fb/webhook", content=body).status_code == 403                       # no secret set -> everything refused
    db.set_setting("fb_app_secret", "appsecret1234567890")
    sig = "sha256=" + hmac.new(b"appsecret1234567890", body, hashlib.sha256).hexdigest()
    assert cl.post("/fb/webhook", content=body, headers={"x-hub-signature-256": "sha256=" + "0" * 64}).status_code == 403
    r = cl.post("/fb/webhook", content=body, headers={"x-hub-signature-256": sig})
    assert r.status_code == 200 and r.json()["new"] == 1
    assert cl.post("/fb/webhook", content=body, headers={"x-hub-signature-256": sig}).json()["new"] == 0      # duplicate mid
    assert m.ingest(fb_payload(mid="m_2", echo=True)) == 0 and m.ingest({"object": "instagram"}) == 0
    assert cl.get("/fb/webhook", params={"hub.mode": "subscribe", "hub.verify_token": "x", "hub.challenge": "c"}).status_code == 403
    tok = m.verify_token()
    assert cl.get("/fb/webhook", params={"hub.mode": "subscribe", "hub.verify_token": tok, "hub.challenge": "c42"}).text == "c42"
    db.set_setting("fb_ws", str(WS))
    m.ingest(fb_payload("Delivery charge koto?", "m_3"))
    inbox = m.run(Ctx(), "inbox", "")
    assert "…3210" in inbox and "Delivery charge" in inbox
    seen = []
    out = m.run(Ctx(), "draft", "latest", lambda ws, s, u, k: seen.append(u) or "Dhonnobad! [fill: delivery charge]")
    assert "Delivery charge koto?" in out and "Page inbox kholo" in out and seen and "Delivery charge koto?" in seen[0]
    assert "done" in m.run(Ctx(), "done", "latest") and not hasattr(m, "send")


# ------------------------------------------------------------------ Google reviews
class FakeG:
    def __init__(self, status=200):
        self.calls, self.status = [], status

    def __call__(self, ctx, method, url, **kw):
        self.calls.append((method, url, kw))
        if self.status != 200:
            return self.status, {"error": {"message": "quota"}}
        if url.endswith("/accounts"):
            return 200, {"accounts": [{"name": "accounts/1"}]}
        if url.endswith("/locations"):
            return 200, {"locations": [{"name": "locations/9", "title": "DreamLance IT"}]}
        if url.endswith("/reviews"):
            return 200, {"reviews": [{"reviewId": "r1", "name": "accounts/1/locations/9/reviews/r1", "reviewer": {"displayName": "Rahim"}, "starRating": "ONE", "comment": "Kharap service", "updateTime": "2026-11-19T10:00:00Z"},
                                     {"reviewId": "r2", "name": "accounts/1/locations/9/reviews/r2", "reviewer": {"displayName": "Karim"}, "starRating": "FIVE", "comment": "Darun", "updateTime": "2026-11-18T10:00:00Z", "reviewReply": {"comment": "ty"}}]}
        return 200, {}


def test_reviews_list_draft_reply(monkeypatch):
    from app import reviews as r, oauth
    monkeypatch.setattr(oauth, "connected", lambda *a, **k: True)
    g = FakeG()
    monkeypatch.setattr(r, "_api", g)
    out = r.run(Ctx(), "list", "", "")
    assert "DreamLance IT" in out and "★☆☆☆☆ Rahim" in out and "uttor baki 1" in out and "review draft 1" in out
    out = r.run(Ctx(), "draft", "1", "", lambda s, u: "Dukkhito, amader shathe jogajog korun.")
    assert "Kom rating" in out and "Dukkhito" in out
    c = Ctx(allow=False)
    assert "Permission" in r.run(c, "reply", "1", "Dukkhito bhai") and c.asked[0][0] == "message.send" and "Dukkhito bhai" in c.asked[0][2]
    assert not [x for x in g.calls if x[0] == "PUT"]
    assert "Background" in r.run(Ctx(unattended=True), "reply", "1", "x y z")
    assert "secret" in r.run(Ctx(), "reply", "1", "key AIza" + "Q" * 35)
    assert "post holo" in r.run(Ctx(), "reply", "1", "Dukkhito bhai")
    put = [x for x in g.calls if x[0] == "PUT"][0]
    assert put[1].endswith("/reviews/r1/reply") and put[2]["json"] == {"comment": "Dukkhito bhai"}
    assert "Age `reviews`" in r.run(Ctx(), "draft", "9", "", lambda s, u: "")


def test_reviews_api_not_approved_and_not_connected(monkeypatch):
    from app import reviews as r, oauth
    monkeypatch.setattr(oauth, "connected", lambda *a, **k: False)
    assert "business" in r.run(Ctx(), "list", "", "")
    monkeypatch.setattr(oauth, "connected", lambda *a, **k: True)
    monkeypatch.setattr(r, "_api", FakeG(403))
    assert "APPROVED" in r.run(Ctx(), "list", "", "")
    assert r.detect("review this code please") is None and r.detect("review reply 2: ok") == ("reviews", "reply", "2", "ok")


# ------------------------------------------------------------------ web push (real crypto: we decrypt like a browser would)
def _device():
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    priv = ec.generate_private_key(ec.SECP256R1())
    pub = priv.public_key().public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
    return priv, pub, b"0123456789abcdef"


def _decrypt(body, priv, pub_raw, auth):
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    from app import webpush as w
    salt, (rs, idlen) = body[:16], struct.unpack(">IB", body[16:21])
    as_pub = body[21:21 + idlen]
    shared = priv.exchange(ec.ECDH(), ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), as_pub))
    ikm = w._hkdf(auth, shared, b"WebPush: info\x00" + pub_raw + as_pub, 32)
    cek, nonce = w._hkdf(salt, ikm, b"Content-Encoding: aes128gcm\x00", 16), w._hkdf(salt, ikm, b"Content-Encoding: nonce\x00", 12)
    pt = AESGCM(cek).decrypt(nonce, body[21 + idlen:], None)
    return pt.rstrip(b"\x00")[:-1]


def test_webpush_encrypts_for_the_device_and_signs_vapid(monkeypatch):
    from app import webpush as w
    priv, pub, auth = _device()
    sub = {"endpoint": "https://fcm.googleapis.com/fcm/send/abc123", "keys": {"p256dh": w.b64u(pub), "auth": w.b64u(auth)}}
    assert w.subscribe(sub, "Noman", "Chrome Android") is True
    assert w.subscribe({"endpoint": "https://evil.example/x", "keys": sub["keys"]}) is False        # only real push services
    assert w.subscribe({"endpoint": sub["endpoint"], "keys": {"p256dh": "AAAA", "auth": "AAAA"}}) is False
    sent = []
    monkeypatch.setattr(w, "_post", lambda url, headers, body: sent.append((url, headers, body)) or 201)
    assert w.send("DreamOS", "Notun order #55 — ১২০০ taka") == (1, 0)
    url, h, body = sent[0]
    assert json.loads(_decrypt(body, priv, pub, auth)) == {"title": "DreamOS", "body": "Notun order #55 — ১২০০ taka"}
    assert b"Notun order" not in body and h["Content-Encoding"] == "aes128gcm"
    # VAPID JWT verifies with the advertised public key and names the right audience
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature
    t, k = h["Authorization"][len("vapid t="):].split(", k=")
    hd, bd, sg = t.split(".")
    raw = w.unb64u(sg)
    ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), w.unb64u(k)).verify(encode_dss_signature(int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")), f"{hd}.{bd}".encode(), ec.ECDSA(hashes.SHA256()))
    assert json.loads(w.unb64u(bd))["aud"] == "https://fcm.googleapis.com" and k == w.public_key()
    assert "PRIVATE KEY" not in db.get_setting("vapid_priv_enc", "")
    monkeypatch.setattr(w, "_post", lambda *a: 410)
    assert w.send("x", "y") == (0, 1) and "Kono device" in w.run(Ctx(), "status")                    # expired device removed


def test_push_endpoints_and_notify_hook(monkeypatch):
    from starlette.testclient import TestClient
    from app import main, webpush as w, agent
    cl = TestClient(main.app, client=("127.0.0.1", 1))
    h = {"x-token": main.TOKEN}
    assert cl.get("/api/push/key").status_code == 401
    key = cl.get("/api/push/key", headers=h).json()["key"]
    assert len(w.unb64u(key)) == 65
    priv, pub, auth = _device()
    ok = cl.post("/api/push/subscribe", headers=h, json={"sub": {"endpoint": "https://updates.push.services.mozilla.com/wpush/v2/x", "keys": {"p256dh": w.b64u(pub), "auth": w.b64u(auth)}}})
    assert ok.status_code == 200 and cl.post("/api/push/subscribe", headers=h, json={"sub": {}}).status_code == 400
    got = []
    monkeypatch.setattr(w, "_post", lambda url, headers, body: got.append(url) or 201)
    agent.notify("Test", "hello")
    for _ in range(40):
        if got:
            break
        time.sleep(0.05)
    assert got and "mozilla" in got[0]
    assert "bhule gelam" in w.run(Ctx(), "off")


# ------------------------------------------------------------------ competitor watch: automatic daily check
def test_nojor_tick_notifies_only_on_change(monkeypatch):
    from app import market
    pages = {"https://rival.example/p": "<html>Shirt price ৳ 950 only</html>"}
    monkeypatch.setattr(market, "_default_fetch", lambda url: pages[url])
    market.nojor_add(Ctx(), "https://rival.example/p", "Rival shirt")
    notes = []
    nt = lambda t, b: notes.append(b)
    assert market.tick(nt, now=1e9) == 0 and not notes                                    # nothing changed
    pages["https://rival.example/p"] = "<html>Shirt price ৳ 850 only — SALE</html>"
    assert market.tick(nt, now=1e9 + 3600) == 0                                           # at most once a day
    assert market.tick(nt, now=1e9 + 21 * 3600) == 1 and "850" in notes[0] and "Rival shirt" in notes[0]
    assert market.tick(nt, now=1e9 + 50 * 3600) == 0 and len(notes) == 1
    db.set_setting("nojor_auto", "0")
    pages["https://rival.example/p"] = "<html>৳ 700</html>"
    assert market.tick(nt, now=1e9 + 90 * 3600) == 0
    db.set_setting("nojor_auto", "1")


# ------------------------------------------------------------------ tray hotkey + ?q + routing
def test_tray_script_and_prefill_do_not_auto_send():
    ps = Path("packaging/windows/tray.ps1").read_text(encoding="utf-8")
    assert "RegisterHotKey" in ps and "0x0312" in ps and "EscapeDataString" in ps and "/?q=" in ps
    assert ps.count('@"') == 1 and '\n"@' in ps                                           # here-string opened and closed correctly
    assert ps.index("Quick-Ask") < ps.index("$script:icon.ContextMenuStrip = $menu") < ps.index("[System.Windows.Forms.Application]::Run()")
    html = Path("app/static/index.html").read_text(encoding="utf-8")
    i = html.index("URLSearchParams(location.search).get('q')")
    seg = html[i:i + 260]
    assert "$('inp').value=q" in seg and "send(" not in seg                               # the link only fills the box
    sw = Path("app/static/sw.js").read_text(encoding="utf-8")
    assert "addEventListener('push'" in sw


def test_wave2_commands_route():
    from app import agent
    for t, k in [("timer start X", "timetrack"), ("time report week", "timetrack"), ("loadtest https://a.com", "loadtest"), ("ocr status", "ocr"), ("fb inbox", "messenger"),
                 ("reviews", "reviews"), ("push status", "webpush")]:
        assert agent.detect(t)[0] == k, t
    assert agent.detect("nojor check")[0] == "nojor_check"


def test_share_link_with_underscore_or_dash_in_id_can_be_revoked():
    """Regression: an id like 'ab_cd-ef…' could not be turned off by the id DreamOS showed (LIKE wildcard handling)."""
    from app import chatshare
    chatshare.ensure()
    cols = [r["name"] for r in db.q("PRAGMA table_info(shares)")]
    for sid in ("ab_cd-efGHIJKLMNOP", "-x_y_zQRSTUVWXYZ12"):
        vals = {"id": sid, "ws_id": WS, "revoked": 0}
        keys = [c for c in cols if c in vals]
        db.x(f"INSERT INTO shares({','.join(keys)}) VALUES({','.join('?' * len(keys))})", tuple(vals[k] for k in keys))
        assert chatshare.revoke(WS, sid[:6]) == 1, sid
        assert db.q("SELECT revoked FROM shares WHERE id=?", (sid,), one=True)["revoked"] == 1
    assert chatshare.revoke(WS, "zz") == 0
