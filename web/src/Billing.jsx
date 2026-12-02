import { useEffect, useState } from 'react'
import './billing.css'
import { getJSON } from './api.js'
import { Check, Info, LoaderCircle, Wallet, Warning } from './icons.jsx'

const CATEGORY = { chat: 'Chat and context models', multimodal: 'Multimodal models', image: 'Image generation', video: 'Video generation', compute: 'Servers and rendering', other: 'Other' }
const MODE = {
  prepaid: ['Prepaid', 'You pay in advance. Usage is taken from your balance.'],
  postpaid: ['Invoice', 'Usage is invoiced monthly, up to your credit limit.'],
  internal: ['Owner', 'Your own workspace: usage is recorded, never blocked or charged.']
}
const TYPE = { deposit: 'Payment', grant: 'Credit from Kaelia', refund: 'Refund', adjustment: 'Adjustment', usage: 'Usage' }
const money = value => value == null ? '—' : `${Number(value) < 0 ? '−' : ''}$${Math.abs(Number(value)).toFixed(Math.abs(Number(value)) < 1 && Number(value) !== 0 ? 4 : 2)}`

// Settings > Wallet: balance, adding funds (test payments until a provider is connected), usage and history.
export default function Billing() {
  const [data, setData] = useState(null), [error, setError] = useState(''), [amount, setAmount] = useState('25'), [busy, setBusy] = useState(false)
  const returned = new URLSearchParams(location.search).get('billing')
  const load = () => getJSON('/api/billing').then(setData).catch(cause => setError(cause.message))
  useEffect(() => { load() }, [])

  async function addFunds() {
    setError(''); setBusy(true)
    try {
      const session = await getJSON('/api/billing/checkout', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ amount_usd: amount }) })
      window.location.assign(session.url)
    } catch (cause) { setError(cause.message); setBusy(false) }
  }

  if (!data) return <section className="billing"><p className="billing-muted">{error || 'Loading your wallet…'}</p></section>
  const [modeLabel, modeText] = MODE[data.mode] || MODE.prepaid
  const usage = Object.entries(data.month_usage_usd || {})
  const usageTotal = usage.reduce((sum, [, value]) => sum + Number(value), 0)
  const valid = Number(amount) >= Number(data.deposit.min_usd) && Number(amount) <= Number(data.deposit.max_usd)

  return <section className="billing">
    {returned === 'success' && <p className="billing-banner ok" role="status"><Check size={15}/>Payment received. It appears below as soon as the provider confirms it.</p>}
    {returned === 'cancelled' && <p className="billing-banner" role="status"><Info size={15}/>Payment cancelled. Nothing was charged.</p>}
    {error && <p className="billing-banner bad" role="alert"><Warning size={15}/>{error}</p>}

    <div className="billing-hero">
      <div className="billing-balance">
        <span className="billing-kicker"><Wallet size={14}/>{data.mode === 'postpaid' ? 'Used this period' : 'Balance'}</span>
        <strong className={Number(data.balance_usd) < 0 ? 'is-negative' : ''}>{money(data.balance_usd)}</strong>
        {data.available_usd != null && <small>Available {money(data.available_usd)}{data.mode === 'postpaid' ? ` · credit limit ${money(data.credit_limit_usd)}` : ''}{Number(data.held_usd) > 0 ? ` · ${money(data.held_usd)} reserved for calls in progress` : ''}</small>}
      </div>
      <div className="billing-mode"><span className={`billing-badge ${data.mode}`}>{modeLabel}</span><p>{modeText}</p></div>
    </div>

    {data.setting !== 'enforce' && <p className="billing-note"><Info size={14}/>{data.setting === 'off'
      ? 'Billing is off: nothing is recorded.'
      : 'Billing is in preview: usage is recorded below, but nothing is blocked or charged yet.'}</p>}

    {data.mode === 'prepaid' && <div className="billing-card">
      <h4>Add funds</h4>
      <div className="billing-amounts" role="group" aria-label="Amount">
        {data.deposit.quick.map(value => <button key={value} type="button" aria-pressed={amount === value} onClick={() => setAmount(value)}>${value}</button>)}
        <label className="billing-custom">$<input inputMode="decimal" aria-label="Other amount in USD" value={amount} onChange={event => setAmount(event.target.value.replace(/[^0-9.]/g, ''))}/></label>
      </div>
      <button className="billing-pay" disabled={!valid || busy || !data.provider.ready} onClick={addFunds}>
        {busy ? <><LoaderCircle size={15} className="spin"/>Opening checkout…</> : `Continue to payment · $${Number(amount || 0).toFixed(2)}`}</button>
      <p className="billing-muted small">{data.provider.live
        ? `Secure checkout by ${data.provider.label}. Tax is added there by country. Minimum $${data.deposit.min_usd}.`
        : 'Test payments: no money moves and nothing is charged. Real payments start when a payment provider is connected.'}</p>
    </div>}

    <div className="billing-card">
      <h4>This month</h4>
      {usage.length === 0 ? <p className="billing-muted small">No usage recorded this month.</p> : <>
        <div className="billing-usage">{usage.map(([key, value]) => <div key={key}>
          <span>{CATEGORY[key] || key}</span>
          <i style={{ '--share': `${usageTotal ? Math.max(4, Number(value) / usageTotal * 100) : 0}%` }} aria-hidden="true"/>
          <b>{money(value)}</b>
        </div>)}</div>
        <p className="billing-total">Total <b>{money(usageTotal)}</b></p></>}
      <p className="billing-muted small">{data.note} Site agents on your website are billed here too. Kaelia inside Synvio Workspace is billed in your Synvio wallet.</p>
    </div>

    <div className="billing-card">
      <h4>History</h4>
      {data.entries.length === 0 ? <p className="billing-muted small">No entries yet.</p> :
        <table className="billing-history"><thead><tr><th>Date</th><th>Entry</th><th className="num">Amount</th></tr></thead>
          <tbody>{data.entries.map((entry, index) => <tr key={index}>
            <td>{new Date(entry.at * 1000).toLocaleString()}</td>
            <td>{TYPE[entry.type] || entry.type}{entry.category ? ` · ${CATEGORY[entry.category] || entry.category}` : ''}{entry.test ? ' · test' : ''}{entry.note ? ` · ${entry.note}` : ''}</td>
            <td className={`num ${entry.type === 'usage' || entry.type === 'refund' ? 'out' : 'in'}`}>{entry.type === 'usage' || entry.type === 'refund' ? '−' : '+'}${Number(entry.amount_usd).toFixed(4)}</td>
          </tr>)}</tbody></table>}
    </div>
  </section>
}
