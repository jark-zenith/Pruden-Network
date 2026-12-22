import { useEffect, useState } from 'react'
import { ApiError, core, type Health } from './api'

export type CoreStatus = { state: 'checking' | 'online' | 'unreachable'; health?: Health; error?: string }

// Real core status from GET /api/health, refreshed every 30 s.
export function useCoreHealth(intervalMs = 30_000): CoreStatus {
  const [status, setStatus] = useState<CoreStatus>({ state: 'checking' })
  useEffect(() => {
    let ctrl = new AbortController()
    const check = async () => {
      ctrl.abort(); ctrl = new AbortController()
      try { setStatus({ state: 'online', health: await core.health(ctrl.signal) }) }
      catch (e) {
        if (e instanceof DOMException && e.name === 'AbortError') return
        setStatus({ state: 'unreachable', error: e instanceof ApiError ? e.message : 'Unreachable' })
      }
    }
    check()
    const t = setInterval(check, intervalMs)
    return () => { clearInterval(t); ctrl.abort() }
  }, [intervalMs])
  return status
}

export const formatUptime = (s: number) =>
  s < 60 ? `${s}s` : s < 3600 ? `${Math.floor(s / 60)}m` : s < 86400 ? `${Math.floor(s / 3600)}h ${Math.floor(s % 3600 / 60)}m` : `${Math.floor(s / 86400)}d ${Math.floor(s % 86400 / 3600)}h`
