import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { Check, Copy, KeyRound, Monitor, Power, Radio, RefreshCw, Send, Server, ShieldCheck, Smartphone, Trash2, Wifi } from 'lucide-react'
import { ApiError, apiUrl, core, type Packet, type Session } from './api'
import type { NetworkNode } from './data'
import { formatUptime, useCoreHealth } from './useCoreHealth'

const STORAGE_KEY = 'pruden-node'   // same key as v0.1
type Link = 'connecting' | 'live' | 'reconnecting' | 'offline'

function loadSession(): Session | null {
  try {
    const s = JSON.parse(localStorage.getItem(STORAGE_KEY) || 'null')
    return s && typeof s.nodeId === 'string' && typeof s.token === 'string' ? s : null
  } catch { return null }
}
const saveSession = (s: Session | null) => s ? localStorage.setItem(STORAGE_KEY, JSON.stringify(s)) : localStorage.removeItem(STORAGE_KEY)
const errorText = (e: unknown, fallback: string) => e instanceof Error ? e.message : fallback

function NodeIcon({ type }: { type: string }) {
  if (type === 'MOBILE' || type === 'ANDROID') return <Smartphone size={17} />
  if (type === 'WEB' || type === 'DESKTOP') return <Monitor size={17} />
  return <Server size={17} />
}

const LINK_LABEL: Record<Link, string> = {
  connecting: 'CONNECTING', live: 'LIVE', reconnecting: 'RECONNECTING', offline: 'OFFLINE',
}

export function NetworkConsole() {
  const health = useCoreHealth(15_000)
  const [session, setSession] = useState<Session | null>(loadSession)
  const [name, setName] = useState(session?.name ?? '')
  const [nodes, setNodes] = useState<NetworkNode[]>([])
  const [messages, setMessages] = useState<Packet[]>([])
  const [link, setLink] = useState<Link>('connecting')
  const [attempt, setAttempt] = useState(0)
  const [paused, setPaused] = useState(false)
  const [message, setMessage] = useState('')
  const [target, setTarget] = useState('NETWORK')
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [copied, setCopied] = useState(false)
  const lastSeq = useRef<number | null>(null)
  const logRef = useRef<HTMLDivElement>(null)
  const nodeType = useMemo(() => /Android/i.test(navigator.userAgent) ? 'ANDROID' : /iPhone|Mobile/i.test(navigator.userAgent) ? 'MOBILE' : 'WEB', [])

  const dropIdentity = useCallback((reason: string) => {
    saveSession(null); setSession(null); setNodes([]); setMessages([]); lastSeq.current = null; setError(reason)
  }, [])

  const addPacket = useCallback((p: Packet) => {
    if (p.seq) lastSeq.current = Math.max(lastSeq.current ?? 0, p.seq)
    setMessages(prev => prev.some(m => m.id === p.id) ? prev : [...prev.slice(-79), p])
  }, [])

  // Live link: single-use ticket -> EventSource; reconnects with backoff and replays missed messages.
  useEffect(() => {
    if (!session || paused) return
    let cancelled = false
    let source: EventSource | null = null
    let timer: ReturnType<typeof setTimeout> | undefined
    let tries = 0

    const retry = () => {
      if (cancelled) return
      tries += 1
      setAttempt(tries); setLink('reconnecting')
      timer = setTimeout(open, Math.min(30_000, 1000 * 2 ** Math.min(tries - 1, 5)))
    }
    async function open() {
      try {
        const { ticket } = await core.ticket(session!.token)
        if (cancelled) return
        const qs = new URLSearchParams({ ticket })
        if (lastSeq.current != null) qs.set('since', String(lastSeq.current))
        source = new EventSource(apiUrl('/api/events?' + qs))
        source.addEventListener('ready', () => { tries = 0; setAttempt(0); setLink('live'); setError('') })
        source.addEventListener('nodes', e => setNodes(JSON.parse((e as MessageEvent).data)))
        source.addEventListener('message', e => addPacket(JSON.parse((e as MessageEvent).data)))
        source.addEventListener('closed', e => {
          const { reason } = JSON.parse((e as MessageEvent).data)
          source?.close()
          if (reason === 'revoked') dropIdentity('This device was removed from PRUDEN Network.')
          else if (reason === 'disconnected') { setPaused(true); setLink('offline') }
          else retry()
        })
        source.onerror = () => { source?.close(); retry() }
      } catch (e) {
        if (cancelled) return
        if (e instanceof ApiError && e.status === 401) dropIdentity('This device identity is no longer valid on the core. Enroll it again.')
        else retry()
      }
    }
    open()
    return () => { cancelled = true; clearTimeout(timer); source?.close() }
  }, [session, paused, addPacket, dropIdentity])

  useEffect(() => { logRef.current?.scrollTo({ top: logRef.current.scrollHeight }) }, [messages])

  const run = async (fn: () => Promise<void>) => {
    setBusy(true); setError(''); setNotice('')
    try { await fn() } catch (e) {
      if (e instanceof ApiError && e.status === 401) dropIdentity('This device identity is no longer valid on the core. Enroll it again.')
      else setError(errorText(e, 'Request failed'))
    } finally { setBusy(false) }
  }

  const register = () => run(async () => {
    if (!name.trim()) throw new Error('Give this device a name first.')
    const data = await core.register(name, nodeType)
    const next = { nodeId: data.nodeId, token: data.token, name: data.node.name }
    saveSession(next); setLink('connecting'); setPaused(false); setNodes([data.node]); setSession(next)
  })
  const send = () => run(async () => {
    if (!session || !message.trim()) return
    const r = await core.send(session.token, target, message)
    addPacket(r.packet); setMessage('')
  })
  const goOffline = () => run(async () => {
    if (!session) return
    await core.disconnect(session.token)
    setPaused(true); setLink('offline')
  })
  const goOnline = () => { setPaused(false); setLink('connecting'); setError('') }
  const rotate = () => run(async () => {
    if (!session) return
    const r = await core.rotate(session.token)
    const next = { ...session, token: r.token }
    saveSession(next); setLink('connecting'); setSession(next)
    setNotice('Access token rotated. The old token no longer works.')
  })
  const forget = () => run(async () => {
    if (!session || !confirm('Remove this device from PRUDEN Network? Its node ID and token will stop working.')) return
    await core.forget(session.token).catch(e => { if (!(e instanceof ApiError && e.status === 401)) throw e })
    dropIdentity('')
  })
  const copyId = async () => {
    if (!session) return
    await navigator.clipboard?.writeText(session.nodeId)
    setCopied(true); setTimeout(() => setCopied(false), 1200)
  }

  const coreBar = (
    <div className={`core-bar core-${health.state}`}>
      <span><i className="core-dot" />CORE {health.state === 'online' ? 'ONLINE' : health.state === 'checking' ? 'CHECKING' : 'UNREACHABLE'}</span>
      {health.health && <>
        <span>v{health.health.version}</span>
        <span>{health.health.online} ONLINE / {health.health.nodes} ENROLLED</span>
        <span>UPTIME {formatUptime(health.health.uptime)}</span>
      </>}
      {health.state === 'unreachable' && <span className="core-hint">The Network Core is not reachable from this site. Run <code>npm start</code> or set <code>VITE_API_URL</code>.</span>}
    </div>
  )

  if (!session) return <>
    {coreBar}
    <section className="console-card enroll-card">
      <div className="console-orbit"><Radio size={30} /></div>
      <div>
        <span className="eyebrow">NODE ENROLLMENT</span>
        <h2>CONNECT THIS DEVICE</h2>
        <p>Register this browser as a PRUDEN Network node. It receives a unique network identity and a private access token that stays on this device.</p>
        <div className="form-row">
          <input value={name} onChange={e => setName(e.target.value)} onKeyDown={e => e.key === 'Enter' && register()} placeholder="e.g. Jark's Workstation" maxLength={48} />
          <button className="button button-primary" onClick={register} disabled={busy || health.state === 'unreachable'}><Wifi size={16} /> Connect node</button>
        </div>
        {error && <p className="error-text">{error}</p>}
      </div>
    </section>
  </>

  const online = nodes.filter(n => n.status === 'ONLINE')
  const targets = online.filter(n => n.nodeId !== session.nodeId)
  const secure = location.protocol === 'https:' || apiUrl('').startsWith('https:')

  return <>
    {coreBar}
    <section className="network-console">
      <div className="console-header">
        <div>
          <span className="eyebrow">PRUDEN NETWORK CORE / LIVE CONSOLE</span>
          <h2>{session.name} <span className={`link-badge link-${link}`}>{LINK_LABEL[link]}{link === 'reconnecting' && attempt > 0 ? ` · TRY ${attempt}` : ''}</span></h2>
        </div>
        <div className="console-actions">
          <button className="icon-button" onClick={copyId} title="Copy node ID">{copied ? <Check size={16} /> : <Copy size={16} />}</button>
          <button className="icon-button" onClick={rotate} disabled={busy} title="Rotate access token"><KeyRound size={16} /></button>
          {paused
            ? <button className="button button-primary" onClick={goOnline} disabled={busy}><RefreshCw size={15} /> Go online</button>
            : <button className="button button-ghost" onClick={goOffline} disabled={busy}><Power size={15} /> Go offline</button>}
          <button className="icon-button danger" onClick={forget} disabled={busy} title="Remove this device from the network"><Trash2 size={16} /></button>
        </div>
      </div>
      {error && <div className="console-error">{error}</div>}
      {notice && <div className="console-notice">{notice}</div>}
      <div className="console-grid">
        <div className="nodes-panel">
          <div className="panel-label"><span>NODES · {online.length} ONLINE</span><b>{nodes.length}</b></div>
          {nodes.length === 0 && <div className="empty-log"><span>{link === 'live' ? 'No nodes enrolled yet.' : 'Waiting for the live link…'}</span></div>}
          {nodes.map(n => <div className={`node-row node-${n.status.toLowerCase()}`} key={n.nodeId}>
            <span className="node-icon"><NodeIcon type={n.type} /></span>
            <div><strong>{n.name}{n.nodeId === session.nodeId ? ' · THIS NODE' : ''}</strong>
              <small>{n.nodeId} / {n.type} / {n.status}{n.status !== 'ONLINE' ? ` · seen ${new Date(n.lastSeen).toLocaleString()}` : ''}</small></div>
            <i className={n.status === 'ONLINE' ? 'node-online' : n.status === 'AWAY' ? 'node-away' : ''} title={n.status} />
          </div>)}
        </div>
        <div className="message-panel">
          <div className="panel-label"><span>NETWORK LINK</span><ShieldCheck size={15} /></div>
          <div className="message-log" ref={logRef}>
            {messages.length === 0
              ? <div className="empty-log"><Radio size={22} /><span>{link === 'live' ? 'Channel ready.' : 'Channel not connected.'}<br />Send a packet across PRUDEN Network.</span></div>
              : messages.map(m => <div className={`message-line${m.from === session.nodeId ? ' own' : ''}`} key={m.id}>
                <small>{m.fromName} → {m.to === 'NETWORK' ? 'NETWORK' : (nodes.find(n => n.nodeId === m.to)?.name ?? m.to)} · {new Date(m.timestamp).toLocaleTimeString()}</small>
                <p>{m.message}</p>
              </div>)}
          </div>
          <div className="message-compose">
            <select value={target} onChange={e => setTarget(e.target.value)}>
              <option value="NETWORK">NETWORK BROADCAST</option>
              {targets.map(n => <option key={n.nodeId} value={n.nodeId}>{n.name}</option>)}
              {target !== 'NETWORK' && !targets.some(t => t.nodeId === target) &&
                <option value={target}>{nodes.find(n => n.nodeId === target)?.name ?? target} · OFFLINE</option>}
            </select>
            <input value={message} onChange={e => setMessage(e.target.value)} onKeyDown={e => e.key === 'Enter' && send()} placeholder={link === 'live' ? 'Transmit a message...' : 'Link offline'} maxLength={1000} disabled={link !== 'live'} />
            <button className="button button-primary" onClick={send} disabled={busy || link !== 'live' || !message.trim()} aria-label="Send"><Send size={16} /></button>
          </div>
        </div>
      </div>
      <div className="console-footer">
        <span><ShieldCheck size={14} /> AUTHENTICATED NODE</span>
        <span>NODE ID <b>{session.nodeId}</b></span>
        <span>TRANSPORT {secure ? 'HTTPS (TLS)' : 'HTTP · NOT ENCRYPTED'} + SSE</span>
      </div>
    </section>
  </>
}
