"""M-Pesa Daraja STK Push ("Lipa Na M-Pesa Online") for a Buy Goods till.

mock       - no network; the order page shows Approve/Decline buttons to simulate the phone prompt
sandbox    - Safaricom test environment (https://developer.safaricom.co.ke)
production - real money; needs Go-Live credentials for your till
"""
import base64
import datetime
import threading
import time
import uuid

from . import http

BASE = {"sandbox": "https://sandbox.safaricom.co.ke", "production": "https://api.safaricom.co.ke"}
EAT = datetime.timezone(datetime.timedelta(hours=3))


class MpesaError(Exception):
    pass


class Mpesa:
    def __init__(self, cfg):
        self.cfg = cfg
        self.mode = cfg["mpesa_mode"]
        if self.mode not in ("mock", "sandbox", "production"):
            raise ValueError(f"unknown mpesa_mode {self.mode!r}")
        self._token = None
        self._token_exp = 0
        self._lock = threading.Lock()

    @property
    def base(self):
        return BASE[self.mode]

    def _access_token(self):
        with self._lock:
            if self._token and time.time() < self._token_exp:
                return self._token
            try:
                r = http.request("GET", self.base + "/oauth/v1/generate?grant_type=client_credentials",
                                 basic=(self.cfg["mpesa_consumer_key"], self.cfg["mpesa_consumer_secret"]))
            except http.HTTPError as e:
                raise MpesaError(f"auth failed: {e}") from None
            self._token = r["access_token"]
            self._token_exp = time.time() + int(r.get("expires_in", 3599)) - 60
            return self._token

    def _password(self):
        ts = datetime.datetime.now(EAT).strftime("%Y%m%d%H%M%S")
        raw = f"{self.cfg['mpesa_shortcode']}{self.cfg['mpesa_passkey']}{ts}"
        return base64.b64encode(raw.encode()).decode(), ts

    def stk_push(self, phone, amount, ref, callback_url, desc="PRUDEN NETWORK"):
        """Send the PIN prompt to the customer's phone. Returns CheckoutRequestID."""
        if self.mode == "mock":
            return "MOCK-" + uuid.uuid4().hex[:16]
        password, ts = self._password()
        # The sandbox test shortcode is a paybill; real tills use Buy Goods.
        is_till = self.mode == "production"
        body = {
            "BusinessShortCode": self.cfg["mpesa_shortcode"],
            "Password": password,
            "Timestamp": ts,
            "TransactionType": "CustomerBuyGoodsOnline" if is_till else "CustomerPayBillOnline",
            "Amount": int(amount),
            "PartyA": phone,
            "PartyB": self.cfg["mpesa_till"] if is_till else self.cfg["mpesa_shortcode"],
            "PhoneNumber": phone,
            "CallBackURL": callback_url,
            "AccountReference": ref[:12],
            "TransactionDesc": desc[:13],
        }
        try:
            r = http.request("POST", self.base + "/mpesa/stkpush/v1/processrequest", json_body=body,
                             headers={"Authorization": "Bearer " + self._access_token()})
        except http.HTTPError as e:
            raise MpesaError(f"STK push failed: {e}") from None
        if str(r.get("ResponseCode")) != "0":
            raise MpesaError(r.get("errorMessage") or r.get("ResponseDescription") or str(r))
        return r["CheckoutRequestID"]

    def query(self, checkout_id):
        """Ask Safaricom for the result of an STK push.
        Returns ('paid'|'failed'|'pending', description)."""
        if self.mode == "mock":
            return "pending", "mock mode"
        password, ts = self._password()
        try:
            r = http.request("POST", self.base + "/mpesa/stkpushquery/v1/query",
                             json_body={"BusinessShortCode": self.cfg["mpesa_shortcode"], "Password": password,
                                        "Timestamp": ts, "CheckoutRequestID": checkout_id},
                             headers={"Authorization": "Bearer " + self._access_token()})
        except http.HTTPError as e:
            # Daraja returns 500 "transaction is being processed" while the customer is still typing the PIN.
            return "pending", str(e)
        code = str(r.get("ResultCode", ""))
        if code == "0":
            return "paid", r.get("ResultDesc", "")
        if code == "":
            return "pending", str(r)
        return "failed", r.get("ResultDesc", code)


def parse_callback(payload):
    """Turn Safaricom's callback JSON into a flat dict."""
    cb = payload["Body"]["stkCallback"]
    out = {
        "checkout_id": cb["CheckoutRequestID"],
        "result_code": int(cb["ResultCode"]),
        "result_desc": cb.get("ResultDesc", ""),
        "amount": None, "receipt": None, "phone": None,
    }
    for item in cb.get("CallbackMetadata", {}).get("Item", []):
        name, value = item.get("Name"), item.get("Value")
        if name == "Amount":
            out["amount"] = int(float(value))
        elif name == "MpesaReceiptNumber":
            out["receipt"] = str(value)
        elif name == "PhoneNumber":
            out["phone"] = str(value)
    return out
