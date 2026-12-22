"""Run with:  python3 -m unittest discover -s tests"""
import http.cookiejar
import json
import re
import sys
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pruden.config import DEFAULTS  # noqa: E402
from pruden.db import DB  # noqa: E402
from pruden.mpesa import parse_callback  # noqa: E402
from pruden.providers import ProviderError, Router, Telco  # noqa: E402
from pruden.server import App, RateLimiter, make_handler  # noqa: E402
from pruden.services import UserError  # noqa: E402
from pruden.util import normalize_phone  # noqa: E402


def make_cfg():
    cfg = dict(DEFAULTS)
    cfg.update(database=":memory:", port=0, callback_token="tok123", secret_key="s" * 64)
    return cfg


def callback(checkout, ok=True, amount=50, receipt="QWE123RTY"):
    cb = {"MerchantRequestID": "m", "CheckoutRequestID": checkout, "ResultCode": 0 if ok else 1032,
          "ResultDesc": "ok" if ok else "Request cancelled by user"}
    if ok:
        cb["CallbackMetadata"] = {"Item": [{"Name": "Amount", "Value": amount},
                                           {"Name": "MpesaReceiptNumber", "Value": receipt},
                                           {"Name": "PhoneNumber", "Value": 254712345678}]}
    return {"Body": {"stkCallback": cb}}


class ShopTests(unittest.TestCase):
    def setUp(self):
        self.app = App(make_cfg(), db=DB(":memory:"))
        self.shop = self.app.shop
        self.app.db.run("UPDATE packages SET delivery='auto'")

    def pkg(self, cat):
        return self.shop.packages(cat)[0]

    def test_phone_normalisation(self):
        self.assertEqual(normalize_phone("0712 345 678"), "254712345678")
        self.assertEqual(normalize_phone("+254110000000"), "254110000000")
        self.assertEqual(normalize_phone("712345678"), "254712345678")
        self.assertIsNone(normalize_phone("0812345678"))
        self.assertIsNone(normalize_phone("hello"))

    def test_data_purchase_gives_voucher_and_router_user(self):
        p = self.pkg("data")
        ref = self.shop.create_order(p["id"], "0712345678")
        o = self.shop.order(ref)
        self.shop.handle_callback(callback(o["checkout_id"], amount=p["price"]))
        o = self.shop.order(ref)
        self.assertEqual(o["status"], "fulfilled")
        code = self.shop.order_vouchers(o["id"])[0]["code"]
        self.assertIn(code, self.shop.router.users)
        self.assertTrue(any(code in m[2] for m in self.shop.telco.sent if m[0] == "sms"))
        v = self.shop.activate_data(code)
        self.assertIsNotNone(v["expires_at"])

    def test_duplicate_callback_delivers_once(self):
        p = self.pkg("airtime")
        ref = self.shop.create_order(p["id"], "0712345678", "0799000111")
        cid = self.shop.order(ref)["checkout_id"]
        for _ in range(3):
            self.shop.handle_callback(callback(cid, amount=p["price"]))
        airtime = [m for m in self.shop.telco.sent if m[0] == "airtime"]
        self.assertEqual(airtime, [("airtime", "254799000111", p["amount"])])

    def test_data_bought_for_another_number(self):
        p = self.pkg("data")
        ref = self.shop.create_order(p["id"], "0712345678", "0799000111")
        o = self.shop.order(ref)
        self.assertEqual((o["phone"], o["recipient"]), ("254712345678", "254799000111"))
        self.shop.handle_callback(callback(o["checkout_id"], amount=p["price"]))
        code = self.shop.order_vouchers(o["id"])[0]["code"]
        sms = {m[1]: m[2] for m in self.shop.telco.sent if m[0] == "sms"}
        self.assertIn(code, sms["254799000111"])          # the friend gets the code
        self.assertIn("for 254799000111", sms["254712345678"])  # payer gets a receipt
        with self.assertRaises(UserError):
            self.shop.create_order(p["id"], "0712345678", "12345")

    def test_underpayment_and_cancel_fail(self):
        p = self.pkg("data")
        r1 = self.shop.create_order(p["id"], "0712345678")
        self.shop.handle_callback(callback(self.shop.order(r1)["checkout_id"], amount=p["price"] - 1))
        self.assertEqual(self.shop.order(r1)["status"], "failed")
        r2 = self.shop.create_order(p["id"], "0712345678")
        self.shop.handle_callback(callback(self.shop.order(r2)["checkout_id"], ok=False))
        self.assertEqual(self.shop.order(r2)["status"], "failed")
        self.assertEqual(self.shop.router.users, {})

    def test_reused_receipt_rejected(self):
        p = self.pkg("data")
        r1 = self.shop.create_order(p["id"], "0712345678")
        r2 = self.shop.create_order(p["id"], "0712345678")
        self.shop.handle_callback(callback(self.shop.order(r1)["checkout_id"], amount=p["price"], receipt="R1"))
        self.shop.handle_callback(callback(self.shop.order(r2)["checkout_id"], amount=p["price"], receipt="R1"))
        self.assertEqual(self.shop.order(r2)["status"], "failed")

    def test_sms_bundle_decrements_and_refunds_on_failure(self):
        p = self.pkg("sms")
        ref = self.shop.create_order(p["id"], "0712345678")
        o = self.shop.order(ref)
        self.shop.handle_callback(callback(o["checkout_id"], amount=p["price"]))
        code = self.shop.order_vouchers(o["id"])[0]["code"]
        left = self.shop.send_sms(code, "0799000111", "hello")
        self.assertEqual(left, p["amount"] - 1)

        def boom(*a):
            raise ProviderError("down")
        self.shop.telco.send_sms = boom
        with self.assertRaises(UserError):
            self.shop.send_sms(code, "0799000111", "hello")
        self.assertEqual(self.shop.voucher(code)["balance"], p["amount"] - 1)

    def test_failed_delivery_is_retried(self):
        p = self.pkg("airtime")
        ref = self.shop.create_order(p["id"], "0712345678")
        real = self.shop.telco.send_airtime
        self.shop.telco.send_airtime = lambda *a: (_ for _ in ()).throw(ProviderError("down"))
        self.shop.handle_callback(callback(self.shop.order(ref)["checkout_id"], amount=p["price"]))
        self.assertEqual(self.shop.order(ref)["status"], "paid")
        self.shop.telco.send_airtime = real
        self.assertTrue(self.shop.fulfil(ref))
        self.assertEqual(self.shop.order(ref)["status"], "fulfilled")

    def test_bad_inputs(self):
        with self.assertRaises(UserError):
            self.shop.create_order(self.pkg("data")["id"], "123")
        with self.assertRaises(UserError):
            self.shop.create_order(9999, "0712345678")
        with self.assertRaises(UserError):
            self.shop.activate_data("NOPE")

    def test_parse_callback(self):
        d = parse_callback(callback("abc", amount=10, receipt="X1"))
        self.assertEqual((d["checkout_id"], d["result_code"], d["amount"], d["receipt"]), ("abc", 0, 10, "X1"))

    def test_printed_vouchers(self):
        codes = self.shop.make_vouchers(self.pkg("data")["id"], 3)
        self.assertEqual(len(set(codes)), 3)
        with self.assertRaises(UserError):
            self.shop.make_vouchers(self.pkg("airtime")["id"], 1)


class ManualDeliveryTests(unittest.TestCase):
    """Owner sends packages from their own Safaricom line."""

    def setUp(self):
        cfg = make_cfg()
        cfg["owner_phone"] = "0700111222"
        self.app = App(cfg, db=DB(":memory:"))
        self.shop = self.app.shop

    def pay(self, cat, recipient=None):
        p = self.shop.packages(cat)[0]
        ref = self.shop.create_order(p["id"], "0712345678", recipient)
        self.shop.handle_callback(callback(self.shop.order(ref)["checkout_id"], amount=p["price"], receipt="RCPT" + ref))
        return ref, p

    def test_paid_order_waits_for_owner_with_dial_code(self):
        ref, p = self.pay("airtime", "0799000111")
        self.assertEqual(self.shop.order(ref)["status"], "awaiting")
        self.assertEqual(self.shop.telco.sent[0][0:2], ("sms", "254700111222"))   # owner alerted
        self.assertNotIn("airtime", [m[0] for m in self.shop.telco.sent])          # nothing sent automatically
        [w] = self.shop.awaiting()
        self.assertEqual(w["dial"], f"*140*{p['amount']}*0799000111#")
        self.assertTrue(self.shop.mark_sent(ref))
        self.assertFalse(self.shop.mark_sent(ref))     # can't mark twice
        self.assertEqual(self.shop.order(ref)["status"], "fulfilled")
        to = {m[1] for m in self.shop.telco.sent if m[0] == "sms"}
        self.assertTrue({"254799000111", "254712345678"} <= to)
        self.assertEqual(self.shop.awaiting(), [])

    def test_problem_then_refund(self):
        ref, _ = self.pay("data")
        self.assertTrue(self.shop.mark_problem(ref, "network down"))
        self.assertEqual(self.shop.order(ref)["status"], "refund")
        self.assertFalse(self.shop.mark_sent(ref))
        self.assertTrue(self.shop.mark_refunded(ref))
        self.assertEqual(self.shop.order(ref)["status"], "failed")

    def test_unpaid_order_never_reaches_owner(self):
        p = self.shop.packages("sms")[0]
        ref = self.shop.create_order(p["id"], "0712345678")
        self.shop.handle_callback(callback(self.shop.order(ref)["checkout_id"], ok=False))
        self.assertEqual(self.shop.awaiting(), [])
        self.assertEqual(self.shop.telco.sent, [])

    def test_custom_dial_code(self):
        p = self.shop.packages("data")[0]
        self.app.db.run("UPDATE packages SET ussd='*544*{amount}*{phone0}#' WHERE id=?", (p["id"],))
        self.pay("data", "0799000111")
        self.assertEqual(self.shop.awaiting()[0]["dial"], f"*544*{p['amount']}*0799000111#")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


class WebTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = App(make_cfg(), db=DB(":memory:"))
        cls.app.db.run("UPDATE packages SET delivery='auto'")
        cls.app.buy_limit = RateLimiter(1000, 300)   # tests make many purchases from one address
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(cls.app))
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def setUp(self):
        self.jar = http.cookiejar.CookieJar()
        self.opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.jar), _NoRedirect)

    def req(self, path, data=None, raw=None):
        body = raw if raw is not None else (urllib.parse.urlencode(data).encode() if data is not None else None)
        try:
            r = self.opener.open(urllib.request.Request(self.base + path, data=body))
            return r.status, r.headers, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.headers, e.read().decode()

    def test_shop_flow(self):
        s, _, body = self.req("/")
        self.assertEqual(s, 200)
        self.assertIn("PRUDEN", body)
        pid = self.app.shop.packages("data")[0]["id"]
        s, h, _ = self.req("/buy", {"p": pid, "phone": "0712345678"})
        self.assertEqual(s, 303)
        ref = h["Location"].split("/")[-1]
        s, _, body = self.req(f"/order/{ref}")
        self.assertIn("Approve payment", body)
        self.req(f"/mock/pay/{ref}", {"ok": "1"})
        s, _, body = self.req(f"/order/{ref}")
        code = re.search(r'class="code">([A-Z0-9]+)<', body).group(1)
        s, _, body = self.req("/wifi", {"code": code, "link-login-only": "http://10.5.50.1/login", "dst": ""})
        self.assertIn('action="http://10.5.50.1/login"', body)
        s, _, body = self.req("/check?code=" + code)
        self.assertIn("Balance", body)

    def test_buy_invalid_phone_shows_error(self):
        pid = self.app.shop.packages("data")[0]["id"]
        s, _, body = self.req("/buy", {"p": pid, "phone": "abc"})
        self.assertEqual(s, 400)
        self.assertIn("valid", body)

    def test_callback_requires_token(self):
        s, _, _ = self.req("/mpesa/callback/wrong", raw=json.dumps(callback("x")).encode())
        self.assertEqual(s, 403)
        s, _, body = self.req("/mpesa/callback/tok123", raw=b"not json")
        self.assertEqual(s, 200)

    def test_admin_requires_login_and_csrf(self):
        s, h, _ = self.req("/admin")
        self.assertEqual(s, 303)
        self.req("/admin/setup", {"password": "supersecret", "password2": "supersecret"})
        s, _, _ = self.req("/admin/login", {"password": "wrong"})
        self.assertEqual(s, 401)
        s, h, _ = self.req("/admin/login", {"password": "supersecret"})
        self.assertEqual(h["Location"], "/admin")
        s, _, body = self.req("/admin/packages")
        self.assertEqual(s, 200)
        csrf = re.search(r'name="csrf" value="([^"]+)"', body).group(1)
        s, _, _ = self.req("/admin/packages/add", {"category": "data", "name": "X", "amount": 1, "price": 1, "hours": 1})
        self.assertEqual(s, 403)
        s, _, _ = self.req("/admin/packages/add", {"csrf": csrf, "category": "data", "name": "Night 2GB",
                                                   "amount": 2048, "price": 30, "hours": 8})
        self.assertEqual(s, 303)
        self.assertTrue(any(p["name"] == "Night 2GB" for p in self.app.shop.packages()))
        s, _, body = self.req("/admin/vouchers", {"csrf": csrf, "p": self.app.shop.packages("sms")[0]["id"], "count": 2})
        self.assertEqual(body.count('class="voucher"'), 2)

    def test_deliveries_page(self):
        self.req("/admin/setup", {"password": "supersecret", "password2": "supersecret"})
        self.req("/admin/login", {"password": "supersecret"})
        p = self.app.shop.packages("airtime")[0]
        self.app.db.run("UPDATE packages SET delivery='manual' WHERE id=?", (p["id"],))
        _, h, _ = self.req("/buy", {"p": p["id"], "phone": "0712345678", "recipient": "0799000111"})
        ref = h["Location"].split("/")[-1]
        self.req(f"/mock/pay/{ref}", {"ok": "1"})
        s, _, body = self.req("/admin/deliveries")
        self.assertIn(f'href="tel:*140*{p["amount"]}*0799000111%23"', body)
        self.assertIn("0799000111", body)
        csrf = re.search(r'name="csrf" value="([^"]+)"', body).group(1)
        self.req(f"/admin/deliveries/sent/{ref}", {"csrf": csrf})
        self.assertEqual(self.app.shop.order(ref)["status"], "fulfilled")
        self.app.db.run("UPDATE packages SET delivery='auto' WHERE id=?", (p["id"],))

    def api(self, method, path, body=None, headers=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.base + path, data=data, method=method,
                                     headers={"Content-Type": "application/json", **(headers or {})})
        try:
            r = self.opener.open(req)
            return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read())

    def test_json_api_purchase_flow(self):
        s, data = self.api("GET", "/api/packages")
        self.assertEqual(s, 200)
        self.assertTrue(data["testMode"])
        pkg = next(p for p in data["packages"] if p["category"] == "data")
        self.assertIn("display", pkg)
        s, data = self.api("POST", "/api/orders", {"packageId": pkg["id"], "phone": "0712345678",
                                                   "recipient": "0799000111"})
        self.assertEqual(s, 201)
        order = data["order"]
        self.assertEqual((order["status"], order["recipient"]), ("pending", "254799000111"))
        s, data = self.api("POST", f"/api/orders/{order['ref']}/simulate", {"approve": True})
        self.assertEqual(data["order"]["status"], "fulfilled")
        self.assertEqual(len(data["order"]["codes"]), 1)
        s, data = self.api("GET", f"/api/orders/{order['ref']}")
        self.assertEqual(data["order"]["codes"], self.api("GET", f"/api/orders/{order['ref']}")[1]["order"]["codes"])

    def test_json_api_errors(self):
        self.assertEqual(self.api("POST", "/api/orders", {"packageId": 1, "phone": "abc"})[0], 400)
        self.assertEqual(self.api("POST", "/api/orders", {"packageId": "x", "phone": "0712345678"})[0], 400)
        self.assertEqual(self.api("GET", "/api/orders/NOPE")[0], 404)
        self.assertEqual(self.api("GET", "/api/nothing")[0], 404)
        req = urllib.request.Request(self.base + "/api/orders", data=b"[1,2]", method="POST")
        with self.assertRaises(urllib.error.HTTPError) as cm:
            self.opener.open(req)
        self.assertEqual(cm.exception.code, 400)

    def test_json_api_cancel(self):
        pid = self.app.shop.packages("sms")[0]["id"]
        order = self.api("POST", "/api/orders", {"packageId": pid, "phone": "0712345678"})[1]["order"]
        s, data = self.api("POST", f"/api/orders/{order['ref']}/simulate", {"approve": False})
        self.assertEqual(data["order"]["status"], "failed")

    def test_escaping(self):
        s, _, body = self.req("/check?code=%3Cscript%3E")
        self.assertNotIn("<script>", body)


if __name__ == "__main__":
    unittest.main()
