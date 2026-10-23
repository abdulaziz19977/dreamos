"""Meta Marketing API — creates campaigns/ad sets ONLY as PAUSED drafts. Publishing is always done by the human.
NOTE: written against the public Graph API docs; needs a real token + ad account to verify. API version is a setting."""
import httpx
from .. import db


def create_draft(ctx, ad_account, name, objective="OUTCOME_SALES", daily_budget_minor=50000):
    tok = db.get_setting("meta_token")
    if not tok:
        return "Meta access token nai. Settings > Integrations e dao (client er Business Manager theke Partner access lagbe)."
    if not ctx.need("ads.draft", ad_account, f"{ad_account} e '{name}' campaign PAUSED draft banate (publish hobe na)"):
        return "DENIED"
    v = db.get_setting("meta_api_version", "v21.0")
    r = httpx.post(f"https://graph.facebook.com/{v}/act_{ad_account.replace('act_','')}/campaigns", timeout=30, data={
        "name": name, "objective": objective, "status": "PAUSED", "special_ad_categories": "[]", "access_token": tok})
    if r.status_code >= 400:
        return f"Meta error: {r.text[:400]}"
    return f"✅ Draft campaign created (PAUSED): {r.json().get('id')}. Ad set/creative/ publish tumi Ads Manager e korbe."
