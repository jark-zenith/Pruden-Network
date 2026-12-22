"""Delivery back-ends: airtime + SMS (Africa's Talking) and hotspot router (MikroTik)."""
import json
import logging

from . import http

log = logging.getLogger("pruden.providers")


class ProviderError(Exception):
    pass


class Telco:
    """Airtime top-up and SMS sending."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.mode = cfg["provider"]
        sandbox = cfg["at_username"] == "sandbox"
        self.base = "https://api.sandbox.africastalking.com" if sandbox else "https://api.africastalking.com"
        self.sent = []  # mock mode record, handy for tests

    def _post(self, path, form):
        try:
            return http.request("POST", self.base + path, form=form,
                                headers={"apiKey": self.cfg["at_api_key"]})
        except http.HTTPError as e:
            raise ProviderError(str(e)) from None

    def send_airtime(self, phone, kes):
        if self.mode == "mock":
            self.sent.append(("airtime", phone, kes))
            log.info("[mock] airtime KES %s -> %s", kes, phone)
            return "mock-ok"
        r = self._post("/version1/airtime/send", {
            "username": self.cfg["at_username"],
            "recipients": json.dumps([{"phoneNumber": "+" + phone, "currencyCode": "KES", "amount": kes}]),
        })
        responses = r.get("responses") or []
        if not responses or responses[0].get("status") not in ("Sent", "Success"):
            raise ProviderError(r.get("errorMessage") or str(r))
        return responses[0].get("requestId", "sent")

    def send_sms(self, phone, message):
        if self.mode == "mock":
            self.sent.append(("sms", phone, message))
            log.info("[mock] sms -> %s: %s", phone, message)
            return "mock-ok"
        form = {"username": self.cfg["at_username"], "to": "+" + phone, "message": message}
        if self.cfg["at_sender_id"]:
            form["from"] = self.cfg["at_sender_id"]
        r = self._post("/version1/messaging", form)
        recips = r.get("SMSMessageData", {}).get("Recipients", [])
        if not recips or recips[0].get("status") != "Success":
            raise ProviderError(str(r.get("SMSMessageData", r)))
        return recips[0].get("messageId", "sent")


class Router:
    """Creates hotspot logins on a MikroTik router (RouterOS 7 REST API)."""

    def __init__(self, cfg):
        self.cfg = cfg
        self.mode = cfg["router"]
        self.users = {}  # mock mode

    def add_user(self, code, mb, hours):
        if self.mode == "mock":
            self.users[code] = (mb, hours)
            log.info("[mock] hotspot user %s: %s MB, %s h", code, mb, hours)
            return
        body = {
            "name": code,
            "password": code,
            "profile": self.cfg["mikrotik_profile"],
            "limit-bytes-total": str(mb * 1024 * 1024),
            "comment": "PRUDEN NETWORK voucher",
        }
        if hours:
            body["limit-uptime"] = f"{hours}h"
        try:
            http.request("PUT", self.cfg["mikrotik_url"].rstrip("/") + "/rest/ip/hotspot/user",
                         json_body=body, basic=(self.cfg["mikrotik_user"], self.cfg["mikrotik_password"]),
                         timeout=10)
        except http.HTTPError as e:
            raise ProviderError(f"router: {e}") from None
