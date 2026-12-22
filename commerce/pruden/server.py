"""Web server (Python standard library only)."""
import json
import logging
import secrets
import threading
import time
import urllib.parse
from http import cookies
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import pages
from .config import load
from .db import DB
from .mpesa import Mpesa
from .providers import Router, Telco
from .services import Shop, UserError
from .util import check_password, fmt_amount, fmt_validity, hash_password, sign, unsign

log = logging.getLogger("pruden.server")
MAX_BODY = 64 * 1024
SESSION_HOURS = 12


class RateLimiter:
    """Stops one device from spamming M-Pesa prompts or guessing codes/passwords."""

    def __init__(self, limit, per_seconds):
        self.limit, self.per = limit, per_seconds
        self.hits = {}
        self.lock = threading.Lock()

    def allow(self, key):
        t = time.time()
        with self.lock:
            recent = [h for h in self.hits.get(key, []) if h > t - self.per]
            if len(recent) >= self.limit:
                self.hits[key] = recent
                return False
            recent.append(t)
            self.hits[key] = recent
            if len(self.hits) > 10000:
                self.hits = {k: v for k, v in self.hits.items() if v and v[-1] > t - self.per}
            return True


class App:
    def __init__(self, cfg, db=None, mpesa=None, telco=None, router=None):
        self.cfg = cfg
        self.db = db or DB(cfg["database"])
        if not cfg["secret_key"]:
            cfg["secret_key"] = self.db.setting("secret_key") or secrets.token_hex(32)
            self.db.set_setting("secret_key", cfg["secret_key"])
        if not cfg["callback_token"]:
            cfg["callback_token"] = self.db.setting("callback_token") or secrets.token_urlsafe(18)
            self.db.set_setting("callback_token", cfg["callback_token"])
        self.shop = Shop(cfg, self.db, mpesa or Mpesa(cfg), telco or Telco(cfg), router or Router(cfg))
        self.buy_limit = RateLimiter(5, 300)
        self.code_limit = RateLimiter(20, 300)
        self.login_limit = RateLimiter(10, 900)


def make_handler(app):
    cfg, shop = app.cfg, app.shop

    class Handler(BaseHTTPRequestHandler):
        server_version = "PrudenNetwork/0.1"

        def log_message(self, fmt, *args):
            log.info("%s %s", self.client_address[0], fmt % args)

        # ----- helpers -----
        @property
        def ip(self):
            # Behind the PRUDEN Network Core gateway (same machine) the real client is in X-Forwarded-For.
            peer = self.client_address[0]
            forwarded = self.headers.get("X-Forwarded-For", "").split(",")[0].strip()
            return forwarded if forwarded and peer in ("127.0.0.1", "::1") else peer

        def send_json(self, status, data):
            self.send(status, json.dumps(data), "application/json; charset=utf-8", {"Cache-Control": "no-store"})

        def json_body(self):
            try:
                data = json.loads(self.body_bytes() or b"{}")
            except ValueError:
                raise ValueError("bad json") from None
            if not isinstance(data, dict):
                raise ValueError("bad json")
            return data

        def send(self, status, body, ctype="text/html; charset=utf-8", headers=None):
            data = body.encode() if isinstance(body, str) else body
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Referrer-Policy", "same-origin")
            for k, v in (headers or {}).items():
                self.send_header(k, v)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(data)

        def html(self, title, body, status=200, admin=False, refresh=None):
            self.send(status, pages.layout(cfg, title, body, admin=admin, refresh=refresh))

        def redirect(self, url, headers=None):
            self.send(303, "", headers={"Location": url, **(headers or {})})

        def body_bytes(self):
            n = int(self.headers.get("Content-Length") or 0)
            if n > MAX_BODY:
                raise ValueError("body too large")
            return self.rfile.read(n) if n else b""

        def form(self):
            return {k: v[0] for k, v in urllib.parse.parse_qs(self.body_bytes().decode(errors="replace")).items()}

        def session(self):
            c = cookies.SimpleCookie(self.headers.get("Cookie", ""))
            token = c["pn_admin"].value if "pn_admin" in c else ""
            value = unsign(cfg["secret_key"], token)
            if not value:
                return None
            sid, _, expires = value.partition(":")
            if not expires.isdigit() or int(expires) < time.time():
                return None
            # password change invalidates old sessions
            if sid != (app.db.setting("admin_password", "") or "")[-16:]:
                return None
            return token

        def csrf(self, session):
            return sign(cfg["secret_key"], "csrf:" + session)[-24:]

        # ----- dispatch -----
        def do_HEAD(self):
            self.do_GET()

        def do_GET(self):
            self._dispatch("GET")

        def do_POST(self):
            self._dispatch("POST")

        def _dispatch(self, method):
            url = urllib.parse.urlsplit(self.path)
            self.query = {k: v[0] for k, v in urllib.parse.parse_qs(url.query).items()}
            path = url.path.rstrip("/") or "/"
            try:
                if path.startswith("/admin"):
                    return self.admin(method, path)
                route = getattr(self, f"{method.lower()}_{path.strip('/').split('/')[0] or 'home'}"
                                .replace("-", "_"), None)
                if not route:
                    return self.html("Not found", pages.message(cfg, "Not found", "That page does not exist.", "err"), 404)
                route(path)
            except ValueError:
                if path.startswith("/api/"):
                    return self.send_json(400, {"error": "Bad request"})
                self.html("Bad request", pages.message(cfg, "Bad request", "Request not understood.", "err"), 400)
            except Exception:
                log.exception("error handling %s %s", method, self.path)
                if path.startswith("/api/"):
                    return self.send_json(500, {"error": "PRUDEN commerce error"})
                self.html("Error", pages.message(cfg, "Sorry", "Something went wrong. Please try again.", "err"), 500)

        # ----- JSON API (used by the PRUDEN Network React site via the core gateway) -----
        def _package_json(self, p):
            return {"id": p["id"], "category": p["category"], "name": p["name"], "price": p["price"],
                    "amount": p["amount"], "validityHours": p["validity_hours"],
                    "display": fmt_amount(p), "validity": fmt_validity(p["validity_hours"])}

        def _order_json(self, o):
            out = {"ref": o["ref"], "status": o["status"], "amount": o["amount"], "note": o["note"] or "",
                   "package": {"id": o["package_id"], "name": o["pkg_name"], "category": o["category"]},
                   "phone": o["phone"], "recipient": o["recipient"], "receipt": o["receipt"],
                   "codes": [], "testMode": shop.mpesa.mode == "mock"}
            if o["status"] == "fulfilled":
                out["codes"] = [v["code"] for v in shop.order_vouchers(o["id"])]
            return out

        def get_api(self, path):
            parts = path.strip("/").split("/")[1:]
            if parts == ["packages"]:
                return self.send_json(200, {
                    "business": cfg["business_name"], "till": cfg["mpesa_till"],
                    "testMode": shop.mpesa.mode == "mock",
                    "packages": [self._package_json(p) for p in shop.packages()]})
            if parts == ["health"]:
                return self.send_json(200, {"ok": True, "service": "PRUDEN Commerce", "payments": shop.mpesa.mode})
            if len(parts) == 2 and parts[0] == "orders":
                o = shop.order(parts[1])
                if not o:
                    return self.send_json(404, {"error": "Order not found"})
                return self.send_json(200, {"order": self._order_json(o)})
            self.send_json(404, {"error": "Unknown endpoint"})

        def post_api(self, path):
            parts = path.strip("/").split("/")[1:]
            try:
                data = self.json_body()
            except ValueError:
                return self.send_json(400, {"error": "Send a JSON object"})
            if parts == ["orders"]:
                if not app.buy_limit.allow(self.ip):
                    return self.send_json(429, {"error": "Too many attempts. Wait a few minutes."})
                try:
                    pid = int(data.get("packageId") or 0)
                    ref = shop.create_order(pid, str(data.get("phone") or ""), str(data.get("recipient") or ""))
                except UserError as err:
                    return self.send_json(400, {"error": str(err)})
                except (TypeError, ValueError):
                    return self.send_json(400, {"error": "Choose a package."})
                return self.send_json(201, {"order": self._order_json(shop.order(ref))})
            if len(parts) == 3 and parts[0] == "orders" and parts[2] == "simulate":
                if shop.mpesa.mode != "mock":
                    return self.send_json(404, {"error": "Unknown endpoint"})
                o = shop.order(parts[1])
                if not o:
                    return self.send_json(404, {"error": "Order not found"})
                if o["status"] == "pending":
                    ok = data.get("approve") is True
                    shop.apply_result(o["checkout_id"], ok, "" if ok else "Cancelled by user", amount=o["amount"],
                                      receipt=("MOCK" + secrets.token_hex(4).upper()) if ok else None)
                return self.send_json(200, {"order": self._order_json(shop.order(parts[1]))})
            self.send_json(404, {"error": "Unknown endpoint"})

        # ----- customer pages -----
        def get_home(self, _):
            self.html("Packages", pages.home(cfg, shop.packages()))

        def get_health(self, _):
            self.send(200, '{"ok":true}', "application/json")

        def get_buy(self, _):
            pkg = shop.package(int(self.query.get("p", "0") or 0))
            if not pkg or not pkg["active"]:
                return self.redirect("/")
            self.html("Buy", pages.buy(cfg, pkg))

        def post_buy(self, _):
            f = self.form()
            pkg = shop.package(int(f.get("p", "0") or 0))
            if not pkg:
                return self.redirect("/")
            if not app.buy_limit.allow(self.ip):
                return self.html("Buy", pages.buy(cfg, pkg, "Too many attempts. Wait a few minutes.",
                                                  f.get("phone", ""), f.get("recipient", "")), 429)
            try:
                ref = shop.create_order(pkg["id"], f.get("phone", ""), f.get("recipient"))
            except UserError as err:
                return self.html("Buy", pages.buy(cfg, pkg, str(err), f.get("phone", ""), f.get("recipient", "")), 400)
            self.redirect(f"/order/{ref}")

        def get_order(self, path):
            ref = path.split("/")[-1]
            o = shop.order(ref)
            if not o:
                return self.html("Not found", pages.message(cfg, "Not found", "No such order.", "err"), 404)
            refresh = 4 if o["status"] in ("pending", "paid", "delivering") else None
            self.html(f"Order {ref}", pages.order(cfg, o, shop.order_vouchers(o["id"]),
                                                  mock=shop.mpesa.mode == "mock"), refresh=refresh)

        def post_mock(self, path):
            if shop.mpesa.mode != "mock":
                return self.html("Not found", "", 404)
            ref = path.split("/")[-1]
            o = shop.order(ref)
            if o and o["status"] == "pending":
                ok = self.form().get("ok") == "1"
                shop.apply_result(o["checkout_id"], ok, "" if ok else "Cancelled by user",
                                  amount=o["amount"], receipt=("MOCK" + secrets.token_hex(4).upper()) if ok else None)
            self.redirect(f"/order/{ref}")

        def post_mpesa(self, path):
            parts = path.strip("/").split("/")   # mpesa/callback/<token>
            if len(parts) != 3 or parts[1] != "callback" or not secrets.compare_digest(parts[2], cfg["callback_token"]):
                log.warning("rejected callback from %s", self.ip)
                return self.send(403, '{"ResultCode":1,"ResultDesc":"Forbidden"}', "application/json")
            try:
                payload = json.loads(self.body_bytes() or b"{}")
                ref = shop.handle_callback(payload)
                log.info("M-Pesa callback processed for %s", ref)
            except (KeyError, TypeError, ValueError):
                log.exception("bad callback payload")
            # Always acknowledge so Safaricom does not keep retrying; reconcile covers anything missed.
            self.send(200, '{"ResultCode":0,"ResultDesc":"Accepted"}', "application/json")

        def _login_target(self, src):
            url = src.get("link-login-only", "")
            return url if url.startswith(("http://", "https://")) else ""

        def get_wifi(self, _):
            self.html("Wi-Fi login", pages.wifi(cfg, code=self.query.get("code", ""),
                                                login_url=self._login_target(self.query),
                                                dst=self.query.get("dst", "")))

        def post_wifi(self, _):
            f = self.form()
            login_url, dst = self._login_target(f), f.get("dst", "")
            if not app.code_limit.allow(self.ip):
                return self.html("Wi-Fi login", pages.wifi(cfg, "Too many attempts. Wait a few minutes.",
                                                           login_url=login_url, dst=dst), 429)
            try:
                v = shop.activate_data(f.get("code", ""))
            except UserError as err:
                return self.html("Wi-Fi login", pages.wifi(cfg, str(err), f.get("code", ""), login_url, dst), 400)
            self.html("Connected", pages.wifi_connected(cfg, v, login_url, dst))

        def get_sms(self, _):
            code = self.query.get("code", "")
            v = shop.voucher(code) if code else None
            self.html("Send SMS", pages.sms(cfg, code=code, balance=v["balance"] if v and v["kind"] == "sms" else None))

        def post_sms(self, _):
            f = self.form()
            if not app.code_limit.allow(self.ip):
                return self.html("Send SMS", pages.sms(cfg, "Too many attempts. Wait a few minutes."), 429)
            try:
                left = shop.send_sms(f.get("code", ""), f.get("to", ""), f.get("message", ""))
            except UserError as err:
                return self.html("Send SMS", pages.sms(cfg, str(err), code=f.get("code", ""), to=f.get("to", "")), 400)
            self.html("Send SMS", pages.sms(cfg, ok="Message sent.", code=f.get("code", ""), balance=left))

        def get_check(self, _):
            code = self.query.get("code", "")
            if not code:
                return self.html("Check balance", pages.check(cfg))
            if not app.code_limit.allow(self.ip):
                return self.html("Check balance", pages.check(cfg, error="Too many attempts. Wait a few minutes."), 429)
            v = shop.voucher(code)
            self.html("Check balance", pages.check(cfg, v, "" if v else "Code not found.", code))

        # ----- admin -----
        def admin(self, method, path):
            has_pw = bool(app.db.setting("admin_password"))
            if path == "/admin/setup":
                if has_pw:
                    return self.redirect("/admin/login")
                if method == "POST":
                    return self.admin_setup()
                return self.html("Setup", pages.admin_login(cfg, setup=True))
            if not has_pw:
                return self.redirect("/admin/setup")
            if path == "/admin/login":
                if method == "POST":
                    return self.admin_login()
                return self.html("Admin", pages.admin_login(cfg))
            session = self.session()
            if not session:
                return self.redirect("/admin/login")
            if path == "/admin/logout":
                return self.redirect("/", {"Set-Cookie": "pn_admin=; Max-Age=0; Path=/; HttpOnly; SameSite=Strict"})
            csrf = self.csrf(session)
            form = {}
            if method == "POST":
                form = self.form()
                if not secrets.compare_digest(form.get("csrf", ""), csrf):
                    return self.html("Expired", pages.message(cfg, "Form expired", "Reload the page and try again.", "err"), 403, True)
            handler = {
                ("GET", "/admin"): self.a_dashboard,
                ("GET", "/admin/orders"): self.a_orders,
                ("GET", "/admin/packages"): self.a_packages,
                ("POST", "/admin/packages/add"): self.a_pkg_add,
                ("POST", "/admin/packages/price"): self.a_pkg_price,
                ("POST", "/admin/packages/toggle"): self.a_pkg_toggle,
                ("POST", "/admin/packages/delivery"): self.a_pkg_delivery,
                ("GET", "/admin/deliveries"): self.a_deliveries,
                ("GET", "/admin/vouchers"): self.a_vouchers,
                ("POST", "/admin/vouchers"): self.a_vouchers,
            }.get((method, path))
            if path.startswith("/admin/deliveries/") and method == "POST":
                action, ref = (path.split("/") + ["", ""])[3:5]
                if action == "sent":
                    shop.mark_sent(ref)
                elif action == "problem":
                    shop.mark_problem(ref, form.get("reason", ""))
                elif action == "refunded":
                    shop.mark_refunded(ref)
                return self.redirect("/admin/deliveries")
            if path.startswith("/admin/retry/") and method == "POST":
                shop.fulfil(path.split("/")[-1])
                return self.redirect("/admin/orders")
            if not handler:
                return self.html("Not found", pages.message(cfg, "Not found", "No such admin page.", "err"), 404, True)
            handler(csrf, form)

        def admin_setup(self):
            f = self.form()
            pw = f.get("password", "")
            if len(pw) < 8 or pw != f.get("password2"):
                return self.html("Setup", pages.admin_login(cfg, "Passwords must match and be 8+ characters.", True), 400)
            app.db.set_setting("admin_password", hash_password(pw))
            self.redirect("/admin/login")

        def admin_login(self):
            if not app.login_limit.allow(self.ip):
                return self.html("Admin", pages.admin_login(cfg, "Too many attempts. Wait 15 minutes."), 429)
            stored = app.db.setting("admin_password")
            if not check_password(self.form().get("password", ""), stored):
                return self.html("Admin", pages.admin_login(cfg, "Wrong password."), 401)
            value = f"{stored[-16:]}:{int(time.time() + SESSION_HOURS * 3600)}"
            token = sign(cfg["secret_key"], value)
            self.redirect("/admin", {"Set-Cookie": f"pn_admin={token}; Path=/; HttpOnly; SameSite=Strict; "
                                                   f"Max-Age={SESSION_HOURS * 3600}"})

        def _orders(self, q="", limit=50):
            sql = ("SELECT o.*, p.name AS pkg_name FROM orders o JOIN packages p ON p.id=o.package_id")
            args = []
            if q:
                sql += " WHERE o.ref LIKE ? OR o.phone LIKE ? OR o.receipt LIKE ?"
                args = [f"%{q}%"] * 3
            rows = app.db.all(sql + " ORDER BY o.id DESC LIMIT ?", args + [limit])
            out = []
            for r in rows:
                d = dict(r)
                d["created"] = time.strftime("%d %b %H:%M", time.localtime(r["created_at"]))
                out.append(d)
            return out

        def a_dashboard(self, csrf, _):
            modes = {"mpesa": shop.mpesa.mode, "airtime/sms": shop.telco.mode, "router": shop.router.mode}
            self.html("Dashboard", pages.admin_dashboard(cfg, shop.stats(), self._orders(limit=15), csrf, modes), admin=True)

        def a_orders(self, csrf, _):
            q = self.query.get("q", "").strip()
            self.html("Orders", pages.admin_orders(cfg, self._orders(q, 200), csrf, q), admin=True)

        def a_packages(self, csrf, _, error=""):
            self.html("Packages", pages.admin_packages(cfg, shop.packages(include_inactive=True), csrf, error), admin=True)

        def a_pkg_add(self, csrf, f):
            try:
                cat, name = f.get("category"), f.get("name", "").strip()
                amount, price, hours = int(f.get("amount")), int(f.get("price")), int(f.get("hours") or 0)
                if cat not in ("data", "airtime", "sms") or not name or amount < 1 or price < 1 or hours < 0:
                    raise ValueError
            except (TypeError, ValueError):
                return self.a_packages(csrf, f, "Check the package details: all numbers must be positive.")
            delivery = f.get("delivery") if f.get("delivery") in ("manual", "auto") else "manual"
            app.db.run("INSERT INTO packages(category,name,price,amount,validity_hours,sort,delivery,ussd) "
                       "VALUES (?,?,?,?,?,99,?,?)", (cat, name, price, amount, hours, delivery,
                                                     f.get("ussd", "").strip()[:60]))
            self.redirect("/admin/packages")

        def a_pkg_price(self, csrf, f):
            price = int(f.get("price") or 0)
            if price < 1:
                return self.a_packages(csrf, f, "Price must be at least 1.")
            app.db.run("UPDATE packages SET price=? WHERE id=?", (price, int(f.get("id") or 0)))
            self.redirect("/admin/packages")

        def a_pkg_delivery(self, csrf, f):
            delivery = f.get("delivery")
            if delivery not in ("manual", "auto"):
                return self.a_packages(csrf, f, "Choose how the package is delivered.")
            app.db.run("UPDATE packages SET delivery=?, ussd=? WHERE id=?",
                       (delivery, f.get("ussd", "").strip()[:60], int(f.get("id") or 0)))
            self.redirect("/admin/packages")

        def a_deliveries(self, csrf, _):
            waiting = shop.awaiting()
            refunds = app.db.all("SELECT * FROM orders WHERE status='refund' ORDER BY id")
            title = f"({len(waiting)}) Deliveries" if waiting else "Deliveries"
            self.html(title, pages.admin_deliveries(cfg, waiting, refunds, csrf, shop.mpesa.mode == "mock"),
                      admin=True, refresh=15)

        def a_pkg_toggle(self, csrf, f):
            app.db.run("UPDATE packages SET active=1-active WHERE id=?", (int(f.get("id") or 0),))
            self.redirect("/admin/packages")

        def a_vouchers(self, csrf, f):
            pkgs = shop.packages()
            if self.command != "POST":
                return self.html("Vouchers", pages.admin_vouchers(cfg, pkgs, csrf), admin=True)
            try:
                pkg = shop.package(int(f.get("p") or 0))
                codes = shop.make_vouchers(pkg["id"] if pkg else 0, int(f.get("count") or 1))
            except UserError as err:
                return self.html("Vouchers", pages.admin_vouchers(cfg, pkgs, csrf, error=str(err)), 400, True)
            self.html("Vouchers", pages.admin_vouchers(cfg, pkgs, csrf, codes, pkg), admin=True)

    return Handler


def serve(cfg=None):
    cfg = cfg or load()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = App(cfg)
    app.shop.start_background()
    httpd = ThreadingHTTPServer((cfg["host"], cfg["port"]), make_handler(app))
    log.info("%s running on http://%s:%s  (payments: %s)", cfg["business_name"], cfg["host"], cfg["port"],
             cfg["mpesa_mode"])
    if not app.db.setting("admin_password"):
        log.info("First run: open http://localhost:%s/admin to create your admin password", cfg["port"])
    log.info("Safaricom callback URL: %s", app.shop.callback_url())
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        httpd.server_close()
