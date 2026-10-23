"""Meta Marketing API — builds campaign -> ad set -> image -> creative -> ad, EVERYTHING as PAUSED drafts.
Publishing is always done by the human in Ads Manager. A hard guard refuses any request that is not PAUSED.
Written against the public Graph API docs; needs a real token + ad account (Partner access) to verify live."""
import json
from pathlib import Path
import httpx
from .. import db

GRAPH = "https://graph.facebook.com"


class MetaError(Exception):
    pass


def _ver():
    return db.get_setting("meta_api_version", "v21.0")


def _acct(a):
    return "act_" + str(a).replace("act_", "").strip()


def _post(ws_id, path, data=None, files=None):
    tok = db.get_setting_ws(ws_id, "meta_token")
    if not tok:
        raise MetaError("Meta access token nai. Settings > Integrations e dao (client er Partner access lagbe).")
    data = dict(data or {})
    st = str(data.get("status", "PAUSED")).upper()
    if st != "PAUSED":           # safety invariant: DreamOS never publishes
        raise MetaError(f"BLOCKED: status={st}. DreamOS shudhu PAUSED draft banay.")
    if path.rstrip("/").split("/")[-1] in ("campaigns", "adsets", "ads"):
        data["status"] = "PAUSED"
    data["access_token"] = tok
    r = httpx.post(f"{GRAPH}/{_ver()}/{path}", data=data, files=files, timeout=60)
    if r.status_code >= 400:
        raise MetaError(f"Meta error ({path}): {r.text[:400]}")
    return r.json()


def create_campaign(ws_id, acct, name, objective="OUTCOME_TRAFFIC"):
    d = _post(ws_id, f"{_acct(acct)}/campaigns", {"name": name, "objective": objective, "special_ad_categories": "[]",
                                                   "buying_type": "AUCTION", "is_adset_budget_sharing_enabled": "false"})
    return d["id"]


def create_adset(ws_id, acct, campaign_id, name, daily_budget_minor, countries=("BD",), age_min=18, age_max=55,
                 optimization="LINK_CLICKS", pixel_id=None):
    tgt = {"geo_locations": {"countries": list(countries)}, "age_min": age_min, "age_max": age_max}
    data = {"name": name, "campaign_id": campaign_id, "daily_budget": int(daily_budget_minor), "billing_event": "IMPRESSIONS",
            "optimization_goal": optimization, "bid_strategy": "LOWEST_COST_WITHOUT_CAP", "targeting": json.dumps(tgt)}
    if pixel_id:
        data["promoted_object"] = json.dumps({"pixel_id": pixel_id, "custom_event_type": "PURCHASE"})
    return _post(ws_id, f"{_acct(acct)}/adsets", data)["id"]


def upload_image(ws_id, acct, path):
    p = Path(path)
    d = _post(ws_id, f"{_acct(acct)}/adimages", files={"filename": (p.name, p.read_bytes())})
    return next(iter(d["images"].values()))["hash"]


def create_creative(ws_id, acct, name, page_id, link, message, headline, image_hash, cta="LEARN_MORE"):
    spec = {"page_id": str(page_id), "link_data": {"link": link, "message": message, "name": headline, "image_hash": image_hash,
                                                  "call_to_action": {"type": cta, "value": {"link": link}}}}
    return _post(ws_id, f"{_acct(acct)}/adcreatives", {"name": name, "object_story_spec": json.dumps(spec)})["id"]


def create_ad(ws_id, acct, adset_id, creative_id, name):
    return _post(ws_id, f"{_acct(acct)}/ads", {"name": name, "adset_id": adset_id, "creative": json.dumps({"creative_id": creative_id})})["id"]


def create_draft(ctx, ad_account, name, objective="OUTCOME_TRAFFIC", daily_budget_minor=50000, *, page_id=None, link=None,
                 copy=None, image_path=None, countries=("BD",), age_min=18, age_max=55):
    """Full PAUSED draft. Without page/link/image it stops after campaign + ad set and says what is missing."""
    ws = ctx.ws_id
    if not db.get_setting_ws(ws, "meta_token"):
        return "Meta access token nai. Settings > Integrations e dao (client er Business Manager theke Partner access lagbe)."
    if not ctx.need("ads.draft", str(ad_account), f"{ad_account} e '{name}' PAUSED draft (campaign+ad set+ad) banate — publish hobe na"):
        return "DENIED"
    out = []
    try:
        cid = create_campaign(ws, ad_account, name, objective)
        out.append(f"Campaign {cid}")
        sid = create_adset(ws, ad_account, cid, name + " — Ad set", daily_budget_minor, countries, age_min, age_max)
        out.append(f"Ad set {sid}")
        copy = copy or {}
        if page_id and link and image_path and Path(image_path).is_file() and copy.get("message"):
            h = upload_image(ws, ad_account, image_path)
            crid = create_creative(ws, ad_account, name + " — Creative", page_id, link, copy["message"], copy.get("headline", name),
                                   h, copy.get("cta", "LEARN_MORE"))
            aid = create_ad(ws, ad_account, sid, crid, name + " — Ad")
            out += [f"Creative {crid}", f"Ad {aid}"]
            missing = ""
        else:
            miss = [k for k, v in (("Page ID", page_id), ("link", link), ("image", image_path), ("ad copy", copy.get("message"))) if not v]
            missing = " Ad/creative baki (lagbe: " + ", ".join(miss) + ")."
    except MetaError as e:
        return ("⚠️ " + str(e) + ("\nAage ja toiri hoyeche (sob PAUSED): " + ", ".join(out) if out else ""))
    return "✅ PAUSED draft toiri: " + " → ".join(out) + "." + missing + " Review kore publish Ads Manager e tumi korbe."
