"""Business logic: orders, payment confirmation, delivery, vouchers."""
import logging
import threading
import time

from . import mpesa as mp
from .db import now
from .providers import ProviderError
from .util import fmt_amount, local_phone, new_code, new_ref, normalize_phone

# Safaricom menus used when YOU deliver from your own line. Edit per package in Admin > Packages.
#   {amount} = package amount   {phone0} = 07XXXXXXXX   {phone} = 2547XXXXXXXX
DEFAULT_USSD = {"airtime": "*140*{amount}*{phone0}#", "data": "*544#", "sms": "*544#"}


def ussd_for(pkg, recipient):
    template = pkg["ussd"] or DEFAULT_USSD[pkg["category"]]
    return (template.replace("{amount}", str(pkg["amount"]))
            .replace("{phone0}", local_phone(recipient)).replace("{phone}", recipient))

log = logging.getLogger("pruden.services")
PENDING_TIMEOUT = 10 * 60   # give up on an unpaid order after 10 minutes


class UserError(Exception):
    """A problem to show to the customer."""


class Shop:
    def __init__(self, cfg, db, mpesa, telco, router):
        self.cfg, self.db, self.mpesa, self.telco, self.router = cfg, db, mpesa, telco, router

    # ---------- catalogue ----------
    def packages(self, category=None, include_inactive=False):
        sql = "SELECT * FROM packages WHERE 1=1"
        args = []
        if not include_inactive:
            sql += " AND active=1"
        if category:
            sql += " AND category=?"
            args.append(category)
        return self.db.all(sql + " ORDER BY category, sort, price", args)

    def package(self, pid):
        return self.db.one("SELECT * FROM packages WHERE id=?", (pid,))

    # ---------- buying ----------
    def callback_url(self):
        return f"{self.cfg['public_url'].rstrip('/')}/mpesa/callback/{self.cfg['callback_token']}"

    def create_order(self, package_id, phone, recipient=None):
        pkg = self.package(package_id)
        if not pkg or not pkg["active"]:
            raise UserError("That package is not available.")
        payer = normalize_phone(phone)
        if not payer:
            raise UserError("Enter a valid Safaricom M-Pesa number, e.g. 0712345678.")
        to = payer
        if recipient and recipient.strip():
            to = normalize_phone(recipient)
            if not to:
                raise UserError("The number you are buying for is not valid.")
        ref = new_ref()
        t = now()
        self.db.run("INSERT INTO orders(ref,phone,recipient,package_id,amount,status,created_at,updated_at) "
                    "VALUES (?,?,?,?,?, 'pending', ?, ?)", (ref, payer, to, pkg["id"], pkg["price"], t, t))
        try:
            checkout = self.mpesa.stk_push(payer, pkg["price"], ref, self.callback_url(),
                                           desc=self.cfg["business_name"])
        except mp.MpesaError as e:
            log.error("STK push failed for %s: %s", ref, e)
            self._set(ref, "failed", "Could not reach M-Pesa. Please try again.")
            raise UserError("Could not send the M-Pesa prompt. Please try again shortly.") from None
        self.db.run("UPDATE orders SET checkout_id=?, updated_at=? WHERE ref=?", (checkout, now(), ref))
        return ref

    def order(self, ref):
        return self.db.one("SELECT o.*, p.name AS pkg_name, p.category, p.amount AS pkg_amount, "
                           "p.validity_hours FROM orders o JOIN packages p ON p.id=o.package_id "
                           "WHERE o.ref=?", (ref,))

    def order_vouchers(self, order_id):
        return self.db.all("SELECT * FROM vouchers WHERE order_id=?", (order_id,))

    def _set(self, ref, status, note=""):
        self.db.run("UPDATE orders SET status=?, note=?, updated_at=? WHERE ref=?", (status, note, now(), ref))

    # ---------- payment results ----------
    def handle_callback(self, payload):
        """Process Safaricom's callback. Safe to receive twice."""
        res = mp.parse_callback(payload)
        return self.apply_result(res["checkout_id"], res["result_code"] == 0, res["result_desc"],
                                 amount=res["amount"], receipt=res["receipt"])

    def apply_result(self, checkout_id, success, desc="", amount=None, receipt=None):
        with self.db.tx() as db:
            o = db.one("SELECT * FROM orders WHERE checkout_id=?", (checkout_id,))
            if not o:
                log.warning("callback for unknown checkout %s", checkout_id)
                return None
            if o["status"] != "pending":
                return o["ref"]          # already handled (duplicate callback)
            if not success:
                db.run("UPDATE orders SET status='failed', note=?, updated_at=? WHERE id=?",
                       (desc or "Payment cancelled", now(), o["id"]))
                return o["ref"]
            if amount is not None and amount < o["amount"]:
                db.run("UPDATE orders SET status='failed', note=?, updated_at=? WHERE id=?",
                       (f"Underpaid: got {amount}, expected {o['amount']}", now(), o["id"]))
                return o["ref"]
            if receipt and db.one("SELECT 1 FROM orders WHERE receipt=?", (receipt,)):
                db.run("UPDATE orders SET status='failed', note='Receipt already used', updated_at=? "
                       "WHERE id=?", (now(), o["id"]))
                return o["ref"]
            db.run("UPDATE orders SET status='paid', receipt=?, note='', updated_at=? WHERE id=?",
                   (receipt, now(), o["id"]))
        self.fulfil(o["ref"])
        return o["ref"]

    # ---------- delivery ----------
    def fulfil(self, ref):
        """Deliver a paid order. Re-runnable from the admin page if delivery failed."""
        with self.db.tx() as db:
            o = db.one("SELECT * FROM orders WHERE ref=?", (ref,))
            if not o or o["status"] != "paid":
                return False
            # claim it so two threads never deliver the same order
            db.run("UPDATE orders SET status='delivering', updated_at=? WHERE id=?", (now(), o["id"]))
        pkg = self.package(o["package_id"])
        if pkg["delivery"] == "manual":
            self._set(ref, "awaiting")
            self._alert_owner(o, pkg)
            return True
        try:
            msg = self._deliver(o, pkg)
        except ProviderError as e:
            log.error("delivery failed for %s: %s", ref, e)
            self._set(ref, "paid", f"Delivery failed, will retry: {e}")
            return False
        self._set(ref, "fulfilled")
        # The code goes to the person it was bought for; the payer also gets a short receipt.
        notices = [(o["recipient"], msg)]
        if o["recipient"] != o["phone"]:
            notices.append((o["phone"], f"{self.cfg['business_name']}: you bought {pkg['name']} for "
                                        f"{o['recipient']}. Ref {o['ref']}. Thank you."))
        for phone, text in notices:
            try:
                self.telco.send_sms(phone, text)
            except ProviderError as e:
                log.warning("SMS to %s failed for %s: %s", phone, ref, e)
        return True

    # ---------- manual delivery (owner sends from own Safaricom line) ----------
    def _alert_owner(self, o, pkg):
        owner = normalize_phone(self.cfg.get("owner_phone", ""))
        if not owner:
            return
        text = (f"PRUDEN: PAID KES {o['amount']} ({o['receipt'] or 'confirmed'}). Send {pkg['name']} to "
                f"{local_phone(o['recipient'])}. Dial {ussd_for(pkg, o['recipient'])} then mark done: "
                f"{self.cfg['public_url'].rstrip('/')}/admin/deliveries")
        try:
            self.telco.send_sms(owner, text)
        except ProviderError as e:
            log.warning("owner alert failed for %s: %s", o["ref"], e)

    def awaiting(self):
        rows = self.db.all("SELECT o.*, p.name AS pkg_name, p.category, p.amount AS pkg_amount, p.ussd, "
                           "p.delivery FROM orders o JOIN packages p ON p.id=o.package_id "
                           "WHERE o.status='awaiting' ORDER BY o.id")
        out = []
        for r in rows:
            d = dict(r)
            d["dial"] = ussd_for({"ussd": r["ussd"], "category": r["category"], "amount": r["pkg_amount"]},
                                 r["recipient"])
            out.append(d)
        return out

    def mark_sent(self, ref):
        with self.db.tx() as db:
            o = db.one("SELECT * FROM orders WHERE ref=? AND status='awaiting'", (ref,))
            if not o:
                return False
            db.run("UPDATE orders SET status='fulfilled', note='Sent by owner', updated_at=? WHERE id=?",
                   (now(), o["id"]))
        pkg = self.package(o["package_id"])
        name = self.cfg["business_name"]
        notices = [(o["recipient"], f"{name}: {pkg['name']} has been sent to your line. Ref {o['ref']}. Thank you.")]
        if o["recipient"] != o["phone"]:
            notices.append((o["phone"], f"{name}: {pkg['name']} has been sent to {local_phone(o['recipient'])}. "
                                        f"Ref {o['ref']}."))
        for phone, text in notices:
            try:
                self.telco.send_sms(phone, text)
            except ProviderError as e:
                log.warning("SMS to %s failed for %s: %s", phone, ref, e)
        return True

    def mark_problem(self, ref, reason=""):
        cur = self.db.run("UPDATE orders SET status='refund', note=?, updated_at=? WHERE ref=? AND status='awaiting'",
                          ("Refund due: " + (reason.strip() or "could not send"), now(), ref))
        return cur.rowcount == 1

    def mark_refunded(self, ref):
        cur = self.db.run("UPDATE orders SET status='failed', note='Refunded by owner', updated_at=? "
                          "WHERE ref=? AND status='refund'", (now(), ref))
        return cur.rowcount == 1

    def _deliver(self, o, pkg):
        name = self.cfg["business_name"]
        if pkg["category"] == "airtime":
            self.telco.send_airtime(o["recipient"], pkg["amount"])
            return f"{name}: KES {pkg['amount']} airtime sent to {o['recipient']}. Ref {o['ref']}."
        code = self._new_voucher(o["id"], pkg)
        if pkg["category"] == "data":
            self.router.add_user(code, pkg["amount"], pkg["validity_hours"])
            return (f"{name}: your {fmt_amount(pkg)} Wi-Fi code is {code}. Connect to {name} Wi-Fi "
                    f"and enter the code. Ref {o['ref']}.")
        return (f"{name}: your {fmt_amount(pkg)} code is {code}. Send messages at our site. "
                f"Ref {o['ref']}.")

    def _new_voucher(self, order_id, pkg, kind=None):
        kind = kind or pkg["category"]
        existing = order_id and self.db.one("SELECT code FROM vouchers WHERE order_id=?", (order_id,))
        if existing:
            return existing["code"]
        t = now()
        # SMS bundles start their validity now; data starts at first login.
        expires = t + pkg["validity_hours"] * 3600 if kind == "sms" and pkg["validity_hours"] else None
        for _ in range(5):
            code = new_code()
            try:
                self.db.run("INSERT INTO vouchers(code,order_id,package_id,kind,balance,created_at,expires_at) "
                            "VALUES (?,?,?,?,?,?,?)", (code, order_id, pkg["id"], kind, pkg["amount"], t, expires))
                return code
            except Exception:  # extremely unlikely code collision
                continue
        raise ProviderError("could not create voucher code")

    def make_vouchers(self, package_id, count):
        """Admin: print vouchers to sell for cash (no M-Pesa)."""
        pkg = self.package(package_id)
        if not pkg or pkg["category"] == "airtime":
            raise UserError("Choose a data or SMS package.")
        codes = []
        for _ in range(max(1, min(int(count), 500))):
            code = self._new_voucher(None, pkg)
            if pkg["category"] == "data":
                self.router.add_user(code, pkg["amount"], pkg["validity_hours"])
            codes.append(code)
        return codes

    # ---------- vouchers ----------
    def voucher(self, code):
        return self.db.one("SELECT v.*, p.name AS pkg_name, p.validity_hours FROM vouchers v "
                           "JOIN packages p ON p.id=v.package_id WHERE v.code=?",
                           ((code or "").strip().upper(),))

    def voucher_valid(self, v):
        if not v or v["balance"] <= 0:
            return False
        return not (v["expires_at"] and v["expires_at"] < now())

    def activate_data(self, code):
        """Called when a customer logs in with a Wi-Fi code; starts its validity clock."""
        v = self.voucher(code)
        if not v or v["kind"] != "data" or not self.voucher_valid(v):
            raise UserError("That code is not valid or has expired.")
        if not v["activated_at"]:
            t = now()
            exp = t + v["validity_hours"] * 3600 if v["validity_hours"] else None
            self.db.run("UPDATE vouchers SET activated_at=?, expires_at=? WHERE code=?", (t, exp, v["code"]))
        return self.voucher(code)

    def send_sms(self, code, to, message):
        message = (message or "").strip()
        if not message:
            raise UserError("Type a message.")
        if len(message) > 160:
            raise UserError("Messages can be at most 160 characters.")
        phone = normalize_phone(to)
        if not phone:
            raise UserError("Enter a valid recipient number.")
        code = (code or "").strip().upper()
        with self.db.tx() as db:
            v = db.one("SELECT * FROM vouchers WHERE code=? AND kind='sms'", (code,))
            if not self.voucher_valid(v):
                raise UserError("That SMS code is not valid, is used up, or has expired.")
            db.run("UPDATE vouchers SET balance=balance-1 WHERE code=?", (code,))
        try:
            self.telco.send_sms(phone, message)
        except ProviderError as e:
            self.db.run("UPDATE vouchers SET balance=balance+1 WHERE code=?", (code,))
            self.db.run("INSERT INTO sms_log(voucher,recipient,message,status,created_at) VALUES (?,?,?,?,?)",
                        (code, phone, message, f"failed: {e}", now()))
            raise UserError("Message could not be sent; your SMS was not deducted.") from None
        self.db.run("INSERT INTO sms_log(voucher,recipient,message,status,created_at) VALUES (?,?,?,?,?)",
                    (code, phone, message, "sent", now()))
        return self.voucher(code)["balance"]

    # ---------- background checks ----------
    def reconcile_once(self):
        """Catch payments whose callback never arrived, retry failed deliveries, expire stale orders."""
        t = now()
        for o in self.db.all("SELECT * FROM orders WHERE status='pending' AND checkout_id IS NOT NULL "
                             "AND created_at < ?", (t - 45,)):
            state, desc = self.mpesa.query(o["checkout_id"])
            if state == "paid":
                # the query API gives no receipt number; record that it was confirmed by query
                self.apply_result(o["checkout_id"], True, desc, receipt=None)
            elif state == "failed":
                self.apply_result(o["checkout_id"], False, desc)
            elif o["created_at"] < t - PENDING_TIMEOUT:
                self.apply_result(o["checkout_id"], False, "No payment received in time")
        # deliveries that crashed mid-way, or failed and should be retried
        self.db.run("UPDATE orders SET status='paid' WHERE status='delivering' AND updated_at < ?", (t - 300,))
        for o in self.db.all("SELECT ref FROM orders WHERE status='paid' AND updated_at < ?", (t - 60,)):
            self.fulfil(o["ref"])

    def start_background(self, interval=30):
        def loop():
            while True:
                time.sleep(interval)
                try:
                    self.reconcile_once()
                except Exception:
                    log.exception("reconcile failed")
        threading.Thread(target=loop, daemon=True, name="reconcile").start()

    # ---------- reports ----------
    def stats(self):
        q = self.db.one
        day = now() - 86400
        return {
            "sales_today": q("SELECT COALESCE(SUM(amount),0) s FROM orders WHERE status='fulfilled' "
                             "AND created_at>?", (day,))["s"],
            "sales_total": q("SELECT COALESCE(SUM(amount),0) s FROM orders WHERE status='fulfilled'")["s"],
            "orders_today": q("SELECT COUNT(*) c FROM orders WHERE created_at>?", (day,))["c"],
            "needs_attention": q("SELECT COUNT(*) c FROM orders WHERE status IN ('paid','delivering')")["c"],
            "awaiting": q("SELECT COUNT(*) c FROM orders WHERE status='awaiting'")["c"],
            "refunds": q("SELECT COUNT(*) c FROM orders WHERE status='refund'")["c"],
            "active_vouchers": q("SELECT COUNT(*) c FROM vouchers WHERE balance>0 AND "
                                 "(expires_at IS NULL OR expires_at>?)", (now(),))["c"],
        }
