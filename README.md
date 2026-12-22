# PRUDEN Network

PRUDEN Network is the software-network foundation for the PRUDEN technology ecosystem: authenticated
devices on one live network, plus **PRUDEN Connect**, where the public buys data, airtime and SMS
paid with M-Pesa.

> Vision, decisions, status and roadmap: **[PROJECT.md](PROJECT.md)**

## v0.2: what works

**Network Core** (`server.mjs`, `core/`, Node.js standard library, no runtime dependencies)
- node enrollment with a unique PRUDEN node ID (`PN-XXXXXXXX`)
- **persistent identity**: nodes and the message log are stored in SQLite and survive restarts
- token-authenticated API; tokens are 256-bit and stored only as SHA-256 hashes; rotate and revoke
- live presence (`ONLINE` while a stream is open, `AWAY` when it drops, `OFFLINE` after disconnect)
- server-sent event (SSE) signaling, opened with **single-use tickets** (no token in URLs)
- network broadcast and targeted node messaging; missed messages replayed on reconnect
- health endpoint with real counts; input validation, rate limits, CORS allow-list
- gateway to the PRUDEN Connect commerce service

**Frontend** (React 19 + TypeScript + Vite)
- the PRUDEN site and ecosystem sections (Labs, JARK AI, Future iTech Academy, Studios, Community, Vault)
- **Network Console** on the real core: live link state with automatic reconnect, node list,
  broadcast and direct messages, go offline / online, rotate token, remove device
- real core status on the home page and console (no simulated counts)
- **Shop** (`/shop`): packages from the commerce service, buy for yourself or another number,
  M-Pesa PIN prompt, live order status

**PRUDEN Connect commerce service** (`commerce/`, Python standard library)
- M-Pesa till payments by STK push (Safaricom Daraja), confirmed by Safaricom only
- data, airtime and SMS packages; delivery automatically (Africa's Talking / MikroTik) or
  manually from the owner's own Safaricom line (Deliveries screen with verified-payment badge)
- owner admin: sales, orders, packages and prices, printable vouchers, refunds list
- runs in **test mode** until real Safaricom credentials are configured (see `commerce/README.md`)

## Run locally

```sh
npm install
npm run build
npm start              # Network Core + website on http://localhost:8787
npm run commerce       # in a second terminal: PRUDEN Connect shop service on :8080
```

Open `http://localhost:8787`. The shop owner's admin is at `http://localhost:8787/admin`.

Frontend development: `npm run dev` (Vite on :5173) with the core running on :8787.
Set `VITE_API_URL` when the core is hosted elsewhere. All settings: [.env.example](.env.example).

### Checks

```sh
npm run lint && npm run build   # type check + production build
npm test                        # Network Core tests (real HTTP + SSE)
npm run test:commerce           # commerce service tests
```

## API

| Method & path | Auth | Purpose |
|---|---|---|
| `GET /api/health` | none | status, version, enrolled/online counts, uptime |
| `POST /api/nodes/register` `{name, type}` | none | enroll; returns `{nodeId, token, node}` |
| `GET /api/nodes` | Bearer | all nodes + `self` |
| `GET /api/nodes/me` | Bearer | this node |
| `POST /api/nodes/heartbeat` | Bearer | keep-alive for native agents |
| `POST /api/nodes/disconnect` | Bearer | go OFFLINE, close streams (identity kept) |
| `POST /api/nodes/token/rotate` | Bearer | new token; old one stops working |
| `DELETE /api/nodes/me` | Bearer | remove the node and revoke its token |
| `POST /api/events/ticket` | Bearer | single-use 60 s ticket for the event stream |
| `GET /api/events?ticket=…[&since=seq]` | ticket | SSE stream: `ready`, `nodes`, `message`, `closed` |
| `POST /api/messages` `{to, message}` | Bearer | `to: "NETWORK"` or a node ID |
| `/api/shop/*`, `/admin`, `/mpesa/…` | n/a | forwarded to the commerce service |

**Native clients** (Android, future PRUDEN OS) may open `GET /api/events` with an
`Authorization: Bearer` header instead of a ticket, and should send `Last-Event-ID` when reconnecting.

### Migration from v0.1
- All v0.1 endpoints and response shapes are unchanged.
- `GET /api/events?token=…` still works but responds with a `Deprecation` header. Disable it with
  `PRUDEN_ALLOW_QUERY_TOKEN=0` once clients use tickets.
- v0.1 kept nodes in memory, so v0.1 tokens do not exist in v0.2: devices enroll again (the console
  does this automatically).

## Architecture

```
 Browser / Android / PRUDEN OS node
        │ HTTPS (+ SSE)
        ▼
 PRUDEN NETWORK CORE  (server.mjs, core/)
  ├─ API + validation + rate limits
  ├─ Node registry ── SQLite (identities, token hashes, message log)
  ├─ Signal bus (SSE, tickets, replay, presence)
  ├─ Static site (React build)
  └─ Gateway /api/shop, /admin, /mpesa ──► PRUDEN CONNECT (commerce/, Python)
                                            ├─ M-Pesa Daraja (STK push to till)
                                            ├─ Africa's Talking (airtime, SMS)
                                            └─ MikroTik hotspot (Wi-Fi data codes)
```

## Security notes and limitations

- Transport security comes from HTTPS at the host. Running on plain `http://` is **not encrypted**
  (the console says so). There is **no end-to-end encryption** between nodes yet.
- SQLite fits one core instance. Several instances need a shared database and message bus
  (PostgreSQL + Redis/NATS); the store is isolated in `core/store.mjs` for that change.
- `node:sqlite` is marked experimental in Node 22 (the warning is silenced in `npm start`).
- GitHub Pages can host only the website. The Network Core and commerce service need a server
  (VPS or similar). Set the repository variable `PRUDEN_CORE_URL` so the Pages build points at it, and add
  the Pages origin to `PRUDEN_ALLOWED_ORIGINS`.

PRUDEN Network operates over the existing Internet. It is not an ISP. Selling connectivity or
telecom services in Kenya requires the appropriate Communications Authority licence (see PROJECT.md).
