import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { ArrowUpRight, CheckCircle2, Clock, MessageSquare, Phone, Wifi, XCircle } from 'lucide-react'
import { ApiError, shop, type ShopCatalog, type ShopOrder, type ShopPackage } from './api'
import { PageFrame } from './components'

const CATEGORIES: { id: ShopPackage['category']; label: string; icon: typeof Wifi }[] = [
  { id: 'data', label: 'DATA', icon: Wifi },
  { id: 'airtime', label: 'AIRTIME', icon: Phone },
  { id: 'sms', label: 'SMS', icon: MessageSquare },
]
const WAITING = new Set<ShopOrder['status']>(['pending', 'paid', 'delivering', 'awaiting'])
const message = (e: unknown) => e instanceof ApiError && e.status === 503
  ? 'The PRUDEN Connect shop service is offline right now. Please try again shortly.'
  : e instanceof Error ? e.message : 'Something went wrong'

function TestModeBanner() {
  return <div className="shop-banner">TEST MODE · payments are simulated, no real money moves</div>
}

export function Shop() {
  const navigate = useNavigate()
  const [catalog, setCatalog] = useState<ShopCatalog | null>(null)
  const [loadError, setLoadError] = useState('')
  const [category, setCategory] = useState<ShopPackage['category']>('data')
  const [selected, setSelected] = useState<ShopPackage | null>(null)
  const [phone, setPhone] = useState('')
  const [recipient, setRecipient] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let live = true
    shop.catalog().then(c => live && setCatalog(c)).catch(e => live && setLoadError(message(e)))
    return () => { live = false }
  }, [])

  const buy = async () => {
    if (!selected) return
    setBusy(true); setError('')
    try {
      const { order } = await shop.buy(selected.id, phone, recipient)
      navigate(`/shop/order/${order.ref}`)
    } catch (e) { setError(message(e)) } finally { setBusy(false) }
  }

  const what = { data: 'the data code', airtime: 'the airtime', sms: 'the SMS code' }

  return <PageFrame eyebrow="PRUDEN CONNECT" title="DATA. AIRTIME. SMS." copy="Choose a package, enter your M-Pesa number (or buy for someone else), and confirm with your M-Pesa PIN on your phone.">
    {catalog?.testMode && <TestModeBanner />}
    {loadError && <div className="console-error shop-error">{loadError}</div>}
    {!catalog && !loadError && <p className="shop-muted">Loading packages…</p>}
    {catalog && <>
      <div className="shop-tabs" role="tablist">
        {CATEGORIES.map(({ id, label, icon: Icon }) => <button key={id} role="tab" aria-selected={category === id}
          className={category === id ? 'is-active' : ''} onClick={() => { setCategory(id); setSelected(null) }}><Icon size={15} /> {label}</button>)}
      </div>
      <div className="shop-grid">
        {catalog.packages.filter(p => p.category === category).map(p =>
          <button key={p.id} className={`shop-card${selected?.id === p.id ? ' is-selected' : ''}`} onClick={() => { setSelected(p); setError('') }}>
            <span className="eyebrow">{p.name}</span>
            <strong>{p.display}</strong>
            {p.category !== 'airtime' && <small>VALID {p.validity.toUpperCase()}</small>}
            <span className="shop-price">KES {p.price}</span>
          </button>)}
        {catalog.packages.filter(p => p.category === category).length === 0 && <p className="shop-muted">No packages in this category yet.</p>}
      </div>
      {selected && <section className="console-card shop-checkout">
        <div>
          <span className="eyebrow">CHECKOUT</span>
          <h2>{selected.name} · KES {selected.price}</h2>
          <label>YOUR M-PESA NUMBER (YOU PAY)
            <input value={phone} onChange={e => setPhone(e.target.value)} inputMode="tel" placeholder="07XX XXX XXX" autoComplete="tel" /></label>
          <label>BUYING FOR ANOTHER NUMBER? (OPTIONAL)
            <input value={recipient} onChange={e => setRecipient(e.target.value)} inputMode="tel" placeholder="Leave empty for yourself" /></label>
          <p className="shop-muted">You will get an M-Pesa prompt to pay KES {selected.price} to {catalog.business} (Till {catalog.till}).
            {recipient.trim() ? ` ${what[selected.category]} goes to ${recipient.trim()} by SMS.` : ''}</p>
          {error && <p className="error-text">{error}</p>}
          <button className="button button-primary" onClick={buy} disabled={busy || !phone.trim()}>{busy ? 'Sending prompt…' : `Pay KES ${selected.price}`}</button>
        </div>
      </section>}
    </>}
  </PageFrame>
}

export function ShopOrderPage() {
  const { ref = '' } = useParams()
  const [order, setOrder] = useState<ShopOrder | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  useEffect(() => {
    let live = true
    let timer: ReturnType<typeof setTimeout>
    const poll = async () => {
      try {
        const { order } = await shop.order(ref)
        if (!live) return
        setOrder(order); setError('')
        if (WAITING.has(order.status)) timer = setTimeout(poll, 3000)
      } catch (e) {
        if (!live) return
        setError(message(e))
        if (!(e instanceof ApiError && e.status === 404)) timer = setTimeout(poll, 5000)
      }
    }
    poll()
    return () => { live = false; clearTimeout(timer) }
  }, [ref])

  const simulate = async (approve: boolean) => {
    setBusy(true)
    try { setOrder((await shop.simulate(ref, approve)).order) } catch (e) { setError(message(e)) } finally { setBusy(false) }
  }

  const forOther = order && order.recipient !== order.phone ? ` · for ${order.recipient}` : ''
  return <PageFrame eyebrow={`PRUDEN CONNECT / ORDER ${ref}`} title="YOUR ORDER" copy={order ? `${order.package.name} · KES ${order.amount}${forOther}` : 'Checking your order…'}>
    {order?.testMode && <TestModeBanner />}
    {error && <div className="console-error shop-error">{error}</div>}
    {order && <section className="console-card shop-status">
      {order.status === 'pending' && <>
        <Clock size={28} className="pulse" />
        <div><h2>ENTER YOUR M-PESA PIN</h2><p>Check your phone ({order.phone}) and enter your PIN. This page updates by itself.</p>
          {order.testMode && <div className="shop-sim"><span className="eyebrow">SIMULATE THE CUSTOMER'S PHONE</span>
            <button className="button button-primary" disabled={busy} onClick={() => simulate(true)}>Approve payment</button>
            <button className="button button-ghost" disabled={busy} onClick={() => simulate(false)}>Cancel</button></div>}</div>
      </>}
      {(order.status === 'paid' || order.status === 'delivering' || order.status === 'awaiting') && <>
        <CheckCircle2 size={28} className="ok" />
        <div><h2>PAYMENT RECEIVED</h2><p>Your {order.package.name} is being sent to {order.recipient}. You will get an SMS when it is delivered, usually within a few minutes.</p></div>
      </>}
      {order.status === 'fulfilled' && <>
        <CheckCircle2 size={28} className="ok" />
        <div><h2>DELIVERED</h2>
          {order.codes.length > 0
            ? <><p>Here is your code (also sent by SMS to {order.recipient}):</p>{order.codes.map(c => <div className="shop-code" key={c}>{c}</div>)}</>
            : <p>{order.package.name} was sent to {order.recipient}.</p>}
          {order.receipt && <p className="shop-muted">M-Pesa receipt {order.receipt}</p>}</div>
      </>}
      {(order.status === 'failed' || order.status === 'refund') && <>
        <XCircle size={28} className="bad" />
        <div><h2>{order.status === 'refund' ? 'REFUND DUE' : 'NOT COMPLETED'}</h2>
          <p>{order.status === 'refund' ? 'We could not send this package. Your money will be refunded to M-Pesa.' : order.note || 'The payment was not completed.'}</p>
          <Link className="button button-primary" to="/shop">Back to packages <ArrowUpRight size={15} /></Link></div>
      </>}
    </section>}
  </PageFrame>
}
