"""HTML pages. Everything is inline (no CDN) so the site works on a Wi-Fi with no internet."""
from html import escape as e

from urllib.parse import quote

from .util import fmt_amount, fmt_validity, local_phone

DEFAULT_USSD = {"airtime": "*140*{amount}*{phone0}#", "data": "*544#", "sms": "*544#"}

CSS = """
*{box-sizing:border-box}
body{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;color:#d8f3ff;
background:#05080f radial-gradient(ellipse at top,#0b2a45 0%,#05080f 60%) fixed}
body:before{content:"";position:fixed;inset:0;pointer-events:none;opacity:.07;
background:linear-gradient(#5fe1ff 1px,transparent 1px) 0 0/100% 32px,linear-gradient(90deg,#5fe1ff 1px,transparent 1px) 0 0/32px 100%}
a{color:#5fe1ff}
header{position:relative;padding:18px 16px;border-bottom:1px solid #1d4d6e;background:#060d18cc;
box-shadow:0 0 24px #00b7ff33}header a{color:#bdefff;text-decoration:none}
.brand{display:inline-flex;align-items:center;gap:10px;font-weight:800;font-size:22px;letter-spacing:4px;color:#e8fbff}
.brand span{color:#ffb020;text-shadow:0 0 10px #ffb02088}
.core{width:30px;height:30px;border-radius:50%;background:radial-gradient(circle,#fff 0 18%,#8ff0ff 30%,#00b7ff 55%,#003b5c 72%);
box-shadow:0 0 14px #2fd0ff,0 0 30px #00a2ff88;animation:pulse 3s ease-in-out infinite}
@keyframes pulse{50%{box-shadow:0 0 22px #6fe6ff,0 0 46px #00a2ffaa}}
nav{margin-top:10px;display:flex;gap:16px;flex-wrap:wrap;font-size:13px;text-transform:uppercase;letter-spacing:1.5px}
nav a:hover{color:#fff;text-shadow:0 0 8px #5fe1ff}
main{position:relative;max-width:980px;margin:0 auto;padding:18px 16px}
h1{font-size:22px;letter-spacing:2px;text-transform:uppercase;color:#e8fbff}
h2{font-size:15px;margin-top:30px;letter-spacing:3px;text-transform:uppercase;color:#5fe1ff;border-bottom:1px solid #1d4d6e;padding-bottom:6px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(205px,1fr));gap:14px}
.card{position:relative;background:linear-gradient(160deg,#0b1d30ee,#07111ddd);border:1px solid #1f5a80;border-radius:6px;
padding:16px;box-shadow:inset 0 0 18px #00b7ff14,0 0 12px #0008;clip-path:polygon(0 0,calc(100% - 14px) 0,100% 14px,100% 100%,14px 100%,0 calc(100% - 14px))}
.card:hover{border-color:#5fe1ff;box-shadow:inset 0 0 22px #00b7ff2a,0 0 16px #00b7ff44}
.big{font-size:26px;font-weight:800;color:#fff;text-shadow:0 0 12px #2fd0ff88}
.muted{color:#7fa6bd;font-size:13px}.price{color:#ffb020;font-weight:700;font-size:18px}
.btn{display:inline-block;background:linear-gradient(90deg,#0084c7,#00c2ff);color:#001421;border:0;border-radius:4px;
padding:11px 20px;font-size:15px;font-weight:800;letter-spacing:1.5px;text-transform:uppercase;text-decoration:none;cursor:pointer;
box-shadow:0 0 12px #00b7ff66}.btn:hover{box-shadow:0 0 20px #4fe0ffaa}
.btn.alt{background:linear-gradient(90deg,#ff9800,#ffc24a);box-shadow:0 0 12px #ffb02066}
.btn.red{background:linear-gradient(90deg,#b71c1c,#ff5252);color:#fff;box-shadow:0 0 12px #ff525255}
.btn.sm{padding:6px 10px;font-size:12px}
label{display:block;margin:14px 0 5px;font-size:12px;letter-spacing:1.5px;text-transform:uppercase;color:#7fd8f5}
input,select,textarea{width:100%;padding:11px;border:1px solid #1f5a80;border-radius:4px;font-size:16px;background:#030a13;color:#e8fbff}
input:focus,select:focus,textarea:focus{outline:none;border-color:#5fe1ff;box-shadow:0 0 10px #00b7ff55}
.err{background:#2a0b10;border:1px solid #ff5252;color:#ffb3b3;padding:12px;border-radius:4px}
.ok{background:#05261c;border:1px solid #29e39b;color:#a9ffd9;padding:12px;border-radius:4px}
.code{font-family:ui-monospace,monospace;font-size:30px;font-weight:800;letter-spacing:5px;color:#ffcf6a;
background:#1a1205;border:1px solid #ffb020;padding:10px 18px;border-radius:4px;display:inline-block;text-shadow:0 0 10px #ffb02088}
table{width:100%;border-collapse:collapse;background:#07111d;border:1px solid #1f5a80;font-size:13px}
th,td{padding:8px;border-bottom:1px solid #12324a;text-align:left}th{background:#0b2238;color:#5fe1ff;text-transform:uppercase;letter-spacing:1px;font-size:11px}
.tag{padding:2px 8px;border-radius:3px;font-size:11px;text-transform:uppercase;letter-spacing:1px;background:#1b2a38}
.tag.fulfilled{background:#0b3d2a;color:#6dffc0}.tag.failed{background:#3d0b12;color:#ff9a9a}
.tag.pending{background:#3d300b;color:#ffd76a}.tag.awaiting{background:#0b2f3d;color:#6fe6ff}
.tag.refund{background:#3d0b2f;color:#ff8ae0}
.paidok{background:#04301f;border:2px solid #29e39b;color:#a9ffd9;padding:10px 12px;border-radius:4px;font-weight:800;
letter-spacing:1px;box-shadow:0 0 14px #29e39b55}.paidtest{background:#2e2605;border:2px solid #ffd76a;color:#ffe6a0;
padding:10px 12px;border-radius:4px;font-weight:800}.kv{display:grid;grid-template-columns:auto 1fr;gap:4px 14px;margin:12px 0}
.kv b{color:#fff}.dial{display:block;text-align:center;font-size:20px;margin:12px 0}.row{display:flex;gap:8px;flex-wrap:wrap}.tag.paid,.tag.delivering{background:#3d240b;color:#ffb36a}
footer{text-align:center;color:#4f7891;font-size:12px;letter-spacing:2px;text-transform:uppercase;padding:30px 10px}
.hero{padding:6px 0 4px}.hero .sub{color:#7fa6bd;max-width:640px}
.vgrid{display:grid;grid-template-columns:repeat(auto-fill,minmax(180px,1fr));gap:8px}
.voucher{border:2px dashed #333;border-radius:8px;padding:10px;background:#fff;color:#000;text-align:center}
.voucher .code{color:#000;background:#fff;border:0;text-shadow:none}.voucher .muted{color:#444}
@media print{header,nav,footer,.noprint{display:none}body,body:before{background:#fff}}
"""


def layout(cfg, title, body, admin=False, refresh=None):
    name = e(cfg["business_name"])
    first, _, rest = name.partition(" ")
    links = ([("/admin", "Dashboard"), ("/admin/deliveries", "Deliveries"), ("/admin/orders", "Orders"), ("/admin/packages", "Packages"),
              ("/admin/vouchers", "Print vouchers"), ("/", "Shop"), ("/admin/logout", "Log out")] if admin else
             [("/", "Packages"), ("/wifi", "Wi-Fi login"), ("/sms", "Send SMS"), ("/check", "Check balance")])
    nav = "".join(f'<a href="{h}">{t}</a>' for h, t in links)
    meta = f'<meta http-equiv="refresh" content="{int(refresh)}">' if refresh else ""
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">{meta}
<title>{e(title)} · {name}</title><style>{CSS}</style></head><body>
<header><a class="brand" href="/"><i class="core"></i>{first} <span>{rest}</span></a><nav>{nav}</nav></header>
<main>{body}</main><footer>{name} · Pay with M-Pesa Till {e(cfg['mpesa_till'])}</footer></body></html>"""


def _hidden_csrf(csrf):
    return f'<input type="hidden" name="csrf" value="{e(csrf)}">' if csrf else ""


def error_box(msg):
    return f'<p class="err">{e(msg)}</p>' if msg else ""


def home(cfg, packages):
    titles = {"data": "Internet Data (Wi-Fi)", "airtime": "Airtime", "sms": "SMS Bundles"}
    out = [f"""<div class="hero"><h1>{e(cfg['business_name'])} // Online</h1>
<p class="sub">Choose a package, enter your M-Pesa number, and enter your PIN on your phone.
You get your code here and by SMS.</p></div>"""]
    for cat in ("data", "airtime", "sms"):
        items = [p for p in packages if p["category"] == cat]
        if not items:
            continue
        out.append(f'<h2 id="{cat}">{titles[cat]}</h2><div class="grid">')
        for p in items:
            validity = "" if cat == "airtime" else f'<div class="muted">Valid {fmt_validity(p["validity_hours"])}</div>'
            out.append(f"""<div class="card"><div class="muted">{e(p['name'])}</div>
<div class="big">{fmt_amount(p)}</div>{validity}<p class="price">KES {p['price']}</p>
<a class="btn" href="/buy?p={p['id']}">Buy</a></div>""")
        out.append("</div>")
    return "".join(out)


def buy(cfg, pkg, error="", phone="", recipient=""):
    what = {"airtime": "the airtime", "data": "the Wi-Fi code", "sms": "the SMS code"}[pkg["category"]]
    extra = f"""<label>Buying for another number? (optional)</label>
<input name="recipient" inputmode="tel" placeholder="Leave empty for yourself" value="{e(recipient)}">
<p class="muted">They will receive {what} by SMS.</p>"""
    return f"""<h1>Buy {e(pkg['name'])}</h1>{error_box(error)}
<div class="card"><div class="big">{fmt_amount(pkg)}</div><p class="price">KES {pkg['price']}</p>
<form method="post" action="/buy"><input type="hidden" name="p" value="{pkg['id']}">
<label>Your M-Pesa number (you pay)</label>
<input name="phone" inputmode="tel" required placeholder="07XX XXX XXX" value="{e(phone)}">{extra}
<p class="muted">You will get an M-Pesa prompt to pay KES {pkg['price']} to {e(cfg['business_name'])}
(Till {e(cfg['mpesa_till'])}). Enter your PIN to complete.</p>
<button class="btn">Pay KES {pkg['price']}</button></form></div>"""


def order(cfg, o, vouchers, mock=False):
    status = o["status"]
    ref = e(o["ref"])
    target = f" · for {e(o['recipient'])}" if o["recipient"] != o["phone"] else ""
    head = f"<h1>Order {ref}</h1><p>{e(o['pkg_name'])} · KES {o['amount']}{target}</p>"
    if status == "pending":
        sim = ""
        if mock:
            sim = f"""<div class="card"><b>Test mode:</b> no real M-Pesa. Pretend to be the customer's phone:
<form method="post" action="/mock/pay/{ref}" style="display:inline"><button class="btn sm" name="ok" value="1">Approve payment</button></form>
<form method="post" action="/mock/pay/{ref}" style="display:inline"><button class="btn sm red" name="ok" value="0">Cancel</button></form></div>"""
        return head + f"""<p class="ok">Check your phone ({e(o['phone'])}) and enter your M-Pesa PIN.
This page updates by itself.</p>{sim}"""
    if status == "awaiting":
        return head + f"""<p class="ok">Payment received ✓. Your {e(o['pkg_name'])} is being sent to
{e(o['recipient'])}, usually within a few minutes. You will get an SMS when it is sent.</p>"""
    if status == "refund":
        return head + """<p class="err">We could not send this package. Your money will be refunded to your
M-Pesa. Keep your reference.</p>"""
    if status in ("paid", "delivering"):
        return head + """<p class="ok">Payment received. Delivering your package…
If this takes more than a few minutes, keep your reference and contact us.</p>"""
    if status == "failed":
        return head + f"""<p class="err">Payment not completed: {e(o['note'] or 'cancelled')}.
You have not been charged by us.</p><a class="btn" href="/buy?p={o['package_id']}">Try again</a>"""
    # fulfilled
    if o["category"] == "airtime":
        body = f'<p class="ok">KES {o["pkg_amount"]} airtime sent to {e(o["recipient"])}.</p>'
    elif o["category"] == "data":
        code = e(vouchers[0]["code"]) if vouchers else "?"
        body = f"""<p class="ok">Paid. Here is the Wi-Fi code (also sent by SMS to {e(o['recipient'])}):</p><p class="code">{code}</p>
<p><a class="btn" href="/wifi?code={code}">Connect now</a></p>"""
    else:
        code = e(vouchers[0]["code"]) if vouchers else "?"
        body = f"""<p class="ok">Paid. Here is the SMS code (also sent by SMS to {e(o['recipient'])}):</p><p class="code">{code}</p>
<p><a class="btn" href="/sms?code={code}">Send an SMS</a></p>"""
    receipt = f"<p class='muted'>M-Pesa receipt: {e(o['receipt'])}</p>" if o["receipt"] else ""
    return head + body + receipt


def wifi(cfg, error="", code="", login_url="", dst=""):
    keep = (f'<input type="hidden" name="link-login-only" value="{e(login_url)}">'
            f'<input type="hidden" name="dst" value="{e(dst)}">') if login_url else ""
    return f"""<h1>Wi-Fi login</h1>{error_box(error)}<div class="card">
<form method="post" action="/wifi">{keep}<label>Enter your code</label>
<input name="code" required autocapitalize="characters" value="{e(code)}" placeholder="e.g. K7MP2XQA">
<p><button class="btn">Connect</button></p></form>
<p class="muted">No code? <a href="/#data">Buy a data package</a>.</p></div>"""


def wifi_connected(cfg, v, login_url="", dst=""):
    from .util import fmt_validity as fv  # noqa
    if login_url:
        # Hand the code to the router's hotspot login so it opens the internet for this device.
        return f"""<h1>Connecting…</h1><form id="f" method="post" action="{e(login_url)}">
<input type="hidden" name="username" value="{e(v['code'])}"><input type="hidden" name="password" value="{e(v['code'])}">
<input type="hidden" name="dst" value="{e(dst)}"><button class="btn">Tap here if not connected</button></form>
<script>document.getElementById('f').submit()</script>"""
    return f"""<h1>Code accepted</h1><p class="ok">{e(v['pkg_name'])} is active on code <b>{e(v['code'])}</b>.</p>
<p class="muted">If you are connected through the {e(cfg['business_name'])} Wi-Fi router, the router will log you in
with this code.</p>"""


def sms(cfg, error="", ok="", code="", to="", balance=None):
    bal = f'<p class="muted">SMS left on this code: <b>{balance}</b></p>' if balance is not None else ""
    return f"""<h1>Send SMS</h1>{error_box(error)}{f'<p class="ok">{e(ok)}</p>' if ok else ''}{bal}
<div class="card"><form method="post" action="/sms"><label>Your SMS code</label>
<input name="code" required value="{e(code)}" autocapitalize="characters">
<label>Send to</label><input name="to" inputmode="tel" required value="{e(to)}" placeholder="07XX XXX XXX">
<label>Message (max 160 characters)</label><textarea name="message" maxlength="160" rows="4" required></textarea>
<p><button class="btn">Send</button></p></form>
<p class="muted">No code? <a href="/#sms">Buy an SMS bundle</a>.</p></div>"""


def check(cfg, v=None, error="", code=""):
    import time
    info = ""
    if v:
        unit = "MB" if v["kind"] == "data" else "SMS"
        if v["expires_at"]:
            left = max(0, v["expires_at"] - time.time())
            exp = f"Expires in {int(left // 3600)} h {int(left % 3600 // 60)} min" if left else "Expired"
        elif v["kind"] == "data":
            exp = "Not used yet: validity starts at first login"
        else:
            exp = "No expiry"
        note = " (live data use is tracked by the router)" if v["kind"] == "data" else ""
        info = f"""<div class="card"><b>{e(v['pkg_name'])}</b><p>Balance: {v['balance']} {unit}{note}</p>
<p class="muted">{exp}</p></div>"""
    return f"""<h1>Check balance</h1>{error_box(error)}{info}<div class="card"><form method="get" action="/check">
<label>Code</label><input name="code" required value="{e(code)}"><p><button class="btn">Check</button></p></form></div>"""


def message(cfg, title, text, kind="ok"):
    return f'<h1>{e(title)}</h1><p class="{kind}">{e(text)}</p><a class="btn" href="/">Home</a>'


# ---------------- admin ----------------
def admin_login(cfg, error="", setup=False):
    if setup:
        return f"""<h1>Create admin password</h1>{error_box(error)}<div class="card"><form method="post" action="/admin/setup">
<label>New password (at least 8 characters)</label><input type="password" name="password" required minlength="8">
<label>Repeat password</label><input type="password" name="password2" required minlength="8">
<p><button class="btn">Save</button></p></form></div>"""
    return f"""<h1>Admin login</h1>{error_box(error)}<div class="card"><form method="post" action="/admin/login">
<label>Password</label><input type="password" name="password" required autofocus>
<p><button class="btn">Log in</button></p></form></div>"""


def _orders_table(orders, csrf):
    rows = []
    for o in orders:
        action = ""
        if o["status"] == "paid":
            action = (f'<form method="post" action="/admin/retry/{e(o["ref"])}">{_hidden_csrf(csrf)}'
                      f'<button class="btn sm">Retry delivery</button></form>')
        rows.append(f"""<tr><td>{e(o['ref'])}</td><td>{e(o['phone'])}{'<div class="muted">for ' + e(o['recipient']) + '</div>' if o['recipient'] != o['phone'] else ''}</td><td>{e(o['pkg_name'])}</td>
<td>{o['amount']}</td><td><span class="tag {e(o['status'])}">{e(o['status'])}</span><div class="muted">{e(o['note'] or '')}</div></td>
<td>{e(o['receipt'] or '')}</td><td>{e(o['created'])}</td><td>{action}</td></tr>""")
    return ("<table><tr><th>Ref</th><th>Phone</th><th>Package</th><th>KES</th><th>Status</th><th>M-Pesa</th>"
            "<th>Time</th><th></th></tr>" + "".join(rows) + "</table>") if rows else "<p class='muted'>No orders yet.</p>"


def admin_dashboard(cfg, stats, orders, csrf, modes):
    warn = ""
    if modes["mpesa"] == "mock":
        warn = ('<p class="err">Payments are in <b>TEST mode</b>: no real money moves. '
                'Set mpesa_mode in config.ini when you are ready (see README).</p>')
    tiles = [("Sales today (KES)", stats["sales_today"]), ("All-time sales (KES)", stats["sales_total"]),
             ("Orders today", stats["orders_today"]), ("Active codes", stats["active_vouchers"]),
             ("Waiting for you to send", stats["awaiting"]), ("Refunds to make", stats["refunds"]),
             ("Delivery errors", stats["needs_attention"])]
    if stats["awaiting"]:
        warn += (f'<p class="ok"><b>{stats["awaiting"]} paid order(s) waiting for you.</b> '
                 f'<a href="/admin/deliveries">Open deliveries →</a></p>')
    t = "".join(f'<div class="card"><div class="muted">{k}</div><div class="big">{v}</div></div>' for k, v in tiles)
    m = " · ".join(f"{k}: <b>{e(v)}</b>" for k, v in modes.items())
    return f"""<h1>Dashboard</h1>{warn}<p class="muted">Modes: {m}</p><div class="grid">{t}</div>
<h2>Latest orders</h2>{_orders_table(orders, csrf)}"""


def admin_orders(cfg, orders, csrf, q=""):
    return f"""<h1>Orders</h1><form method="get" class="noprint"><input name="q" value="{e(q)}"
placeholder="Search phone, ref or M-Pesa receipt"></form><br>{_orders_table(orders, csrf)}"""


def admin_packages(cfg, packages, csrf, error=""):
    rows = []
    for p in packages:
        rows.append(f"""<tr><td>{e(p['category'])}</td><td>{e(p['name'])}</td><td>{fmt_amount(p)}</td>
<td>{fmt_validity(p['validity_hours']) if p['category'] != 'airtime' else '-'}</td>
<td><form method="post" action="/admin/packages/price">{_hidden_csrf(csrf)}<input type="hidden" name="id" value="{p['id']}">
<input name="price" type="number" min="1" value="{p['price']}" style="width:90px"> <button class="btn sm">Save</button></form></td>
<td><form method="post" action="/admin/packages/delivery">{_hidden_csrf(csrf)}<input type="hidden" name="id" value="{p['id']}">
<select name="delivery" style="width:auto"><option value="manual"{' selected' if p['delivery']=='manual' else ''}>I send it</option>
<option value="auto"{' selected' if p['delivery']=='auto' else ''}>Automatic</option></select>
<input name="ussd" value="{e(p['ussd'])}" placeholder="{e(DEFAULT_USSD[p['category']])}" style="width:150px">
<button class="btn sm">Save</button></form></td>
<td><form method="post" action="/admin/packages/toggle">{_hidden_csrf(csrf)}<input type="hidden" name="id" value="{p['id']}">
<button class="btn sm {'red' if p['active'] else ''}">{'Hide' if p['active'] else 'Show'}</button></form></td></tr>""")
    return f"""<h1>Packages</h1>{error_box(error)}<table><tr><th>Type</th><th>Name</th><th>Gives</th><th>Valid</th>
<th>Price KES</th><th>Delivery · dial code</th><th>On sale</th></tr>{''.join(rows)}</table>
<h2>Add a package</h2><div class="card"><form method="post" action="/admin/packages/add">{_hidden_csrf(csrf)}
<label>Type</label><select name="category"><option value="data">Data (MB)</option><option value="airtime">Airtime (KES)</option>
<option value="sms">SMS (number of messages)</option></select>
<label>Name shown to customers</label><input name="name" required placeholder="e.g. Night 2GB">
<label>Amount (MB for data, KES for airtime, count for SMS)</label><input name="amount" type="number" min="1" required>
<label>Price (KES)</label><input name="price" type="number" min="1" required>
<label>Valid for (hours, 0 = no expiry)</label><input name="hours" type="number" min="0" value="24">
<label>Who delivers it</label><select name="delivery"><option value="manual">I send it from my own Safaricom line</option>
<option value="auto">Automatic (Africa's Talking / Wi-Fi router)</option></select>
<label>Dial code for sending (optional)</label><input name="ussd" placeholder="e.g. *140*{{amount}}*{{phone0}}#">
<p class="muted">{{amount}} = package amount, {{phone0}} = buyer's number like 0712345678. Leave empty for the
default: airtime *140*amount*number#, data/SMS *544#.</p>
<p><button class="btn">Add package</button></p></form></div>"""


def admin_vouchers(cfg, packages, csrf, codes=None, pkg=None, error=""):
    opts = "".join(f'<option value="{p["id"]}">{e(p["name"])} (KES {p["price"]})</option>'
                   for p in packages if p["category"] != "airtime")
    printed = ""
    if codes:
        cards = "".join(f'<div class="voucher"><b>{e(cfg["business_name"])}</b><div class="muted">{e(pkg["name"])}</div>'
                        f'<div class="code" style="font-size:20px">{e(c)}</div><div class="muted">KES {pkg["price"]}</div></div>'
                        for c in codes)
        printed = (f'<h2>{len(codes)} new codes</h2><p class="noprint"><button class="btn alt" onclick="print()">'
                   f'Print</button></p><div class="vgrid">{cards}</div>')
    return f"""<div class="noprint"><h1>Print vouchers for cash sales</h1>{error_box(error)}<div class="card">
<form method="post" action="/admin/vouchers">{_hidden_csrf(csrf)}<label>Package</label><select name="p">{opts}</select>
<label>How many</label><input name="count" type="number" min="1" max="500" value="10">
<p><button class="btn">Create codes</button></p></form></div></div>{printed}"""


def admin_deliveries(cfg, orders, refunds, csrf, mock):
    import time
    cards = []
    for o in orders:
        badge = ('<div class="paidtest">TEST PAYMENT: not real money (mock mode)</div>' if mock else
                 '<div class="paidok">✓ PAID · VERIFIED BY M-PESA</div>')
        mins = int((time.time() - o["updated_at"]) // 60)
        to = local_phone(o["recipient"])
        cards.append(f"""<div class="card">{badge}<div class="kv">
<span class="muted">Package</span><b>{e(o['pkg_name'])}</b>
<span class="muted">Send to</span><b style="font-size:20px">{e(to)}</b>
<span class="muted">Paid</span><b>KES {o['amount']}</b>
<span class="muted">Paid by</span><b>{e(local_phone(o['phone']))}</b>
<span class="muted">M-Pesa receipt</span><b>{e(o['receipt'] or 'confirmed by Safaricom')}</b>
<span class="muted">Waiting</span><b>{mins} min · ref {e(o['ref'])}</b></div>
<a class="btn dial" href="tel:{quote(o['dial'], safe='*')}">1 · Send: dial {e(o['dial'])}</a>
<p class="muted">Your phone opens the menu. Confirm and enter your PIN. For menus like *544#, choose the
package and "buy for another number": {e(to)}.</p>
<div class="row"><form method="post" action="/admin/deliveries/sent/{e(o['ref'])}">{_hidden_csrf(csrf)}
<button class="btn alt">2 · Done, sent ✓</button></form>
<form method="post" action="/admin/deliveries/problem/{e(o['ref'])}">{_hidden_csrf(csrf)}
<input name="reason" placeholder="Problem? (optional)" style="width:170px">
<button class="btn sm red">Can't send: refund</button></form></div></div>""")
    body = "".join(cards) or '<p class="muted">Nothing waiting. New paid orders appear here automatically.</p>'
    ref_rows = "".join(f"""<tr><td>{e(o['ref'])}</td><td>{e(local_phone(o['phone']))}</td><td>KES {o['amount']}</td>
<td>{e(o['receipt'] or '')}</td><td>{e(o['note'])}</td><td><form method="post" action="/admin/deliveries/refunded/{e(o['ref'])}">
{_hidden_csrf(csrf)}<button class="btn sm">I refunded ✓</button></form></td></tr>""" for o in refunds)
    refunds_html = (f"""<h2>Refunds to make</h2><p class="muted">Send the money back from your M-Pesa
(or reverse it in the M-Pesa business app), then tick it off.</p><table><tr><th>Ref</th><th>Pay back to</th><th>Amount</th>
<th>Receipt</th><th>Reason</th><th></th></tr>{ref_rows}</table>""") if refunds else ""
    return f"""<h1>Deliveries ({len(orders)} waiting)</h1><p class="muted">This page checks for new payments every
15 seconds. Keep it open on your phone.</p><div class="grid" style="grid-template-columns:repeat(auto-fill,minmax(300px,1fr))">
{body}</div>{refunds_html}"""
