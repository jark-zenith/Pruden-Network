// PRUDEN Network Core tests against a real HTTP server.  Run: npm test
import { test, describe, before, after } from 'node:test'
import assert from 'node:assert/strict'
import { createServer, request } from 'node:http'
import { mkdtempSync, rmSync, mkdirSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { createCore } from '../core/app.mjs'

const silent = () => {}

async function startCore(opts = {}) {
  const core = createCore({ dbPath: ':memory:', log: silent, distDir: join(tmpdir(), 'pruden-no-dist'), registerLimit: 1000, ...opts })
  await new Promise(r => core.server.listen(0, '127.0.0.1', r))
  core.base = `http://127.0.0.1:${core.server.address().port}`
  return core
}

async function api(core, method, path, { token, body, headers = {} } = {}) {
  const res = await fetch(core.base + path, {
    method,
    headers: { ...(body !== undefined ? { 'Content-Type': 'application/json' } : {}),
      ...(token ? { Authorization: 'Bearer ' + token } : {}), ...headers },
    body: body === undefined ? undefined : typeof body === 'string' ? body : JSON.stringify(body),
  })
  const text = await res.text()
  let data; try { data = JSON.parse(text) } catch { data = text }
  return { status: res.status, data, headers: res.headers }
}

const register = async (core, name = 'Node', type = 'WEB') => (await api(core, 'POST', '/api/nodes/register', { body: { name, type } })).data

// Minimal SSE client that records events and lets tests wait for them.
function openStream(core, query, headers = {}) {
  return new Promise((resolve, reject) => {
    const events = []
    const waiters = []
    const req = request(core.base + '/api/events' + query, { headers }, res => {
      if (res.statusCode !== 200) { res.resume(); return resolve({ status: res.statusCode, events, close() {} }) }
      let buf = ''
      res.setEncoding('utf8')
      res.on('data', chunk => {
        buf += chunk
        let i
        while ((i = buf.indexOf('\n\n')) >= 0) {
          const block = buf.slice(0, i); buf = buf.slice(i + 2)
          const ev = { event: 'message', data: '', id: null }
          let has = false
          for (const line of block.split('\n')) {
            if (line.startsWith('event: ')) { ev.event = line.slice(7); has = true }
            else if (line.startsWith('data: ')) { ev.data = JSON.parse(line.slice(6)); has = true }
            else if (line.startsWith('id: ')) ev.id = Number(line.slice(4))
          }
          if (!has) continue
          events.push(ev)
          for (const w of [...waiters]) if (w.match(ev)) { waiters.splice(waiters.indexOf(w), 1); w.resolve(ev) }
        }
      })
      res.on('end', () => { stream.ended = true; for (const w of waiters) w.reject?.(new Error('stream ended')) })
      const stream = {
        status: 200, events, headers: res.headers, ended: false,
        next(event, pred = () => true, ms = 2000) {
          const found = events.find(e => e.event === event && pred(e.data) && !e.seen)
          if (found) { found.seen = true; return Promise.resolve(found) }
          return new Promise((res2, rej) => {
            const w = { match: e => e.event === event && pred(e.data), resolve: e => { e.seen = true; clearTimeout(t); res2(e) }, reject: rej }
            const t = setTimeout(() => { waiters.splice(waiters.indexOf(w), 1); rej(new Error(`timeout waiting for ${event}`)) }, ms)
            waiters.push(w)
          })
        },
        close() { req.destroy() },
      }
      resolve(stream)
    })
    req.on('error', e => { if (e.code !== 'ECONNRESET') reject(e) })
    req.end()
  })
}

const ticketFor = async (core, token) => (await api(core, 'POST', '/api/events/ticket', { token })).data.ticket
const connect = async (core, token, extra = '') => openStream(core, `?ticket=${await ticketFor(core, token)}${extra}`)
const sleep = ms => new Promise(r => setTimeout(r, ms))
const statusOf = async (core, token, nodeId) =>
  (await api(core, 'GET', '/api/nodes', { token })).data.nodes.find(n => n.nodeId === nodeId)?.status

describe('PRUDEN Network Core', () => {
  let core
  before(async () => { core = await startCore() })
  after(async () => { await core.close() })

  test('health endpoint reports real counts', async () => {
    const { status, data } = await api(core, 'GET', '/api/health')
    assert.equal(status, 200)
    assert.equal(data.ok, true)
    assert.equal(data.service, 'PRUDEN Network Core')
    assert.equal(typeof data.nodes, 'number')
    assert.equal(typeof data.online, 'number')
  })

  test('registration issues a unique node id and token', async () => {
    const a = await register(core, '  Jark   Workstation ', 'web')
    const b = await register(core, 'Phone', 'MOBILE')
    assert.match(a.nodeId, /^PN-[0-9A-F]{8}$/)
    assert.notEqual(a.nodeId, b.nodeId)
    assert.notEqual(a.token, b.token)
    assert.ok(a.token.length >= 40)
    assert.equal(a.node.name, 'Jark Workstation')
    assert.equal(a.node.type, 'WEB')
    assert.equal(a.node.token, undefined)
  })

  test('registration validation', async () => {
    assert.equal((await api(core, 'POST', '/api/nodes/register', { body: { name: '' } })).status, 400)
    assert.equal((await api(core, 'POST', '/api/nodes/register', { body: { name: 'x', type: 'bad type!' } })).status, 400)
    assert.equal((await api(core, 'POST', '/api/nodes/register', { body: '{not json' })).status, 400)
    assert.equal((await api(core, 'POST', '/api/nodes/register', { body: '[1]' })).status, 400)
    assert.equal((await api(core, 'POST', '/api/nodes/register', { body: JSON.stringify({ name: 'x'.repeat(20000) }) })).status, 413)
    assert.equal((await api(core, 'POST', '/api/nodes/register', { body: 'name=x', headers: { 'Content-Type': 'text/plain' } })).status, 415)
  })

  test('authentication is required and tokens are checked', async () => {
    assert.equal((await api(core, 'GET', '/api/nodes')).status, 401)
    assert.equal((await api(core, 'GET', '/api/nodes', { token: 'pn_wrong' })).status, 401)
    const n = await register(core, 'Auth')
    const r = await api(core, 'GET', '/api/nodes', { token: n.token })
    assert.equal(r.status, 200)
    assert.equal(r.data.self.nodeId, n.nodeId)
    assert.ok(r.data.nodes.every(x => x.token === undefined))
    assert.equal((await api(core, 'GET', '/api/nodes/me', { token: n.token })).data.node.nodeId, n.nodeId)
  })

  test('tokens are stored hashed, never in plain text', async () => {
    const n = await register(core, 'Hash')
    const row = core.store.node(n.nodeId)
    assert.notEqual(row.token_hash, n.token)
    assert.match(row.token_hash, /^[0-9a-f]{64}$/)
  })

  test('event tickets are single-use and short-lived', async () => {
    const n = await register(core, 'Ticket')
    const ticket = await ticketFor(core, n.token)
    const s1 = await openStream(core, `?ticket=${ticket}`)
    assert.equal(s1.status, 200)
    const ready = await s1.next('ready')
    assert.equal(ready.data.nodeId, n.nodeId)
    const s2 = await openStream(core, `?ticket=${ticket}`)
    assert.equal(s2.status, 401)
    s1.close()
    const quick = await startCore({ ticketTtlMs: 1 })
    const q = await register(quick, 'Q')
    const t = await ticketFor(quick, q.token)
    await sleep(10)
    assert.equal((await openStream(quick, `?ticket=${t}`)).status, 401)
    await quick.close()
  })

  test('legacy ?token= stream still works but is marked deprecated; can be disabled', async () => {
    const n = await register(core, 'Legacy')
    const s = await openStream(core, `?token=${n.token}`)
    assert.equal(s.status, 200)
    assert.equal(s.headers.deprecation, 'true')
    s.close()
    const strict = await startCore({ allowQueryToken: false })
    const m = await register(strict, 'Strict')
    assert.equal((await openStream(strict, `?token=${m.token}`)).status, 401)
    const h = await openStream(strict, '', { Authorization: 'Bearer ' + m.token })   // native agents
    assert.equal(h.status, 200)
    h.close()
    await strict.close()
  })

  test('presence: ONLINE while streaming, AWAY when stream drops, OFFLINE after disconnect', async () => {
    const a = await register(core, 'Presence A')
    const b = await register(core, 'Presence B')
    const sb = await connect(core, b.token)
    await sb.next('ready')
    const sa = await connect(core, a.token)
    await sb.next('nodes', list => list.some(n => n.nodeId === a.nodeId && n.status === 'ONLINE'))
    assert.equal(await statusOf(core, b.token, a.nodeId), 'ONLINE')
    sb.events.forEach(e => { e.seen = true })   // only look at updates after the drop
    sa.close()
    await sb.next('nodes', list => list.some(n => n.nodeId === a.nodeId && n.status === 'AWAY'))
    assert.equal(await statusOf(core, b.token, a.nodeId), 'AWAY')

    const sa2 = await connect(core, a.token)
    await sa2.next('ready')
    sb.events.forEach(e => { e.seen = true })
    const r = await api(core, 'POST', '/api/nodes/disconnect', { token: a.token })
    assert.deepEqual(r.data, { disconnected: true })
    await sa2.next('closed')
    await sleep(30)
    assert.equal(sa2.ended, true)
    await sb.next('nodes', list => list.some(n => n.nodeId === a.nodeId && n.status === 'OFFLINE'))
    // identity is kept: the node can reconnect
    const sa3 = await connect(core, a.token)
    await sa3.next('ready')
    assert.equal(await statusOf(core, b.token, a.nodeId), 'ONLINE')
    sa3.close(); sb.close()
  })

  test('broadcast reaches every connected node', async () => {
    const nodes = await Promise.all(['B1', 'B2', 'B3'].map(n => register(core, n)))
    const streams = await Promise.all(nodes.map(n => connect(core, n.token)))
    await Promise.all(streams.map(s => s.next('ready')))
    const r = await api(core, 'POST', '/api/messages', { token: nodes[0].token, body: { to: 'NETWORK', message: 'hello network' } })
    assert.equal(r.status, 202)
    assert.equal(r.data.delivered, true)
    for (const s of streams) {
      const m = await s.next('message', p => p.id === r.data.packet.id)
      assert.equal(m.data.message, 'hello network')
      assert.equal(m.data.from, nodes[0].nodeId)
      assert.equal(m.id, r.data.packet.seq)
    }
    streams.forEach(s => s.close())
  })

  test('targeted messages reach only the target', async () => {
    const [a, b, c] = await Promise.all(['TA', 'TB', 'TC'].map(n => register(core, n)))
    const [sa, sb, sc] = await Promise.all([a, b, c].map(n => connect(core, n.token)))
    await Promise.all([sa, sb, sc].map(s => s.next('ready')))
    const r = await api(core, 'POST', '/api/messages', { token: a.token, body: { to: b.nodeId, message: 'just for B' } })
    assert.equal(r.status, 202)
    await sb.next('message', p => p.id === r.data.packet.id)
    await sleep(100)
    assert.ok(!sc.events.some(e => e.event === 'message' && e.data.id === r.data.packet.id))
    assert.ok(!sa.events.some(e => e.event === 'message' && e.data.id === r.data.packet.id))
    ;[sa, sb, sc].forEach(s => s.close())
  })

  test('message errors', async () => {
    const a = await register(core, 'ME')
    const off = await register(core, 'Offline')
    assert.equal((await api(core, 'POST', '/api/messages', { body: { message: 'x' } })).status, 401)
    assert.equal((await api(core, 'POST', '/api/messages', { token: a.token, body: { message: '   ' } })).status, 400)
    assert.equal((await api(core, 'POST', '/api/messages', { token: a.token, body: { to: 'PN-NOPE', message: 'x' } })).status, 404)
    const r = await api(core, 'POST', '/api/messages', { token: a.token, body: { to: off.nodeId, message: 'x' } })
    assert.equal(r.status, 404)
    assert.equal(r.data.error, 'Target node is not online')
  })

  test('reconnect replays missed messages after the last event id', async () => {
    const a = await register(core, 'Replay A')
    const b = await register(core, 'Replay B')
    const sb = await connect(core, b.token)
    await sb.next('ready')
    const first = await api(core, 'POST', '/api/messages', { token: a.token, body: { message: 'before drop' } })
    const got = await sb.next('message', p => p.id === first.data.packet.id)
    sb.close()
    await sleep(50)
    const missed = await api(core, 'POST', '/api/messages', { token: a.token, body: { message: 'while away' } })
    const sb2 = await connect(core, b.token, `&since=${got.id}`)
    const replayed = await sb2.next('message', p => p.id === missed.data.packet.id)
    assert.equal(replayed.data.message, 'while away')
    assert.ok(!sb2.events.some(e => e.event === 'message' && e.data.id === first.data.packet.id))
    sb2.close()
  })

  test('token rotation and revocation', async () => {
    const n = await register(core, 'Rotate')
    const r = await api(core, 'POST', '/api/nodes/token/rotate', { token: n.token })
    assert.equal(r.status, 200)
    assert.equal((await api(core, 'GET', '/api/nodes/me', { token: n.token })).status, 401)
    assert.equal((await api(core, 'GET', '/api/nodes/me', { token: r.data.token })).status, 200)
    const s = await connect(core, r.data.token)
    await s.next('ready')
    assert.deepEqual((await api(core, 'DELETE', '/api/nodes/me', { token: r.data.token })).data, { revoked: true })
    await s.next('closed', d => d.reason === 'revoked')
    assert.equal((await api(core, 'GET', '/api/nodes/me', { token: r.data.token })).status, 401)
  })

  test('unknown endpoints and methods', async () => {
    assert.equal((await api(core, 'GET', '/api/nope')).status, 404)
    assert.equal((await api(core, 'GET', '/api/messages')).status, 405)
  })

  test('CORS allow-list', async () => {
    const ok = await api(core, 'OPTIONS', '/api/health', { headers: { Origin: 'http://localhost:5173' } })
    assert.equal(ok.status, 204)
    assert.equal(ok.headers.get('access-control-allow-origin'), 'http://localhost:5173')
    const bad = await api(core, 'GET', '/api/health', { headers: { Origin: 'https://evil.example' } })
    assert.equal(bad.headers.get('access-control-allow-origin'), null)
  })

  test('registration is rate limited', async () => {
    const limited = await startCore({ registerLimit: 2 })
    assert.equal((await api(limited, 'POST', '/api/nodes/register', { body: { name: '1' } })).status, 201)
    assert.equal((await api(limited, 'POST', '/api/nodes/register', { body: { name: '2' } })).status, 201)
    assert.equal((await api(limited, 'POST', '/api/nodes/register', { body: { name: '3' } })).status, 429)
    await limited.close()
  })
})

describe('persistence', () => {
  test('nodes and tokens survive a core restart', async () => {
    const dir = mkdtempSync(join(tmpdir(), 'pruden-core-'))
    try {
      const dbPath = join(dir, 'core.db')
      const c1 = await startCore({ dbPath })
      const n = await register(c1, 'Persistent')
      const s = await connect(c1, n.token)
      await s.next('ready')
      s.close()
      await c1.close()
      const c2 = await startCore({ dbPath })
      const me = await api(c2, 'GET', '/api/nodes/me', { token: n.token })
      assert.equal(me.status, 200)
      assert.equal(me.data.node.nodeId, n.nodeId)
      assert.equal(me.data.node.status, 'AWAY')
      assert.equal((await api(c2, 'GET', '/api/health')).data.nodes, 1)
      await c2.close()
    } finally { rmSync(dir, { recursive: true, force: true }) }
  })
})

describe('commerce gateway and static files', () => {
  test('proxies shop paths to the commerce service and reports 503 when it is down', async () => {
    const seen = []
    const upstream = createServer((req, res) => {
      seen.push(req.url)
      res.writeHead(200, { 'Content-Type': 'application/json' })
      res.end('{"packages":[]}')
    })
    await new Promise(r => upstream.listen(0, '127.0.0.1', r))
    const core = await startCore({ commerceUrl: `http://127.0.0.1:${upstream.address().port}` })
    const r = await api(core, 'GET', '/api/shop/packages?x=1')
    assert.equal(r.status, 200)
    assert.deepEqual(r.data, { packages: [] })
    assert.equal((await api(core, 'GET', '/admin/deliveries')).status, 200)
    assert.deepEqual(seen, ['/api/packages?x=1', '/admin/deliveries'])
    await api(core, 'GET', '/administrator')          // look-alike path must NOT go to commerce
    assert.equal(seen.length, 2)
    await new Promise(r => upstream.close(r))
    const down = await api(core, 'GET', '/api/shop/packages')
    assert.equal(down.status, 503)
    await core.close()
  })

  test('serves the built frontend with SPA fallback and blocks path traversal', async () => {
    const dist = mkdtempSync(join(tmpdir(), 'pruden-dist-'))
    try {
      mkdirSync(join(dist, 'assets'))
      writeFileSync(join(dist, 'index.html'), '<html>PRUDEN</html>')
      writeFileSync(join(dist, 'assets', 'app.js'), 'console.log(1)')
      const core = await startCore({ distDir: dist })
      const page = await fetch(core.base + '/network')
      assert.equal(await page.text(), '<html>PRUDEN</html>')
      const js = await fetch(core.base + '/assets/app.js')
      assert.match(js.headers.get('content-type'), /javascript/)
      assert.match(js.headers.get('cache-control'), /immutable/)
      assert.equal((await fetch(core.base + '/assets/missing.js')).status, 404)
      const trav = await fetch(core.base + '/..%2f..%2fetc%2fpasswd')
      assert.ok(!(await trav.text()).includes('root:'))
      await core.close()
    } finally { rmSync(dist, { recursive: true, force: true }) }
  })
})
