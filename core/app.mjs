// PRUDEN Network Core: node identity, presence, live signals, messaging, and the gateway
// to the PRUDEN commerce service. Standard library only.
import { createServer, request as httpRequest } from 'node:http'
import { readFile, stat } from 'node:fs/promises'
import { extname, join, normalize, sep } from 'node:path'
import { randomUUID } from 'node:crypto'
import { openStore } from './store.mjs'
import { RateLimiter, TicketBook, hashToken, newNodeId, newToken } from './security.mjs'

export const VERSION = '0.2.0'
const MAX_BODY = 16 * 1024
const HEARTBEAT_MS = 20_000
const NODE_TYPES = /^[A-Z0-9_-]{1,24}$/
const MIME = {
  '.html': 'text/html; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.css': 'text/css; charset=utf-8',
  '.svg': 'image/svg+xml', '.png': 'image/png', '.webp': 'image/webp', '.ico': 'image/x-icon', '.json': 'application/json',
  '.woff2': 'font/woff2', '.txt': 'text/plain; charset=utf-8',
}
// Paths served by the PRUDEN commerce service (Python) behind this core.
const COMMERCE_PREFIXES = ['/api/shop/', '/admin', '/mpesa/', '/wifi', '/sms', '/check', '/mock/']

class HttpError extends Error {
  constructor(status, message) { super(message); this.status = status }
}

export function createCore(options = {}) {
  const env = process.env
  const config = {
    dbPath: options.dbPath ?? env.PRUDEN_DB ?? join(process.cwd(), 'data', 'pruden-core.db'),
    distDir: options.distDir ?? join(process.cwd(), 'dist'),
    basePath: (options.basePath ?? env.PRUDEN_BASE_PATH ?? '/').replace(/\/?$/, '/'),
    allowedOrigins: new Set((options.allowedOrigins ?? env.PRUDEN_ALLOWED_ORIGINS ??
      'http://localhost:5173,http://127.0.0.1:5173').split(',').map(s => s.trim()).filter(Boolean)),
    commerceUrl: options.commerceUrl ?? env.PRUDEN_COMMERCE_URL ?? 'http://127.0.0.1:8080',
    allowQueryToken: options.allowQueryToken ?? env.PRUDEN_ALLOW_QUERY_TOKEN !== '0',
    trustProxy: options.trustProxy ?? env.PRUDEN_TRUST_PROXY === '1',
    heartbeatMs: options.heartbeatMs ?? HEARTBEAT_MS,
    log: options.log ?? ((...a) => console.log(new Date().toISOString(), ...a)),
  }
  const store = openStore(config.dbPath)
  const tickets = new TicketBook(options.ticketTtlMs ?? 60_000)
  const registerLimit = new RateLimiter(options.registerLimit ?? 10, 10 * 60_000)
  const messageLimit = new RateLimiter(options.messageLimit ?? 60, 60_000)
  const streams = new Map()   // nodeId -> Set<ServerResponse>
  const started = Date.now()

  // ---------- helpers ----------
  const publicNode = n => ({
    nodeId: n.node_id, name: n.name, type: n.type,
    status: streams.get(n.node_id)?.size ? 'ONLINE' : (n.status === 'ONLINE' ? 'AWAY' : n.status),
    connectedAt: n.connected_at, lastSeen: n.last_seen,
  })
  const publicNodes = () => store.nodes().map(publicNode)
  const onlineCount = () => [...streams.values()].filter(s => s.size).length
  const frame = (event, data, id) => `${id != null ? `id: ${id}\n` : ''}event: ${event}\ndata: ${JSON.stringify(data)}\n\n`
  const writeTo = (nodeId, chunk) => { for (const res of streams.get(nodeId) || []) res.write(chunk) }
  const broadcastAll = chunk => { for (const set of streams.values()) for (const res of set) res.write(chunk) }
  const announceNodes = () => broadcastAll(frame('nodes', publicNodes()))
  const packetOf = m => ({ id: m.id, seq: m.seq, from: m.from_id, fromName: m.from_name, to: m.to_id, message: m.body, timestamp: m.ts })
  const clientIp = req => (config.trustProxy && String(req.headers['x-forwarded-for'] || '').split(',')[0].trim()) ||
    req.socket.remoteAddress || 'unknown'

  function json(res, status, data, headers = {}) {
    res.writeHead(status, { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'no-store', ...headers })
    res.end(JSON.stringify(data))
  }

  async function readJson(req) {
    const type = String(req.headers['content-type'] || '')
    let raw = ''
    for await (const chunk of req) {
      raw += chunk
      if (raw.length > MAX_BODY) throw new HttpError(413, 'Request body too large')
    }
    if (!raw) return {}
    if (type && !type.includes('application/json')) throw new HttpError(415, 'Send JSON (Content-Type: application/json)')
    try {
      const value = JSON.parse(raw)
      if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error()
      return value
    } catch { throw new HttpError(400, 'Request body must be a JSON object') }
  }

  function bearer(req) {
    const h = String(req.headers.authorization || '')
    return h.startsWith('Bearer ') ? h.slice(7).trim() : ''
  }

  function authenticate(req) {
    const token = bearer(req)
    const node = token && store.nodeByTokenHash(hashToken(token))
    if (!node) throw new HttpError(401, 'PRUDEN node authentication required')
    store.touch(node.node_id)
    return node
  }

  function closeStreams(nodeId, reason) {
    for (const res of streams.get(nodeId) || []) { res.write(frame('closed', { reason })); res.end() }
    streams.delete(nodeId)
  }

  function cors(req, res) {
    const origin = req.headers.origin
    if (origin && (config.allowedOrigins.has(origin) || config.allowedOrigins.has('*'))) {
      res.setHeader('Access-Control-Allow-Origin', origin)
      res.setHeader('Vary', 'Origin')
      res.setHeader('Access-Control-Allow-Headers', 'Authorization, Content-Type, Last-Event-ID')
      res.setHeader('Access-Control-Allow-Methods', 'GET, POST, DELETE, OPTIONS')
      res.setHeader('Access-Control-Max-Age', '600')
    }
  }

  // ---------- API routes ----------
  const routes = {
    'GET /api/health': (req, res) => json(res, 200, {
      ok: true, service: 'PRUDEN Network Core', version: VERSION,
      nodes: store.count(), online: onlineCount(), uptime: Math.round((Date.now() - started) / 1000),
      storage: 'sqlite', transport: ['https', 'sse'],
    }),

    'POST /api/nodes/register': async (req, res) => {
      if (!registerLimit.allow(clientIp(req))) throw new HttpError(429, 'Too many registrations. Try again later.')
      const input = await readJson(req)
      const name = String(input.name ?? '').trim().replace(/\s+/g, ' ').slice(0, 48)
      const type = String(input.type ?? 'WEB').trim().toUpperCase().slice(0, 24) || 'WEB'
      if (!name) throw new HttpError(400, 'Node name is required')
      if (!NODE_TYPES.test(type)) throw new HttpError(400, 'Node type may only use A-Z, 0-9, _ and -')
      const token = newToken()
      let node
      for (let i = 0; i < 5 && !node; i++) {
        try { node = store.createNode({ nodeId: newNodeId(), name, type, tokenHash: hashToken(token) }) }
        catch (e) { if (!String(e.message).includes('UNIQUE')) throw e }
      }
      config.log('node registered', node.node_id, type)
      announceNodes()
      json(res, 201, { nodeId: node.node_id, token, node: publicNode(node) })
    },

    'GET /api/nodes': (req, res) => {
      const node = authenticate(req)
      json(res, 200, { nodes: publicNodes(), self: { nodeId: node.node_id, name: node.name } })
    },

    'GET /api/nodes/me': (req, res) => json(res, 200, { node: publicNode(authenticate(req)) }),

    'POST /api/nodes/heartbeat': (req, res) => json(res, 200, { ok: true, node: publicNode(authenticate(req)) }),

    'POST /api/nodes/disconnect': (req, res) => {
      const node = authenticate(req)
      tickets.revokeFor(node.node_id)
      closeStreams(node.node_id, 'disconnected')
      store.setStatus(node.node_id, 'OFFLINE')
      announceNodes()
      json(res, 200, { disconnected: true })
    },

    'POST /api/nodes/token/rotate': (req, res) => {
      const node = authenticate(req)
      const token = newToken()
      store.rotateToken(node.node_id, hashToken(token))
      tickets.revokeFor(node.node_id)
      json(res, 200, { nodeId: node.node_id, token })
    },

    'DELETE /api/nodes/me': (req, res) => {
      const node = authenticate(req)
      tickets.revokeFor(node.node_id)
      closeStreams(node.node_id, 'revoked')
      store.revoke(node.node_id)
      config.log('node revoked', node.node_id)
      announceNodes()
      json(res, 200, { revoked: true })
    },

    'POST /api/events/ticket': (req, res) => {
      const node = authenticate(req)
      json(res, 201, { ticket: tickets.issue(node.node_id), expiresIn: Math.round(tickets.ttl / 1000) })
    },

    'POST /api/messages': async (req, res) => {
      const sender = authenticate(req)
      if (!messageLimit.allow(sender.node_id)) throw new HttpError(429, 'Too many messages. Slow down.')
      const input = await readJson(req)
      const message = String(input.message ?? '').trim().slice(0, 1000)
      const to = String(input.to ?? 'NETWORK').trim() || 'NETWORK'
      if (!message) throw new HttpError(400, 'Message is required')
      if (to !== 'NETWORK') {
        if (!store.node(to)) throw new HttpError(404, 'Target node does not exist')
        if (!streams.get(to)?.size) throw new HttpError(404, 'Target node is not online')
      }
      const p = { id: randomUUID(), from: sender.node_id, fromName: sender.name, to, message, timestamp: new Date().toISOString() }
      p.seq = store.addMessage(p)
      const chunk = frame('message', p, p.seq)
      let recipients
      if (to === 'NETWORK') { broadcastAll(chunk); recipients = onlineCount() }
      else { writeTo(to, chunk); recipients = 1 }
      json(res, 202, { delivered: true, recipients, packet: p })
    },

    'GET /api/events': (req, res, url) => {
      // Preferred: single-use ticket. Native agents may send the Authorization header.
      // Deprecated: ?token= (kept for v0.1 clients; disable with PRUDEN_ALLOW_QUERY_TOKEN=0).
      let nodeId = null, deprecated = false
      const ticket = url.searchParams.get('ticket')
      if (ticket) nodeId = tickets.redeem(ticket)
      else if (bearer(req)) nodeId = store.nodeByTokenHash(hashToken(bearer(req)))?.node_id
      else if (url.searchParams.get('token') && config.allowQueryToken) {
        nodeId = store.nodeByTokenHash(hashToken(url.searchParams.get('token')))?.node_id
        deprecated = true
      }
      const node = nodeId && store.node(nodeId)
      if (!node) throw new HttpError(401, 'PRUDEN node authentication required')

      res.writeHead(200, {
        'Content-Type': 'text/event-stream', 'Cache-Control': 'no-cache', Connection: 'keep-alive', 'X-Accel-Buffering': 'no',
        ...(deprecated ? { Deprecation: 'true', Link: '</api/events/ticket>; rel="successor-version"' } : {}),
      })
      res.write('retry: 3000\n\n')
      if (!streams.has(node.node_id)) streams.set(node.node_id, new Set())
      streams.get(node.node_id).add(res)
      store.markConnected(node.node_id)
      res.write(frame('ready', { nodeId: node.node_id, network: 'PRUDEN', status: 'ONLINE', version: VERSION }))

      // Replay messages missed while reconnecting.
      const since = Number(req.headers['last-event-id'] ?? url.searchParams.get('since') ?? NaN)
      if (Number.isInteger(since) && since >= 0) {
        for (const m of store.messagesSince(since, node.node_id)) res.write(frame('message', packetOf(m), m.seq))
      }
      announceNodes()

      const heartbeat = setInterval(() => { res.write(': heartbeat\n\n'); store.touch(node.node_id) }, config.heartbeatMs)
      const cleanup = () => {
        clearInterval(heartbeat)
        const set = streams.get(node.node_id)
        if (!set?.delete(res)) return
        if (!set.size) {
          streams.delete(node.node_id)
          const current = store.node(node.node_id)
          if (current && current.status !== 'OFFLINE') store.setStatus(node.node_id, 'AWAY')
        }
        announceNodes()
      }
      req.on('close', cleanup)
      res.on('close', cleanup)
    },
  }

  // ---------- commerce gateway ----------
  function proxyCommerce(req, res, url) {
    const target = new URL(config.commerceUrl)
    const path = url.pathname.startsWith('/api/shop/') ? '/api/' + url.pathname.slice('/api/shop/'.length) : url.pathname
    const headers = { ...req.headers, host: target.host, 'x-forwarded-for': clientIp(req), 'x-forwarded-proto': 'http' }
    const upstream = httpRequest({
      hostname: target.hostname, port: target.port || 80, method: req.method, path: path + url.search, headers, timeout: 30_000,
    }, up => { res.writeHead(up.statusCode || 502, up.headers); up.pipe(res) })
    upstream.on('timeout', () => upstream.destroy(new Error('timeout')))
    upstream.on('error', () => {
      if (!res.headersSent) json(res, 503, { error: 'PRUDEN commerce service is offline' })
      else res.end()
    })
    req.pipe(upstream)
  }

  // ---------- static frontend ----------
  async function serveStatic(req, res, url) {
    let path = decodeURIComponent(url.pathname)
    if (path.startsWith(config.basePath)) path = '/' + path.slice(config.basePath.length)
    let file = normalize(join(config.distDir, path === '/' ? 'index.html' : path))
    if (!file.startsWith(config.distDir + sep)) file = join(config.distDir, 'index.html')
    try { if (!(await stat(file)).isFile()) throw new Error() } catch {
      // unknown asset -> 404; unknown page -> SPA index
      if (extname(path)) return json(res, 404, { error: 'Not found' })
      file = join(config.distDir, 'index.html')
    }
    let body
    try { body = await readFile(file) } catch {
      return json(res, 503, { error: 'Frontend not built. Run `npm run build`.' })
    }
    const immutable = file.includes(`${sep}assets${sep}`)
    res.writeHead(200, {
      'Content-Type': MIME[extname(file)] || 'application/octet-stream',
      'Cache-Control': immutable ? 'public, max-age=31536000, immutable' : 'no-cache',
      'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'same-origin',
    })
    res.end(req.method === 'HEAD' ? undefined : body)
  }

  // ---------- server ----------
  const server = createServer(async (req, res) => {
    let url
    try { url = new URL(req.url, 'http://core.local') } catch { return json(res, 400, { error: 'Bad request' }) }
    try {
      cors(req, res)
      if (COMMERCE_PREFIXES.some(p => p.endsWith('/') ? url.pathname.startsWith(p)
        : url.pathname === p || url.pathname.startsWith(p + '/'))) {
        return proxyCommerce(req, res, url)
      }
      if (url.pathname.startsWith('/api/')) {
        if (req.method === 'OPTIONS') { res.writeHead(204); return res.end() }
        res.setHeader('X-Content-Type-Options', 'nosniff')
        const handler = routes[`${req.method} ${url.pathname}`]
        if (!handler) {
          const known = Object.keys(routes).some(k => k.endsWith(' ' + url.pathname))
          throw new HttpError(known ? 405 : 404, known ? 'Method not allowed' : 'Unknown API endpoint')
        }
        return await handler(req, res, url)
      }
      if (req.method !== 'GET' && req.method !== 'HEAD') throw new HttpError(405, 'Method not allowed')
      return await serveStatic(req, res, url)
    } catch (error) {
      if (error instanceof HttpError) return res.headersSent ? res.end() : json(res, error.status, { error: error.message })
      config.log('core error', req.method, url.pathname, error)
      if (!res.headersSent) json(res, 500, { error: 'PRUDEN core error' })
      else res.end()
    }
  })

  function close() {
    for (const id of [...streams.keys()]) closeStreams(id, 'shutdown')
    return new Promise(resolve => server.close(() => { store.close(); resolve() }))
  }

  return { server, store, config, close }
}
