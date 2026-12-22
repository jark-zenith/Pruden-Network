// Client for the PRUDEN Network Core (and the commerce service behind its /api/shop gateway).
import type { NetworkNode } from './data'

export const apiBase: string = import.meta.env.VITE_API_URL || (import.meta.env.DEV ? 'http://localhost:8787' : '')
export const apiUrl = (path: string) => apiBase + path

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) { super(message); this.status = status }
}

export async function call<T>(path: string, init: { method?: string; token?: string; body?: unknown; signal?: AbortSignal } = {}): Promise<T> {
  let res: Response
  try {
    res = await fetch(apiUrl(path), {
      method: init.method ?? (init.body !== undefined ? 'POST' : 'GET'),
      headers: {
        ...(init.body !== undefined ? { 'Content-Type': 'application/json' } : {}),
        ...(init.token ? { Authorization: 'Bearer ' + init.token } : {}),
      },
      body: init.body !== undefined ? JSON.stringify(init.body) : undefined,
      signal: init.signal,
    })
  } catch (e) {
    if (e instanceof DOMException && e.name === 'AbortError') throw e
    throw new ApiError(0, 'PRUDEN Network Core is unreachable')
  }
  const text = await res.text()
  let data: unknown = null
  try { data = text ? JSON.parse(text) : null } catch { /* not JSON */ }
  if (!res.ok) {
    const msg = (data as { error?: string } | null)?.error
    throw new ApiError(res.status, msg || (res.status === 404 ? 'Not available on this server' : `Request failed (${res.status})`))
  }
  if (data === null) throw new ApiError(res.status, 'PRUDEN Network Core is not reachable from this site')
  return data as T
}

export type Health = { ok: boolean; service: string; version: string; nodes: number; online: number; uptime: number }
export type Packet = { id: string; seq?: number; from: string; fromName: string; to: string; message: string; timestamp: string }
export type Session = { nodeId: string; token: string; name: string }

export const core = {
  health: (signal?: AbortSignal) => call<Health>('/api/health', { signal }),
  register: (name: string, type: string) => call<{ nodeId: string; token: string; node: NetworkNode }>('/api/nodes/register', { body: { name, type } }),
  me: (token: string) => call<{ node: NetworkNode }>('/api/nodes/me', { token }),
  ticket: (token: string) => call<{ ticket: string; expiresIn: number }>('/api/events/ticket', { method: 'POST', token }),
  send: (token: string, to: string, message: string) => call<{ delivered: boolean; recipients: number; packet: Packet }>('/api/messages', { token, body: { to, message } }),
  disconnect: (token: string) => call<{ disconnected: boolean }>('/api/nodes/disconnect', { method: 'POST', token }),
  rotate: (token: string) => call<{ nodeId: string; token: string }>('/api/nodes/token/rotate', { method: 'POST', token }),
  forget: (token: string) => call<{ revoked: boolean }>('/api/nodes/me', { method: 'DELETE', token }),
}

// ---- commerce (PRUDEN Connect shop) ----
export type ShopPackage = { id: number; category: 'data' | 'airtime' | 'sms'; name: string; price: number; amount: number; validityHours: number; display: string; validity: string }
export type ShopCatalog = { business: string; till: string; testMode: boolean; packages: ShopPackage[] }
export type ShopOrder = {
  ref: string; status: 'pending' | 'paid' | 'delivering' | 'awaiting' | 'fulfilled' | 'failed' | 'refund'; amount: number; note: string
  package: { id: number; name: string; category: ShopPackage['category'] }; phone: string; recipient: string; receipt: string | null
  codes: string[]; testMode: boolean
}
export const shop = {
  catalog: () => call<ShopCatalog>('/api/shop/packages'),
  order: (ref: string) => call<{ order: ShopOrder }>(`/api/shop/orders/${encodeURIComponent(ref)}`),
  buy: (packageId: number, phone: string, recipient: string) => call<{ order: ShopOrder }>('/api/shop/orders', { body: { packageId, phone, recipient } }),
  simulate: (ref: string, approve: boolean) => call<{ order: ShopOrder }>(`/api/shop/orders/${encodeURIComponent(ref)}/simulate`, { body: { approve } }),
}
