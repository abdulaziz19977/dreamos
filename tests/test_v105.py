import json
import sqlite3
import time
from pathlib import Path

import pytest

from app import db

WS = 1051


@pytest.fixture(autouse=True)
def _reset():
    db.x("INSERT OR IGNORE INTO workspaces(id,name,created) VALUES(?,?,?)", (WS, "t105", time.time()))
    from app import atlas, sysmap, dbconn
    atlas.ensure(); sysmap.ensure(); dbconn.ensure()
    for t in ("atlas", "atlas_deep", "db_schemas", "connectors"):
        db.x(f"DELETE FROM {t} WHERE ws_id=?", (WS,))
    db.x("DELETE FROM settings WHERE key='auto_investigate'")
    db.set_setting("agent_perfect", "0")
    yield
    db.x("DELETE FROM connectors WHERE ws_id=?", (WS,))


class Ctx:
    ws_id, unattended, user, id = WS, False, "Noman", "t105job"

    def __init__(self, allow=True):
        self.allow, self.asked, self.logs = allow, [], []

    def need(self, scope, target, why=""):
        self.asked.append((scope, target, why))
        return self.allow

    def log(self, m):
        self.logs.append(m)

    def event(self, *a, **k):
        pass


def mk(root, files):
    for rel, txt in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(txt, encoding="utf-8")
    return root


LARAVEL = {
    "artisan": "#!/usr/bin/env php",
    "composer.json": '{"require":{"laravel/framework":"^11"}}',
    ".env": "DB_PASSWORD=supersecret123",
    ".env.example": "APP_NAME=Shop\nDB_DATABASE=shop\nSSL_COMMERZ_KEY=\n# comment\n",
    "routes/web.php": "<?php\nuse App\\Http\\Controllers\\CheckoutController;\nRoute::get('/cart', [CartController::class, 'index']);\n"
                      "Route::post('/checkout/apply-coupon', [CheckoutController::class, 'applyCoupon']);\nRoute::resource('products', ProductController::class);\n",
    "routes/api.php": "<?php\nRoute::middleware('auth')->group(function(){ Route::get('orders/{id}', 'Api\\OrderController@show'); });\n",
    "app/Http/Controllers/CheckoutController.php": "<?php\nclass CheckoutController {\n  public function applyCoupon($r) {\n    $c = Coupon::where('code', $r->code)->first();\n"
                                                   "    $discount = $c->percent * $this->cartTotal() / 100;\n    return Order::create(['discount'=>$discount]);\n  }\n}\n",
    "app/Models/Order.php": "<?php\nclass Order extends Model { protected $fillable=['discount']; }\n",
    "app/Models/Coupon.php": "<?php\nclass Coupon extends Model { protected $table = 'shop_coupons'; }\n",
    "app/Models/OrderItem.php": "<?php\nclass OrderItem extends Model {}\n",
    "database/migrations/2024_01_01_create_orders.php": "<?php\nSchema::create('orders', function (Blueprint $t) {\n  $table->id();\n  $table->decimal('total');\n  $table->decimal('discount');\n  $table->string('status');\n});\n",
    "database/migrations/2024_01_02_create_coupons.php": "<?php\nSchema::create('shop_coupons', function (Blueprint $table) {\n  $table->string('code');\n  $table->integer('percent');\n});\n",
    "storage/logs/laravel.log": "[2026-11-20 10:00:01] production.ERROR: Attempt to read property \"percent\" on null {\"exception\":\"[object] (ErrorException at /var/www/shop/app/Http/Controllers/CheckoutController.php:5)\"}\n",
}

WP = {
    "my-plugin.php": "<?php\n/* Plugin Name: DreamCart */\nadd_action('wp_ajax_nopriv_dc_add', 'dc_add');\nadd_action('wp_ajax_dc_save', 'dc_save');\nadd_shortcode('dreamcart', 'dc_render');\n"
                     "add_action('rest_api_init', function(){ register_rest_route('dreamcart/v1', '/orders', ['methods' => 'GET', 'callback' => 'dc_orders']); });\n"
                     "add_menu_page('DreamCart', 'DreamCart', 'manage_options', 'dreamcart-settings', 'dc_page');\n",
    "includes/db.php": "<?php\nglobal $wpdb; $t = $wpdb->prefix . 'dc_orders';\n$wpdb->query(\"CREATE TABLE IF NOT EXISTS $t (id INT)\");\n",
    "includes/orders.php": "<?php\nfunction dc_orders(){ global $wpdb; return $wpdb->get_results(\"SELECT * FROM {$wpdb->prefix}dc_orders\"); }\n",
}


# ------------------------------------------------------------------ deep map
def test_laravel_map_routes_tables_models_usage_env(tmp_path):
    from app import sysmap
    d = sysmap.build(mk(tmp_path / "shop", LARAVEL))
    paths = {(r["method"], r["path"], r["handler"]) for r in d["routes"]}
    assert ("GET", "/cart", "CartController@index") in paths and ("POST", "/checkout/apply-coupon", "CheckoutController@applyCoupon") in paths
    assert ("RESOURCE", "/products", "ProductController") in paths and any(r["path"] == "/orders/{id}" and r["handler"] == "OrderController@show" for r in d["routes"])
    assert d["tables"]["orders"]["columns"] == ["total", "discount", "status"] and d["tables"]["orders"]["model"] == "Order"
    assert d["tables"]["shop_coupons"]["model"] == "Coupon" and "order_items" in d["tables"]                   # $table override + Laravel naming
    assert "app/Http/Controllers/CheckoutController.php" in d["tables"]["orders"]["used_in"]                    # used via the Order model
    assert "app/Http/Controllers/CheckoutController.php" in d["tables"]["shop_coupons"]["used_in"]
    assert d["env"] == ["APP_NAME", "DB_DATABASE", "SSL_COMMERZ_KEY"] and "supersecret" not in json.dumps(d)
    r = next(r for r in d["routes"] if r["path"] == "/checkout/apply-coupon")
    assert r["file"] == "routes/web.php" and r["line"] == 4


def test_wordpress_map(tmp_path):
    from app import sysmap
    d = sysmap.build(mk(tmp_path / "wp", WP))
    kinds = {(r["kind"], r["path"]) for r in d["routes"]}
    assert ("wp-ajax", "admin-ajax.php?action=dc_add (public)") in kinds and ("wp-ajax", "admin-ajax.php?action=dc_save") in kinds
    assert ("shortcode", "[dreamcart]") in kinds and ("wp-rest", "/wp-json/dreamcart/v1/orders") in kinds and ("wp-admin", "wp-admin/admin.php?page=dreamcart-settings") in kinds
    assert "wp_dc_orders" in d["tables"] and "includes/orders.php" in d["tables"]["wp_dc_orders"]["used_in"]


def test_python_and_express_routes(tmp_path):
    from app import sysmap
    d = sysmap.build(mk(tmp_path / "api", {"app/main.py": "from fastapi import FastAPI\napp = FastAPI()\n@app.get('/health')\ndef health():\n    return 1\n@app.post('/orders')\nasync def make_order(o):\n    pass\n",
                                           "app/models.py": "class Order(Base):\n    __tablename__ = 'orders'\n", "web/server.js": "const app = express();\napp.get('/api/items', (q, s) => s.send(1));\n"}))
    paths = {(r["method"], r["path"], r["handler"]) for r in d["routes"]}
    assert ("GET", "/health", "health") in paths and ("POST", "/orders", "make_order") in paths and ("GET", "/api/items", "") in paths
    assert "orders" in d["tables"]


def test_find_matches_question_to_routes_tables_modules(tmp_path):
    from app import sysmap
    d = sysmap.build(mk(tmp_path / "shop", LARAVEL))
    lines = sysmap.find(d, "checkout-e coupon discount kothay hishab hoy?")
    blob = "\n".join(lines)
    assert "apply-coupon" in blob and "CheckoutController.php" in blob and "shop_coupons" in blob and "discount" in blob
    assert sysmap.find(d, "kothay hoy") == []


def test_deep_command_saves_notes_links_database_and_feeds_chat(tmp_path):
    from app import atlas, sysmap, dbconn
    from app.tools import connect
    root = mk(tmp_path / "EcomShop", LARAVEL)
    atlas.register(WS, root)
    f = tmp_path / "live.sqlite"
    c = sqlite3.connect(f)
    c.executescript("CREATE TABLE orders(id INTEGER, total REAL, discount REAL, status TEXT); CREATE TABLE shop_coupons(code TEXT, percent INT); CREATE TABLE other(x);")
    c.commit(); c.close()
    connect.add(WS, "db-ecomshop", "sqlite", "", {"database": str(f)})
    dbconn.schema(Ctx(), dbconn.find(WS, "db-ecomshop"))
    seen = []
    out = atlas.run(Ctx(), "deep", "EcomShop", lambda s, u: seen.append(u) or "Checkout + coupon logic. Look at CheckoutController.")
    assert "deep map" in out and "route/endpoint" in out and "db-ecomshop" in out and "2/" in out              # code <-> live database link
    assert seen and "Module:" in seen[0]
    d = sysmap.load(WS, str(root))
    assert d["notes"] and any("CheckoutController" in n for n in d["notes"].values())
    blk = atlas.prompt_block(WS, "EcomShop-e coupon discount kothay hishab hoy?")
    assert "Deep map:" in blk and "apply-coupon" in blk                                                         # the matching part reaches the chat AI
    out = atlas.run(Ctx(), "find", "EcomShop: coupon discount", None)
    assert "apply-coupon" in out and "CheckoutController.php" in out
    assert "Permission" in atlas.run(Ctx(allow=False), "deep", "EcomShop", None)
    assert atlas.detect("atlas deep EcomShop") == ("atlas", "deep", "EcomShop") and atlas.detect("atlas find x: y")[1] == "find"


# ------------------------------------------------------------------ agent tools
def _tools(ctx=None, folder=None):
    from app import agentcore, agenttools
    j = agentcore.Job(ctx or Ctx(), "test", folder)
    return agenttools.registry(j), j


def test_agent_has_the_new_tools_and_knows_what_exists(tmp_path):
    from app import atlas, agentcore
    from app.tools import connect
    atlas.register(WS, mk(tmp_path / "EcomShop", LARAVEL))
    connect.add(WS, "db-shop", "sqlite", "", {"database": str(tmp_path / "x.sqlite")})
    T, j = _tools()
    for k in ("my_systems", "system_find", "db_schema", "db_query", "read_logs", "bug_scan", "calc", "mcp"):
        assert k in T, k
    note = agentcore.systems_note(j)
    assert "EcomShop" in note and "db-shop" in note and "LOOK before answering" in note
    assert "EcomShop" in agentcore.system_prompt(j)


def test_agent_tools_really_work(tmp_path):
    from app import atlas, dbconn
    from app.tools import connect
    root = mk(tmp_path / "EcomShop", LARAVEL)
    atlas.register(WS, root)
    f = tmp_path / "shop.sqlite"
    c = sqlite3.connect(f)
    c.executescript("CREATE TABLE orders(id INTEGER, total REAL, status TEXT, phone TEXT); INSERT INTO orders VALUES(1,500,'paid','01712345678'),(2,700,'paid','01812345678'),(3,300,'cancelled','01912345678');")
    c.commit(); c.close()
    connect.add(WS, "db-shop", "sqlite", "", {"database": str(f)})
    ctx = Ctx()
    T, j = _tools(ctx)
    assert "EcomShop" in T["my_systems"]["fn"]({}) and "Laravel" in T["my_systems"]["fn"]({"name": "EcomShop"})
    out = T["system_find"]["fn"]({"name": "EcomShop", "query": "applyCoupon"})
    assert "CheckoutController.php" in out and Path(root).resolve() in j.roots                                    # read_file can now open it
    assert "orders" in T["db_schema"]["fn"]({"name": "db-shop"}) and "db-shop" in T["db_schema"]["fn"]({})
    out = T["db_query"]["fn"]({"name": "db-shop", "sql": "SELECT status, COUNT(*) n, SUM(total) t FROM orders GROUP BY status"})
    assert "paid" in out and "1200" in out and any(a[0] == "db.query" and "GROUP BY status" in a[2] for a in ctx.asked)
    assert "01712345678" not in T["db_query"]["fn"]({"name": "db-shop", "sql": "select phone from orders"})
    assert "REFUSED" in T["db_query"]["fn"]({"name": "db-shop", "sql": "DELETE FROM orders"})
    assert sqlite3.connect(f).execute("select count(*) from orders").fetchone()[0] == 3
    assert "DENIED" in _tools(Ctx(allow=False))[0]["db_query"]["fn"]({"name": "db-shop", "sql": "select 1"})
    out = T["read_logs"]["fn"]({"target": "EcomShop"})
    assert "percent" in out and "CheckoutController.php:5" in out
    assert "Bug hunt" in T["bug_scan"]["fn"]({"target": str(root)})
    assert T["calc"]["fn"]({"expression": "1200 er 15%"}) == "180" and "calc error" in T["calc"]["fn"]({"expression": "abc"})
    assert "MCP server nai" in T["mcp"]["fn"]({}) or "MCP servers" in T["mcp"]["fn"]({})


def test_agent_chains_log_code_data_by_itself(tmp_path):
    """A scripted model that uses the new tools in a chain: logs -> code -> data -> calc -> answer."""
    from app import agentcore, atlas
    from app.tools import connect
    root = mk(tmp_path / "EcomShop", LARAVEL)
    atlas.register(WS, root)
    f = tmp_path / "shop.sqlite"
    c = sqlite3.connect(f)
    c.executescript("CREATE TABLE shop_coupons(code TEXT, percent INT); INSERT INTO shop_coupons VALUES('EID10', 10);")
    c.commit(); c.close()
    connect.add(WS, "db-shop", "sqlite", "", {"database": str(f)})
    results = {}
    turns = iter([
        [("read_logs", {"target": "EcomShop"})],
        [("system_find", {"name": "EcomShop", "query": "applyCoupon percent"})],
        [("read_file", {"path": "app/Http/Controllers/CheckoutController.php"})],
        [("db_query", {"name": "db-shop", "sql": "SELECT code, percent FROM shop_coupons"})],
        [("calc", {"expression": "1500 er 10%"})],
        "Karon: CheckoutController.php:4-5 — vul coupon code dile Coupon null, tai `percent` poRte giye crash. Live data-e coupon EID10 = 10%; 1500 taka-y discount 150.",
    ])

    def stepper(system, msgs, tools):
        if msgs and msgs[-1].get("role") == "tool":
            results[msgs[-1]["name"]] = msgs[-1]["content"]
        t = next(turns)
        if isinstance(t, str):
            return t, [], 5, 5, None, "fake"
        return "", [{"id": f"c{len(msgs)}", "name": n, "args": a} for n, a in t], 5, 5, None, "fake"
    ctx = Ctx()
    out = agentcore.run(ctx, "EcomShop-e coupon dile error keno?", str(root), stepper=stepper)
    assert "percent" in results["read_logs"] and "CheckoutController.php" in results["system_find"]
    assert "Coupon::where" in results["read_file"] and "EID10" in results["db_query"] and results["calc"] == "150"
    assert "CheckoutController.php:4-5" in out


# ------------------------------------------------------------------ plain questions are routed to the agent
def test_investigate_routing_rules(tmp_path, monkeypatch):
    from app import investigate as inv, atlas, agentcore
    from app.tools import connect
    atlas.register(WS, mk(tmp_path / "EcomShop", LARAVEL))
    connect.add(WS, "db-dreamschool", "sqlite", "", {"database": str(tmp_path / "s.sqlite")})
    monkeypatch.setattr(agentcore, "native_ready", lambda ws=0: True)
    yes = ["EcomShop-e gato mash-e koto order hoyeche?", "EcomShop-er checkout keno kaj korche na?", "EcomShop-e coupon discount kothay hishab hoy?",
           "dreamschool database-e kotojon student ache?"]
    no = ["EcomShop er naam ta shundor na?", "hello kemon acho", "gato mash-e koto order hoyeche?", "ecom"]
    for t in yes:
        assert inv.should(WS, t), t
    for t in no:
        assert not inv.should(WS, t), t
    assert inv.should(WS, yes[0])[0] == "system" and inv.should(WS, yes[3]) == ("database", "db-dreamschool", "")
    db.set_setting("auto_investigate", "0")
    assert not inv.should(WS, yes[0])
    db.set_setting("auto_investigate", "1")
    monkeypatch.setattr(agentcore, "native_ready", lambda ws=0: False)
    assert not inv.should(WS, yes[0])                                                                           # no tool-calling AI -> normal chat


def test_investigate_run_gives_the_agent_the_folder_and_tool_hint(tmp_path, monkeypatch):
    from app import investigate as inv, agentcore
    seen = {}
    monkeypatch.setattr(agentcore, "run", lambda ctx, goal, folder=None, mode="general", **k: seen.update(goal=goal, folder=folder, mode=mode) or "done")
    assert inv.run(Ctx(), "EcomShop-e error keno?", "system", "EcomShop", str(tmp_path)) == "done"
    assert seen["folder"] == str(tmp_path) and seen["mode"] == "general" and "system_find" in seen["goal"] and "Do not answer from memory" in seen["goal"]
    inv.run(Ctx(), "koto student?", "database", "db-x", "")
    assert seen["folder"] is None and "db_query" in seen["goal"] and "system_find" not in seen["goal"]


def test_chat_routes_investigation_and_skips_incognito():
    src = open("app/main.py", encoding="utf-8").read()
    i = src.index("_inv.should(ws_id, text)")
    seg = src[i - 500:i + 200]
    assert "not temp" in seg and '("investigate", text, *_tg)' in seg
    a = open("app/agent.py", encoding="utf-8").read()
    assert 'elif k == "investigate":' in a


def test_system_names_with_banglish_suffix_are_recognised(tmp_path):
    """Regression (since 1.0.98): 'EcomShop-er checkout' / 'EcomShop-e' did not match the system, so its card never reached the AI."""
    from app import atlas
    atlas.register(WS, mk(tmp_path / "EcomShop", {"package.json": "{}"}))
    for t in ("EcomShop-er checkout bug", "EcomShop-e order", "ecomshop er", "(EcomShop)", "EcomShop."):
        assert atlas.mentioned(WS, t), t
    for t in ("EcomShopping list", "myEcomShop", "pre-EcomShop"):
        assert not atlas.mentioned(WS, t), t


def test_laravel_group_prefixes_and_woocommerce_endpoints(tmp_path):
    from app import sysmap
    d = sysmap.build(mk(tmp_path / "x", {
        "routes/web.php": "<?php\nRoute::prefix('admin')->middleware('auth')->group(function () {\n  Route::get('dashboard', [D::class, 'index']);\n"
                          "  Route::group(['prefix' => 'sales/orders'], function () {\n    Route::post('{id}/coupon', [O::class, 'storeCoupon']);\n  });\n});\nRoute::get('/home', [H::class, 'i']);\n",
        "gw.php": "<?php\nclass G { protected $namespace = 'wc/v3'; protected $rest_base = 'stripe/keys';\n"
                  "function r(){ register_rest_route($this->namespace, '/' . $this->rest_base, ['methods'=>'GET']); }\n"
                  "function h(){ add_action('woocommerce_api_wc_stripe', [$this, 'check_for_webhook']); add_action('wc_ajax_wc_stripe_verify', [$this, 'verify']); } }\n"}))
    got = {(r["path"], r["handler"]) for r in d["routes"]}
    assert ("/admin/dashboard", "D@index") in got and ("/admin/sales/orders/{id}/coupon", "O@storeCoupon") in got and ("/home", "H@i") in got
    assert ("?wc-api=wc_stripe", "->check_for_webhook") in got and ("?wc-ajax=wc_stripe_verify", "->verify") in got
    assert any(p == "/wp-json/wc/v3/stripe/keys" for p, _ in got)


def test_big_repo_is_fast(tmp_path):
    """Table usage is a set lookup per file now (a 2,800-file real repo went from 63 s to ~1 s)."""
    from app import sysmap
    files = {f"app/M{i}.php": f"<?php\nclass M{i} extends Model {{}}\nuse T{i % 50};\n" for i in range(400)}
    files.update({f"database/migrations/m{i}.php": f"<?php\nSchema::create('table_{i}', function($t){{ $table->string('c{i}'); }});\n" for i in range(150)})
    files.update({f"app/Services/S{i}.php": "<?php\n" + "\n".join(f"// uses table_{j}" for j in range(i % 150, i % 150 + 5)) for i in range(800)})
    t = time.time()
    d = sysmap.build(mk(tmp_path / "big", files))
    assert time.time() - t < 15 and d["stats"]["tables"] >= 150 and d["tables"]["table_3"]["used_in"]
