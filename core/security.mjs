import { createHash, randomBytes, randomUUID } from 'node:crypto'

export const newToken = () => 'pn_' + randomBytes(32).toString('base64url')
export const hashToken = token => createHash('sha256').update(token).digest('hex')
export const newNodeId = () => `PN-${randomUUID().split('-')[0].toUpperCase()}`

// Short-lived, single-use tickets so EventSource URLs never carry the long-lived node token.
export class TicketBook {
  constructor(ttlMs = 60_000) { this.ttl = ttlMs; this.tickets = new Map() }
  issue(nodeId) {
    this.sweep()
    const ticket = 'pt_' + randomBytes(24).toString('base64url')
    this.tickets.set(ticket, { nodeId, exp: Date.now() + this.ttl })
    return ticket
  }
  redeem(ticket) {
    const t = this.tickets.get(ticket)
    this.tickets.delete(ticket)
    return t && t.exp > Date.now() ? t.nodeId : null
  }
  revokeFor(nodeId) { for (const [k, v] of this.tickets) if (v.nodeId === nodeId) this.tickets.delete(k) }
  sweep() { const t = Date.now(); for (const [k, v] of this.tickets) if (v.exp <= t) this.tickets.delete(k) }
}

export class RateLimiter {
  constructor(limit, windowMs) { this.limit = limit; this.windowMs = windowMs; this.hits = new Map() }
  allow(key) {
    const t = Date.now()
    const recent = (this.hits.get(key) || []).filter(h => h > t - this.windowMs)
    if (recent.length >= this.limit) { this.hits.set(key, recent); return false }
    recent.push(t); this.hits.set(key, recent)
    if (this.hits.size > 10_000) for (const [k, v] of this.hits) if (!v.length || v.at(-1) < t - this.windowMs) this.hits.delete(k)
    return true
  }
}
