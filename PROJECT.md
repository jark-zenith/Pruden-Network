# PRUDEN NETWORK — Project Record

> The record of what we are building, why, and where we are.
> Update this file whenever something is decided or finished.

---

## 1. The vision

**PRUDEN NETWORK** is a public network brand with two parts in one system:

* **PRUDEN Connect:** people buy **internet data, airtime and SMS** from PRUDEN on **our own
  website**, paying to **our M-Pesa till number**.
* **PRUDEN Network Core:** the software network that connects PRUDEN devices (browsers, phones, and
  later PRUDEN OS devices) with a unique identity, live presence and messaging.

The site also carries the PRUDEN ecosystem: Labs, JARK AI, Future iTech Academy, Studios,
Community and Vault.

* **Long-term goal:** grow into a full network operator (like Safaricom or Airtel), built step by step
  from this device.
* **Funding:** self-funded by the owner while the licence is being obtained.
* **Look and feel:** futuristic, high-tech style (inspired by the Iron Man feel), dark with glowing blue.
  An **original PRUDEN design**, with no Marvel names or logos.

---

## 2. How a purchase works (the core flow)

All purchases happen **on the PRUDEN NETWORK website**, open to the public.

1. Customer opens the PRUDEN site and **chooses a package** (data, airtime or SMS).
2. Enters **their M-Pesa number** and, optionally, **another number to buy for**.
3. Their phone shows the **M-Pesa PIN prompt** (paying to the PRUDEN till).
4. They enter the PIN. **Safaricom confirms** the payment to our server.
5. The package is delivered to the chosen number, and the customer gets an SMS.

**Two ways a package can be delivered** (chosen per package in Admin → Packages):

| Mode | How | When to use |
|---|---|---|
| **Manual: "I send it"** (current default) | Owner gets the paid order on the **Deliveries** screen with a green **✓ PAID · VERIFIED BY M-PESA** badge, buyer details and amount. Taps **Send** → the phone dials the Safaricom code (e.g. `*140*50*07XXXXXXXX#`) → confirm + PIN from the owner's own line → taps **Done**. | Now, while starting out with the owner's own Safaricom line and resources |
| **Automatic** | Airtime and SMS sent through Africa's Talking; Wi-Fi data codes created on the MikroTik router. | Later, when volume grows |

If a package can't be sent, the owner taps **Can't send: refund**. The order goes to the
**Refunds to make** list until the owner refunds it and ticks it off.

---

## 3. What is built (software status)

Repository: https://github.com/jark-zenith/Pruden-Network
Run: `npm start` (core + site, :8787) and `npm run commerce` (shop service, :8080) · Site: http://localhost:8787
· Shop: `/shop` · Owner admin: `/admin` · Network Console: `/network`

**Network Core**

| Part | Status |
|---|---|
| Node registration, unique node IDs | ✅ Done |
| Persistent identity (SQLite), hashed tokens, rotate / revoke | ✅ Done (v0.2) |
| Live presence ONLINE / AWAY / OFFLINE | ✅ Done |
| Live events (SSE) with single-use tickets, reconnect + replay | ✅ Done (v0.2) |
| Broadcast and targeted messages | ✅ Done |
| Health API with real counts | ✅ Done |
| Network Console on the real core | ✅ Done (v0.2) |
| Gateway to the shop service | ✅ Done (v0.2) |
| Automatic tests (core: 19) | ✅ Passing: `npm test` |
| End-to-end encryption between nodes | ❌ Not implemented |
| Public hosting of the core | ❌ Needs a server (GitHub Pages hosts only the site) |

**PRUDEN Connect (shop service, `commerce/`)**

| Part | Status |
|---|---|
| Public shop: packages, buy, buy for another number | ✅ Done |
| M-Pesa STK push (PIN prompt) to till, Safaricom Daraja | ✅ Built, in **test mode** (needs Go-Live keys) |
| Payment safety: confirmed by Safaricom only, no double delivery, underpay rejected, receipt reuse blocked, auto status check every 30 s | ✅ Done |
| Manual delivery screen (owner's own line, green verified badge, one-tap dial, refunds list) | ✅ Done |
| Automatic airtime/SMS (Africa's Talking) | ✅ Built, in **test mode** |
| Wi-Fi data codes + MikroTik router link, login page | ✅ Built, in **test mode** |
| SMS bundle codes (send SMS from the site) | ✅ Done |
| Balance check page | ✅ Done |
| Admin: dashboard, orders search, prices, add/hide packages, printable vouchers | ✅ Done |
| Admin password and login security | ✅ Done (owner has set a password) |
| Futuristic PRUDEN theme | ✅ Done |
| Automatic tests (24) | ✅ Passing: `npm run test:commerce` |
| Shop page in the React site (`/shop`) | ✅ Done (v0.2) |

**Technology:** Network Core in Node.js (standard library + built-in SQLite, `data/pruden-core.db`);
website in React 19 + TypeScript; shop service in Python 3 standard library (SQLite at
`commerce/data/pruden.db`, settings in `commerce/config.ini`). `config.ini` and `data/` folders are
private and never go to GitHub; back them up.

---

## 4. Decisions made

| Date | Decision | Reason |
|---|---|---|
| 2026-12-22 | Build with Python standard library only | Device has little free space and slow internet; runs on any cheap machine |
| 2026-12-22 | Payments by M-Pesa **till** via Safaricom Daraja STK push | Customers already use M-Pesa; Safaricom confirms payments directly (no Paystack needed) |
| 2026-12-22 | Any package can be bought **for another number** | Customers often buy for family and friends |
| 2026-12-22 | Default delivery is **manual**, from the owner's own Safaricom line | Start with available resources before API accounts and dealer status |
| 2026-12-22 | Site works on local Wi-Fi without internet | Anyone nearby can reach the shop before paying |
| 2026-12-22 | Original futuristic design, no Marvel branding | Avoid copyright/trademark problems |
| 2026-12-22 | Merge the shop into the existing Pruden-Network repo; Network Core is the front door | One PRUDEN system instead of two separate apps |
| 2026-12-22 | Keep the shop in Python behind the Node core's gateway | Payment code was already tested; no risky rewrite |
| 2026-12-22 | SSE opened with single-use tickets; `?token=` kept but deprecated | Long-lived tokens out of URLs without breaking v0.1 clients |

---

## 5. To do before going public (owner)

- [ ] **Licence:** Communications Authority of Kenya (ask which category fits). In progress.
- [ ] **Data protection:** check ODPC registration (we store phone numbers).
- [ ] **Safaricom Daraja Go-Live** for the till → put keys in `config.ini`, set `mpesa_mode = production`.
- [ ] **Public https address** for the site (VPS or tunnel) so customers and Safaricom can reach it.
- [ ] Choose a **domain name** (e.g. prudennetwork.co.ke).
- [ ] Check **Safaricom limits/terms** for reselling airtime and bundles; apply to be an **authorised dealer**.
- [ ] (Later) Africa's Talking account for automatic delivery and owner SMS alerts.
- [ ] A server (VPS) with HTTPS to run the Network Core and shop online; then set the GitHub variable
      `PRUDEN_CORE_URL` and enable GitHub Pages (Settings → Pages → Source: GitHub Actions).

---

## 6. Roadmap

1. **Phase 1 (now):** public PRUDEN website; M-Pesa till; manual delivery from the owner's line.
2. **Phase 2:** go live online; automatic airtime/SMS; owner SMS alerts; customer accounts with PIN and
   purchase history; daily sales report.
3. **Phase 3:** PRUDEN Wi-Fi hotspots (MikroTik); USSD menu (`*xxx#`); sales agents with commission.
4. **Phase 4:** home and business internet plans; own SMS shortcode; operator partnership (MVNO).
5. **Phase 5:** own network infrastructure (spectrum licence, towers, core network).

---

## 7. Change log

| Date | Change |
|---|---|
| 2026-12-22 | v0.1: shop, M-Pesa till payments, data/airtime/SMS packages, admin panel, vouchers, router integration, futuristic theme |
| 2026-12-22 | Buy for another number on every package type |
| 2026-12-22 | v0.2: manual delivery from owner's own line: Deliveries screen, verified badge, one-tap dial codes, refunds list |
| 2026-12-22 | Pruden-Network v0.2 integration: fixed the v0.1 core and build (they had never run), persistent core, ticketed live events, real console, shop in the React site, CI checks |
