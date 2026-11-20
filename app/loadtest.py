"""Load test — before a launch or a campaign: how many visitors at once can YOUR site take?

  loadtest <url> [users 20] [seconds 15]        default 10 users for 10 seconds
  loadtest last

It opens the page with N "visitors" at the same time, again and again, and reports: requests/second, how many failed, typical (p50) and slow (p95) response time,
and a plain verdict. GET only — it never logs in, never submits a form, never buys.
Safety: ONLY your own sites. It asks permission `site.loadtest` EVERY time with the address shown (cannot be set to auto), refuses in background runs,
refuses anything that is not http(s), and is hard-capped: 50 users, 30 seconds, 3000 requests. It stops by itself when more than half of the requests fail
(so it does not keep hammering a site that is already down).
Honest limits: the load comes from ONE PC on your internet line, so it measures "this many at once from here" — not a real crowd from many places; a CDN / cache
makes the number look better than the server really is (add a URL the cache does not serve, like a search page, to test the server). Shared hosting may
temporarily block your IP for doing this — that is the host protecting itself."""
import asyncio
import json
import re
import time

from . import db

MAX_USERS, MAX_SECS, MAX_REQS = 50, 30, 3000


async def _worker(client, url, end, lat, stat):
    while time.time() < end and stat["n"] < MAX_REQS and not stat["abort"]:
        stat["n"] += 1
        t0 = time.perf_counter()
        try:
            r = await client.get(url)
            dt_ = time.perf_counter() - t0
            if r.status_code >= 500 or r.status_code == 429:
                stat["fail"] += 1
                stat["codes"][r.status_code] = stat["codes"].get(r.status_code, 0) + 1
            else:
                lat.append(dt_)
                stat["bytes"] += len(r.content)
        except Exception as e:
            stat["fail"] += 1
            k = type(e).__name__
            stat["codes"][k] = stat["codes"].get(k, 0) + 1
        done = len(lat) + stat["fail"]
        if done >= 20 and stat["fail"] > done / 2:
            stat["abort"] = True


async def _run(url, users, secs):
    import httpx
    lat, stat = [], {"n": 0, "fail": 0, "codes": {}, "bytes": 0, "abort": False}
    t0 = time.time()
    async with httpx.AsyncClient(timeout=15, follow_redirects=True, headers={"User-Agent": "DreamOS-loadtest/1 (own-site check)"}, limits=httpx.Limits(max_connections=users)) as c:
        await asyncio.gather(*[_worker(c, url, t0 + secs, lat, stat) for _ in range(users)])
    return lat, stat, time.time() - t0


def measure(url, users=10, secs=10):
    """-> result dict. Blocking (runs its own event loop)."""
    users, secs = max(1, min(int(users), MAX_USERS)), max(2, min(int(secs), MAX_SECS))
    lat, stat, took = asyncio.run(_run(url, users, secs))
    lat.sort()
    pick = lambda p: round(lat[min(len(lat) - 1, int(len(lat) * p))] * 1000) if lat else 0
    ok = len(lat)
    return {"url": url, "users": users, "secs": round(took, 1), "ok": ok, "fail": stat["fail"], "rps": round(ok / took, 1) if took else 0, "p50": pick(0.5), "p95": pick(0.95),
            "max": round(lat[-1] * 1000) if lat else 0, "codes": stat["codes"], "aborted": stat["abort"], "kb": round(stat["bytes"] / 1024 / ok) if ok else 0}


def verdict(r):
    tot = r["ok"] + r["fail"]
    fr = r["fail"] / tot if tot else 1
    if r["aborted"] or fr > 0.2:
        return "🔴 Site ei load nite parche na (onek request fail)."
    if fr > 0.02 or r["p95"] > 4000:
        return "🟠 Chap-e durbol — kichu fail ba khub slow (p95 4s+)."
    if r["p95"] > 1500:
        return "🟡 Chole, kintu chap-e slow hoy (p95 1.5s+). Cache / hosting dekho."
    return "🟢 Ei load-e bhalo-i cholche."


def text(r):
    L = [f"🏋 **Load test — {r['url']}** · {r['users']} visitor ek shathe · {r['secs']}s",
         f"• {r['ok']} request shofol, {r['fail']} fail" + (f" ({', '.join(f'{k}×{v}' for k, v in r['codes'].items())})" if r["codes"] else "") + f" · {r['rps']} request/second",
         f"• Response: typical (p50) {r['p50']} ms · slow (p95) {r['p95']} ms · shobcheye slow {r['max']} ms · ~{r['kb']} KB/page",
         verdict(r)]
    if r["aborted"]:
        L.append("⛔ Ordhek-er beshi fail hocchilo, tai nijei thamiye diyechi.")
    L.append("Mone rekho: eta ek PC theke — real crowd na; cache/CDN thakle number bhalo dekhay.")
    return "\n".join(L)


RX = re.compile(r"^\s*(?:load\s*test|stress\s*test)\s+(.+?)\s*$", re.I)


def detect(t):
    m = RX.match((t or "").strip())
    if not m or len(t) > 300:
        return None
    rest = m.group(1)
    if rest.lower() == "last":
        return ("loadtest", "last", 0, 0)
    u = re.search(r"\busers?\s+(\d+)", rest, re.I)
    s = re.search(r"\b(?:seconds?|secs?)\s+(\d+)", rest, re.I)
    url = rest.split()[0]
    return ("loadtest", url, int(u.group(1)) if u else 10, int(s.group(1)) if s else 10)


def run(ctx, url, users, secs):
    if url == "last":
        return db.get_setting("loadtest_last", "") or "Ekhono kono load test hoy ni."
    if not re.match(r"^https?://", url):
        url = "https://" + url
    if not re.match(r"^https?://[A-Za-z0-9.-]+(:\d+)?(/[^\s]*)?$", url):
        return "URL thik na. `loadtest https://tomar-site.com users 20 seconds 15`"
    if getattr(ctx, "unattended", False):
        return "⛔ Background kaje load test chalai na."
    users, secs = max(1, min(int(users), MAX_USERS)), max(2, min(int(secs), MAX_SECS))
    if not ctx.need("site.loadtest", url, f"Load test: {url} — {users} visitor ek shathe, {secs} second (GET only, max {MAX_REQS} request). Eta ki TOMAR NIJER site?"):
        return "⛔ Permission pai nai."
    try:
        r = measure(url, users, secs)
    except Exception as e:
        return f"Load test chalano gelo na: {type(e).__name__}: {str(e)[:120]}"
    out = text(r)
    db.set_setting("loadtest_last", out)
    return out
