# PRUDEN Connect — commerce service

> Part of the PRUDEN Network repository. Project record: [../PROJECT.md](../PROJECT.md).
> Behind the Network Core the shop is at `/shop` (React site) and the owner admin at `/admin`.

Customers connect to your Wi-Fi, open the PRUDEN NETWORK site (it works **without internet**), pick a
package, pay to **your M-Pesa till** with their PIN, and instantly get:

| Package | What the customer gets |
|---|---|
| **Data** | A Wi-Fi code. The router lets them online until the MB or time runs out. |
| **Airtime** | Airtime sent straight to any Safaricom/Airtel/Telkom number. |
| **SMS** | A code that lets them send SMS from the PRUDEN site. |

You (the owner) get an **admin panel**: sales today, all orders, change prices, add packages,
print voucher cards to sell for cash.

It uses only Python, with nothing extra to install, so it runs on a laptop, Chromebook (Linux), Raspberry
Pi or cheap server.

---

## 1. Start it (test mode, no real money)

```sh
cd commerce   # inside the PRUDEN Network repository
./start.sh
```

Open <http://localhost:8080> in the browser.

* **Shop:** buy any package. Test mode shows **Approve payment** / **Cancel** buttons that
  pretend to be the customer's phone.
* **Admin:** <http://localhost:8080/admin>. The first visit asks you to create a password.

Stop it with `Ctrl + C`. Check everything still works after changes: `python3 -m unittest discover -s tests`

### Let other phones on the same Wi-Fi open it
On a Chromebook: **Settings → Developers → Linux → Port forwarding → Add → 8080**.
Then other devices open `http://<chromebook-ip>:8080`.

---

## 2. The road to going live

Do these **in order**. Do not switch on real money until steps A–C are done.

### A. Licence and legal (you are doing this)
* **Communications Authority of Kenya (CA):** selling internet access or reselling
  telecom services needs a licence. Ask CA which category fits a small Wi-Fi/hotspot provider
  (they have licence categories for small and community networks). <https://www.ca.go.ke>
* **Data protection (ODPC):** you store customers' phone numbers. Check whether you need to
  register as a data controller. <https://www.odpc.go.ke>
* **Your internet supply:** buy a **business** internet line whose contract allows resale.
  Do not resell a hotel or café Wi-Fi you pay for.

### B. Real M-Pesa payments to your till
1. Get a **Lipa Na M-Pesa Buy Goods till** from Safaricom.
2. Create an account at <https://developer.safaricom.co.ke>, create an app, and test with
   `mpesa_mode = sandbox` using the sandbox keys.
3. Apply to **Go Live** for **Lipa Na M-Pesa Online (STK Push)** on your till. Safaricom gives you
   the **consumer key/secret**, **passkey**, and your **store (head office) number**.
4. Copy the details into `config.ini`:
   `mpesa_mode = production`, `mpesa_shortcode` = store number, `mpesa_till` = till number.
5. Safaricom must be able to reach your server **over the internet with https**. Set `public_url`
   to that address. Options: a small cloud server (VPS) running this software, or a tunnel such as
   Cloudflare Tunnel pointing to this device. When the server starts it prints the full
   **callback URL** with a secret code in it; keep that private.

Safety already built in: payments are confirmed by Safaricom (not by the customer's browser), a
payment is never delivered twice, underpayments are rejected, an M-Pesa receipt can't be reused, and
if Safaricom's message is lost the server asks Safaricom directly every 30 seconds.

### C. Airtime and SMS
Open an account at **Africa's Talking** (<https://africastalking.com>), enable **Airtime** and
**SMS**, and top up your wallet with float. Set `provider = africastalking`, `at_username`, `at_api_key`
(and `at_sender_id` once your "PRUDEN" sender name is approved).
You buy airtime at a discount from the provider and sell at face value. That difference is your profit.

### D. Wi-Fi hardware (for data packages)
* A **MikroTik router with RouterOS 7** (e.g. hAP ax2/ax3), plus outdoor access points to cover more area later.
* On the router: run **IP → Hotspot → Hotspot Setup**, then run `router/mikrotik-setup.rsc`
  (edit the addresses and password first), and upload `router/login.html` to the hotspot folder.
* In `config.ini`: `router = mikrotik`, `mikrotik_url`, `mikrotik_user`, `mikrotik_password`.

Now when someone pays, the code is created on the router automatically, with their MB limit and time.
The router enforces the data limit. The PRUDEN site shows when the code expires.

---

## 3. Files

```
run.py / start.sh       start the server
config.example.ini      all settings (copy to config.ini)
pruden/server.py        web pages + admin + M-Pesa callback
pruden/services.py      orders, payments, delivery, vouchers (the core rules)
pruden/mpesa.py         Safaricom Daraja STK push
pruden/providers.py     Africa's Talking (airtime/SMS) and MikroTik router
pruden/pages.py         the look of every page (PRUDEN dark "tech" theme)
pruden/db.py            database (data/pruden.db), back this file up daily
router/                 MikroTik login page + setup script
tests/                  automatic checks
```

**Back up `data/pruden.db` and `config.ini`.** They are your sales records and keys.

---

## 4. Long-term roadmap (towards a bigger network)

1. **Now:** one hotspot site, M-Pesa till, airtime and SMS resale. *(this software)*
2. **Grow:** several Wi-Fi sites linked back to one central server; customer accounts with a
   PIN; USSD menu (`*xxx#`) and SMS keywords through Africa's Talking; agents who sell vouchers
   for commission; daily M-Pesa statement reconciliation.
3. **Bigger:** fibre/fixed-wireless home internet with monthly plans; your own SMS short code;
   partnerships with operators (e.g. as an MVNO, which "rents" a big operator's towers). Each
   step needs the matching CA licence.
4. **Your own mobile towers (like Safaricom/Airtel):** spectrum licence, towers, a core
   network and large funding. Plan this only after the earlier steps are earning.
