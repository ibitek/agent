import { useState } from 'react'
import { ChevronDown, ShieldCheck, ShieldWarning, Warning, Info } from './icons.jsx'
import { PRIVACY_WHY, privacyLevel } from './privacy.js'

const ICONS = { ok: ShieldCheck, warn: ShieldWarning, danger: Warning, muted: Info }
const tokens = value => !value ? '—' : value >= 1_000_000 ? `${(value / 1_000_000).toFixed(value % 1_000_000 ? 2 : 0)}M` : `${Math.round(value / 1000)}k`
const money = value => value == null ? '—' : `$${Number(value) >= 1 ? Number(value).toFixed(2) : Number(value).toFixed(3)}`

export function PrivacyBadge({ privacy, compact = false }) {
  const level = privacyLevel(privacy)
  const Icon = ICONS[level.tone]
  return <span className={`privacy-badge tone-${level.tone}`} title={privacy?.detail || level.label}>
    <Icon size={13} aria-hidden="true"/>{compact ? level.short : level.label}
  </span>
}

export function PrivacyWhy() {
  return <details className="privacy-why">
    <summary><Info size={13}/> Why does this matter?</summary>
    <ul>{PRIVACY_WHY.map(line => <li key={line}>{line}</li>)}</ul>
  </details>
}

// Expandable specification for one routed model.
export default function ModelDetails({ card }) {
  const [open, setOpen] = useState(false)
  if (!card) return null
  const level = privacyLevel(card.privacy)
  return <div className={`model-details ${open ? 'is-open' : ''}`}>
    <div className="model-details-bar">
      <PrivacyBadge privacy={card.privacy} compact/>
      <span className="model-score">{card.best_role ? <>{card.best_role.label} <b>{Number(card.best_role.score).toFixed(1)}/10</b></> : 'Not rated yet'}</span>
      <button type="button" className="details-toggle" aria-expanded={open} onClick={() => setOpen(value => !value)}>
        Specs <ChevronDown size={13} className={open ? 'flip' : ''}/>
      </button>
    </div>
    {open && <div className="model-details-body">
      {card.strengths?.length > 0 && <div className="spec-row"><span>Strongest at</span><div className="chips">{card.strengths.map(item => <i key={item}>{item}</i>)}</div></div>}
      <div className="spec-grid">
        <div><span>Context</span><b>{tokens(card.context)}</b></div>
        <div><span>Max answer</span><b>{tokens(card.max_output)}</b></div>
        <div><span>Rating</span><b>{card.best_role ? `${Number(card.best_role.score).toFixed(1)}/10` : 'Not rated'}</b></div>
      </div>
      {!card.best_role && <p className="spec-note">Ratings come only from Kaelia's own test runs on real tasks, never from marketing claims. This model has not been tested yet.</p>}
      {card.capabilities?.length > 0 && <div className="spec-row"><span>Can do</span><div className="chips">{card.capabilities.map(item => <i key={item}>{item}</i>)}</div></div>}
      <div className="spec-routes">
        {card.routes.map(route => <div key={route.route} className={route.selected ? 'is-selected' : ''}>
          <strong>{route.label}{route.selected && <em>Used</em>}</strong>
          <span>{route.pricing ? <>{money(route.pricing.input_per_million)} in · {money(route.pricing.output_per_million)} out</> : route.allowed ? '—' : 'Blocked by privacy setting'}</span>
          {route.price_estimate === 'upper' && <small>Upper estimate: price varies by provider</small>}
          <PrivacyBadge privacy={route.privacy}/>
          {route.privacy?.detail && <small>{route.privacy.detail}</small>}
        </div>)}
      </div>
      <div className={`privacy-callout tone-${level.tone}`}>
        <p><b>Does it learn from your data?</b> {card.privacy?.level === 'training' ? 'Some providers may.' : card.privacy?.level === 'unknown' ? 'Not verified yet; your privacy setting is still enforced on every request.' : 'No, under your current privacy setting.'}</p>
        <p><b>Does it keep your data?</b> {card.privacy?.level === 'ok' ? 'Zero-retention providers are available.' : card.privacy?.level === 'unknown' ? 'Not verified yet.' : 'Some providers may keep requests for a limited time.'}</p>
        <PrivacyWhy/>
      </div>
      {card.description && <p className="spec-description">{card.description}</p>}
    </div>}
  </div>
}
