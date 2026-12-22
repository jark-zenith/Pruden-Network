"""Settings. Values come from config.ini next to the project, overridable by env vars."""
import configparser
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DEFAULTS = {
    "business_name": "PRUDEN NETWORK",
    "host": "0.0.0.0",
    "port": "8080",
    "database": str(ROOT / "data" / "pruden.db"),
    "public_url": "http://localhost:8080",
    "secret_key": "",
    # payments: mode = mock | sandbox | production
    "mpesa_mode": "mock",
    "mpesa_consumer_key": "",
    "mpesa_consumer_secret": "",
    "mpesa_shortcode": "174379",   # store/head-office number (sandbox default)
    "mpesa_till": "174379",        # your till number (PartyB)
    "mpesa_passkey": "",
    "callback_token": "",
    # airtime + sms: provider = mock | africastalking
    "provider": "mock",
    "at_username": "sandbox",
    "at_api_key": "",
    "at_sender_id": "",
    # your own phone: gets an SMS alert when a manual delivery is waiting
    "owner_phone": "",
    # hotspot router: mock | mikrotik
    "router": "mock",
    "mikrotik_url": "",
    "mikrotik_user": "",
    "mikrotik_password": "",
    "mikrotik_profile": "default",
}


def load(path=None):
    cp = configparser.ConfigParser()
    cp.read(path or os.environ.get("PRUDEN_CONFIG", ROOT / "config.ini"))
    section = cp["pruden"] if cp.has_section("pruden") else {}
    cfg = {}
    for key, default in DEFAULTS.items():
        cfg[key] = os.environ.get("PRUDEN_" + key.upper(), section.get(key, default))
    cfg["port"] = int(cfg["port"])
    return cfg
