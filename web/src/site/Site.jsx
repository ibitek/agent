import { useEffect, useState } from 'react'
import KaeliaMark from '../KaeliaMark.jsx'
import { ArrowUpRight, Check, Code2, Eye, Film, Globe2, Image, LoaderCircle, MessageSquare, ShieldCheck, Sparkles, Wallet } from './icons.jsx'
import { COMPANY, COOKIES, DOCUMENTS, DOCUMENT_ORDER, DRAFT_NOTE, SUBPROCESSORS } from './legal.js'
import { CATEGORIES, MINIMUM_TOP_UP, REFUND_DAYS, refundFor } from './pricing.js'
import { go, onLink } from './router.js'
import './site.css'

const TITLES = { '/': 'Kaelia — your AI workspace', '/pricing': 'Pricing — Kaelia', '/login': 'Sign in — Kaelia', '/signup': 'Join the waitlist — Kaelia', '/support': 'Support — Kaelia', '/legal': 'Legal — Kaelia' }

// Only paths inside the workspace are accepted after sign-in, so ?next= cannot send people elsewhere.
export function safeNext(value) {
  return typeof value === 'string' && /^\/app(?:[/?#]|$)/.test(value) && !value.startsWith('//') ? value : '/app'
}

function useSession() {
  const [session, setSession] = useState(null)
  useEffect(() => {
    let live = true
    fetch('/api/session', { credentials: 'same-origin' }).then(r => r.ok ? r.json() : null).then(value => { if (live) setSession(value || { authenticated: false }) })
      .catch(() => { if (live) setSession({ authenticated: false, offline: true }) })
    return () => { live = false }
  }, [])
  return session
}

export default function Site({ path }) {
  const session = useSession()
  const legal = path.match(/^\/legal\/([a-z-]+)\/?$/)
  useEffect(() => { document.title = legal ? `${DOCUMENTS[legal[1]]?.title || 'Legal'} — Kaelia` : TITLES[path] || 'Kaelia' }, [path]) // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {
    // Old workspace links (/?conversation=...) and signed-in visitors of the home page go to the workspace.
    const query = new URLSearchParams(location.search)
    if (path === '/' && (query.has('conversation') || session?.authenticated)) location.replace('/app' + location.search)
  }, [path, session])
  let page
  if (path === '/') page = <Landing session={session}/>
  else if (path === '/pricing') page = <Pricing/>
  else if (path === '/login') page = <SignIn session={session}/>
  else if (path === '/signup') page = <Waitlist/>
  else if (path === '/support') page = <Support/>
  else if (path === '/legal' || path === '/legal/') page = <LegalIndex/>
  else if (legal && DOCUMENTS[legal[1]]) page = <LegalDocument id={legal[1]}/>
  else page = <NotFound/>
  return <div className="site" onClick={onLink}>
    <a className="site-skip" href="#main">Skip to content</a>
    <Header session={session} path={path}/>
    <main id="main" tabIndex={-1}>{page}</main>
    <Footer/>
  </div>
}

function Header({ session, path }) {
  return <header className="site-header"><div className="site-wrap site-header-row">
    <a className="site-brand" href="/" aria-label="Kaelia home"><KaeliaMark size={30}/><span>Kaelia</span></a>
    <nav aria-label="Main"><a href="/#features" className="site-nav-link">Features</a><a href="/pricing" className="site-nav-link" aria-current={path === '/pricing' ? 'page' : undefined}>Pricing</a><a href="/support" className="site-nav-link" aria-current={path === '/support' ? 'page' : undefined}>Support</a></nav>
    <div className="site-header-actions">{session?.authenticated
      ? <a className="site-button primary" href="/app">Open workspace</a>
      : <><a className="site-button ghost" href="/login">Sign in</a><a className="site-button primary" href="/signup">Join the waitlist</a></>}</div>
  </div></header>
}

function Footer() {
  return <footer className="site-footer"><div className="site-wrap site-footer-grid">
    <div><a className="site-brand" href="/"><KaeliaMark size={26}/><span>Kaelia</span></a><p className="site-muted">An AI workspace by {COMPANY.name}.</p></div>
    <nav aria-label="Product"><h2>Product</h2><a href="/#features">Features</a><a href="/pricing">Pricing</a><a href="/login">Sign in</a><a href="/signup">Join the waitlist</a></nav>
    <nav aria-label="Legal"><h2>Legal</h2>{DOCUMENT_ORDER.map(id => <a key={id} href={`/legal/${id}`}>{DOCUMENTS[id].title}</a>)}</nav>
    <nav aria-label="Help"><h2>Help</h2><a href="/support">Support</a><a href={`mailto:${COMPANY.privacy}`}>Privacy requests</a><a href={`mailto:${COMPANY.security}`}>Report a vulnerability</a></nav>
  </div><div className="site-wrap site-footer-base"><span>© 2026 {COMPANY.name}</span><span>No tracking cookies. No hidden fees.</span></div></footer>
}

const FEATURES = [
  { icon: MessageSquare, title: 'Talk it through', text: 'Every model in one conversation. Kaelia keeps the context, plans the work and answers in your language.' },
  { icon: Code2, title: 'Build and preview', text: 'Describe an app, watch the code change and run it in a live preview. Import a GitHub repository from chat.' },
  { icon: Sparkles, title: 'Motion', text: 'Animations written as code: 2D, real 3D, logos and kinetic type, planned like a motion designer would.' },
  { icon: Film, title: 'Video', text: 'Storyboards, scenes and video models side by side, with the cost of each shot before you render it.' },
  { icon: Image, title: 'Images', text: 'Generate, edit and refine images, then use them in your app, a motion piece or a video.' },
  { icon: Globe2, title: 'Browser', text: 'Kaelia researches and works on the web for you, asks before anything irreversible and never types your passwords.' },
]

function Landing({ session }) {
  return <>
    <section className="site-hero"><div className="site-wrap">
      <p className="site-eyebrow"><span className="site-dot"/>Private beta</p>
      <h1>Think, build and create<br/>with <em>Kaelia</em>.</h1>
      <p className="site-lede">One workspace for conversation, apps, images, motion and video. Every model, every price shown before you pay.</p>
      <div className="site-cta">{session?.authenticated
        ? <a className="site-button primary large" href="/app">Open your workspace<ArrowUpRight size={16}/></a>
        : <><a className="site-button primary large" href="/signup">Join the waitlist</a><a className="site-button secondary large" href="/pricing">See pricing</a></>}</div>
      <WorkspacePreview/>
    </div></section>
    <section id="features" className="site-section"><div className="site-wrap">
      <h2 className="site-h2">Everything in one place</h2>
      <p className="site-sub">Kaelia uses the tools of her own workspace instead of telling you which app to open next.</p>
      <div className="site-features">{FEATURES.map(({ icon: Icon, title, text }) => <article key={title} className="site-card"><span className="site-icon"><Icon size={20}/></span><h3>{title}</h3><p>{text}</p></article>)}</div>
    </div></section>
    <section className="site-section"><div className="site-wrap site-split">
      <div><h2 className="site-h2">Pricing you can read</h2>
        <p className="site-sub">You pay what the model or server costs us, plus one published commission per category. Tax is added at checkout. No subscription, no inactivity fees, no expiry.</p>
        <a className="site-button secondary" href="/pricing">Full pricing<ArrowUpRight size={15}/></a></div>
      <ul className="site-rates" aria-label="Commission by category">{CATEGORIES.map(item => <li key={item.id}><span>{item.name}</span><strong>+{item.commission}%</strong></li>)}</ul>
    </div></section>
    <section className="site-section"><div className="site-wrap">
      <h2 className="site-h2">Your work stays yours</h2>
      <div className="site-trust">
        <div><ShieldCheck size={20}/><h3>No training on your data</h3><p>Your conversations and files are used only to answer you.</p></div>
        <div><Eye size={20}/><h3>Only what we need</h3><p>An email to sign in. No tracking cookies, no ad networks, no card numbers on our side.</p></div>
        <div><Wallet size={20}/><h3>Unused balance back</h3><p>Refunds in proportion to what you did not use, within {REFUND_DAYS} days.</p></div>
      </div>
    </div></section>
    <section className="site-section"><div className="site-wrap site-faq">
      <h2 className="site-h2">Questions</h2>
      <details><summary>Can I use Kaelia today?</summary><p>Kaelia is in private beta. Join the waitlist and we will invite you as soon as accounts open.</p></details>
      <details><summary>Which models can I use?</summary><p>Models from several providers through one gateway, for chat, code, images and video. You choose the model, or let Kaelia pick by task and budget.</p></details>
      <details><summary>How do refunds work?</summary><p>The unused part of a top-up returns to your card with the matching tax, within {REFUND_DAYS} days. Balance is not cash and cannot be withdrawn to a bank account. <a href="/legal/refunds">Refund Policy</a></p></details>
      <details><summary>Where is my data processed?</summary><p>By the services listed on the <a href="/legal/subprocessors">Subprocessors</a> page, only to run Kaelia for you.</p></details>
    </div></section>
    <section className="site-section site-final"><div className="site-wrap"><KaeliaMark size={56} mood="done"/><h2 className="site-h2">Ready when you are.</h2>
      <a className="site-button primary large" href={session?.authenticated ? '/app' : '/signup'}>{session?.authenticated ? 'Open your workspace' : 'Join the waitlist'}</a></div></section>
  </>
}

// A drawn miniature of the workspace (chat on the left, views in the centre), not a screenshot of anyone's data.
function WorkspacePreview() {
  return <div className="site-preview" aria-hidden="true">
    <div className="sp-chat">
      <div className="sp-bubble user">Make the logo spin slowly, darker mood, 10 seconds</div>
      <div className="sp-reply"><KaeliaMark size={18} mood="working"/><div><b>Plan</b><span>Concept · Look · Camera · Timeline 0–10 s</span><span className="sp-line"/><span className="sp-line short"/></div></div>
      <div className="sp-composer">Ask Kaelia…<span className="sp-send"/></div>
    </div>
    <div className="sp-stage">
      <div className="sp-tabs">{['Preview', 'Images', 'Video', 'Motion', 'Browser', 'Code & files'].map((tab, i) => <span key={tab} className={i === 3 ? 'on' : ''}>{tab}</span>)}</div>
      <div className="sp-canvas"><div className="sp-orb"/><KaeliaMark size={92}/></div>
      <div className="sp-timeline"><span className="sp-play"/><span className="sp-track"><span/></span><span className="sp-time">0:04 / 0:10</span></div>
    </div>
  </div>
}

function Pricing() {
  const example = refundFor({ paid: 12.3, tax: 2.3, used: 4 })
  const money = value => '$' + value.toFixed(2)
  return <div className="site-wrap site-page">
    <h1 className="site-h1">Pricing</h1>
    <p className="site-sub">Provider cost plus a published commission. Nothing else.</p>
    <p className="site-note" role="note">Kaelia is in private beta: payments are not open yet and usage is shown as estimates. These are the rates that will apply when they open.</p>
    <table className="site-table"><caption>Commission by category</caption><thead><tr><th scope="col">Category</th><th scope="col">What it covers</th><th scope="col">Commission</th></tr></thead>
      <tbody>{CATEGORIES.map(item => <tr key={item.id}><th scope="row">{item.name}</th><td>{item.examples}</td><td className="num">+{item.commission}%</td></tr>)}</tbody></table>
    <div className="site-columns">
      <section><h2>How a price is made</h2><p>Price = provider cost × (1 + commission). A reply that costs the provider $0.010 with a chat model costs you $0.012. The workspace shows the estimate before you send and the actual cost after.</p></section>
      <section><h2>Paying</h2><ul className="site-list"><li><Check size={15}/>Top up from ${MINIMUM_TOP_UP}. No subscription.</li><li><Check size={15}/>Sales tax or VAT is added at checkout for your country by Paddle, our Merchant of Record.</li><li><Check size={15}/>Balance does not expire. No inactivity fees.</li><li><Check size={15}/>Set a spending cap per message or per day.</li></ul></section>
      <section><h2>Refunds</h2><p>The unused part of a top-up returns to your card with the matching tax, within {REFUND_DAYS} days.</p>
        <p className="site-example">You pay {money(12.3)} ($10.00 + $2.30 VAT) and use $4.00 → refund {money(example.unused)} + {money(example.taxBack)} VAT = <b>{money(example.total)}</b>.</p>
        <p>Balance is not cash and cannot be withdrawn to a bank account. <a href="/legal/refunds">Refund Policy</a></p></section>
    </div>
  </div>
}

function SignIn({ session }) {
  const [email, setEmail] = useState(''), [password, setPassword] = useState(''), [busy, setBusy] = useState(false), [error, setError] = useState('')
  const supabase = session?.auth_provider === 'supabase'
  useEffect(() => { if (session?.authenticated) location.replace(safeNext(new URLSearchParams(location.search).get('next'))) }, [session])
  async function submit(event) {
    event.preventDefault(); setBusy(true); setError('')
    try {
      const response = await fetch('/api/login', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(supabase ? { email, password } : { password }) })
      const value = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(value.detail || 'Sign-in failed.')
      setPassword('')
      location.assign(safeNext(new URLSearchParams(location.search).get('next')))
    } catch (cause) { setError(cause.message); setBusy(false) }
  }
  return <div className="site-wrap site-auth"><form className="site-auth-card" onSubmit={submit} aria-busy={busy}>
    <KaeliaMark size={44}/><h1>Sign in to Kaelia</h1>
    {session && !session.configured && <p className="site-note" role="status">Sign-in is not configured on this server yet.</p>}
    {!session ? <p className="site-muted"><LoaderCircle className="spin" size={16}/> Checking your session…</p> : <>
      {supabase && <><label htmlFor="si-email">Email</label><input id="si-email" type="email" autoComplete="username" required value={email} onChange={e => setEmail(e.target.value)} disabled={busy || !session.configured}/></>}
      <label htmlFor="si-password">Password</label><input id="si-password" type="password" autoComplete="current-password" required value={password} onChange={e => setPassword(e.target.value)} disabled={busy || !session.configured}/>
      {error && <p className="site-error" role="alert">{error}</p>}
      <button className="site-button primary block" disabled={busy || !session.configured}>{busy ? <><LoaderCircle className="spin" size={16}/>Signing in…</> : 'Sign in'}</button>
    </>}
    <p className="site-muted small">No account yet? Kaelia is invitation-only during the beta. <a href="/signup">Join the waitlist</a></p>
  </form></div>
}

function Waitlist() {
  const [email, setEmail] = useState(''), [terms, setTerms] = useState(false), [updates, setUpdates] = useState(false)
  const [state, setState] = useState('idle'), [error, setError] = useState('')
  async function submit(event) {
    event.preventDefault(); setState('busy'); setError('')
    try {
      const response = await fetch('/api/waitlist', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({
        email, accept_terms: terms, product_updates: updates, terms_version: DOCUMENTS.terms.version, privacy_version: DOCUMENTS.privacy.version }) })
      const value = await response.json().catch(() => ({}))
      if (!response.ok) throw new Error(typeof value.detail === 'string' ? value.detail : 'Check the form and try again.')
      setState('done')
    } catch (cause) { setError(cause.message); setState('idle') }
  }
  if (state === 'done') return <div className="site-wrap site-auth"><div className="site-auth-card" role="status"><KaeliaMark size={44} mood="done"/><h1>You are on the list</h1>
    <p className="site-muted">We will email you when your invitation is ready. You can ask us to remove your address at any time: <a href={`mailto:${COMPANY.privacy}`}>{COMPANY.privacy}</a>.</p><a className="site-button secondary" href="/">Back to home</a></div></div>
  return <div className="site-wrap site-auth"><form className="site-auth-card" onSubmit={submit} aria-busy={state === 'busy'}>
    <KaeliaMark size={44}/><h1>Join the waitlist</h1>
    <p className="site-muted">Kaelia is in private beta. Leave your email and we will invite you as accounts open. We only store your email and the choices below.</p>
    <label htmlFor="wl-email">Email</label><input id="wl-email" type="email" autoComplete="email" required maxLength={254} value={email} onChange={e => setEmail(e.target.value)} disabled={state === 'busy'}/>
    <label className="site-check"><input type="checkbox" checked={terms} onChange={e => setTerms(e.target.checked)} required/>
      <span>I accept the <a href="/legal/terms" target="_blank" rel="noopener">Terms of Service</a> and have read the <a href="/legal/privacy" target="_blank" rel="noopener">Privacy Policy</a>. <span className="site-muted">Required</span></span></label>
    <label className="site-check"><input type="checkbox" checked={updates} onChange={e => setUpdates(e.target.checked)}/>
      <span>Email me occasional product updates. <span className="site-muted">Optional, unsubscribe any time</span></span></label>
    {error && <p className="site-error" role="alert">{error}</p>}
    <button className="site-button primary block" disabled={state === 'busy' || !terms}>{state === 'busy' ? <><LoaderCircle className="spin" size={16}/>Joining…</> : 'Join the waitlist'}</button>
    <p className="site-muted small">Already invited? <a href="/login">Sign in</a></p>
  </form></div>
}

function Support() {
  return <div className="site-wrap site-page">
    <h1 className="site-h1">Support</h1>
    <p className="site-sub">Write to us and a person replies within 2 business days.</p>
    <div className="site-features three">
      <article className="site-card"><span className="site-icon"><MessageSquare size={20}/></span><h3>Help and billing</h3><p>Questions, problems, refunds.</p><a href={`mailto:${COMPANY.support}`}>{COMPANY.support}</a></article>
      <article className="site-card"><span className="site-icon"><ShieldCheck size={20}/></span><h3>Privacy</h3><p>Access, export, correction or deletion of your data.</p><a href={`mailto:${COMPANY.privacy}`}>{COMPANY.privacy}</a></article>
      <article className="site-card"><span className="site-icon"><Eye size={20}/></span><h3>Security</h3><p>Report a vulnerability responsibly.</p><a href={`mailto:${COMPANY.security}`}>{COMPANY.security}</a></article>
    </div>
    <div className="site-faq"><h2 className="site-h2 small">Common answers</h2>
      <details><summary>How do I delete my account?</summary><p>In the workspace, Settings &gt; Privacy &gt; Delete account. Your content is erased from active systems within 30 days; billing records are kept only as long as tax law requires. Until that setting ships, write to {COMPANY.privacy}.</p></details>
      <details><summary>How do I get my data?</summary><p>Settings &gt; Privacy &gt; Export prepares an archive of your conversations, files and usage. Until then, write to {COMPANY.privacy}.</p></details>
      <details><summary>How do refunds work?</summary><p>See the <a href="/legal/refunds">Refund Policy</a>: the unused part of a top-up returns to the card you paid with, within {REFUND_DAYS} days.</p></details>
    </div>
  </div>
}

function LegalIndex() {
  return <div className="site-wrap site-page"><h1 className="site-h1">Legal</h1><p className="site-note" role="note">{DRAFT_NOTE}</p>
    <div className="site-legal-list">{DOCUMENT_ORDER.map(id => <a key={id} className="site-card link" href={`/legal/${id}`}><h3>{DOCUMENTS[id].title}</h3><p>{DOCUMENTS[id].summary}</p><span className="site-muted small">Version {DOCUMENTS[id].version} · {DOCUMENTS[id].updated}</span></a>)}</div></div>
}

function LegalDocument({ id }) {
  const doc = DOCUMENTS[id]
  return <div className="site-wrap site-legal">
    <aside><nav aria-label="Legal documents">{DOCUMENT_ORDER.map(key => <a key={key} href={`/legal/${key}`} aria-current={key === id ? 'page' : undefined}>{DOCUMENTS[key].title}</a>)}</nav></aside>
    <article>
      <h1 className="site-h1">{doc.title}</h1>
      <p className="site-muted">Version {doc.version} · Last updated {doc.updated}</p>
      <p className="site-note" role="note">{DRAFT_NOTE}</p>
      <p className="site-lede small">{doc.summary}</p>
      {doc.sections.map(item => <section key={item.title}><h2>{item.title}</h2>{[].concat(item.body).map((text, i) => <p key={i}>{text}</p>)}</section>)}
      {id === 'cookies' && <table className="site-table"><thead><tr><th scope="col">Name</th><th scope="col">Type</th><th scope="col">Purpose</th><th scope="col">Lifetime</th></tr></thead>
        <tbody>{COOKIES.map(item => <tr key={item.name}><th scope="row"><code>{item.name}</code></th><td>{item.kind}</td><td>{item.purpose}</td><td>{item.lifetime}</td></tr>)}</tbody></table>}
      {id === 'subprocessors' && <table className="site-table"><thead><tr><th scope="col">Service</th><th scope="col">Purpose</th><th scope="col">Data</th><th scope="col">Location</th></tr></thead>
        <tbody>{SUBPROCESSORS.map(item => <tr key={item.name}><th scope="row">{item.name}</th><td>{item.purpose}</td><td>{item.data}</td><td>{item.location}</td></tr>)}</tbody></table>}
    </article>
  </div>
}

function NotFound() {
  return <div className="site-wrap site-auth"><div className="site-auth-card"><KaeliaMark size={44} mood="alert"/><h1>Page not found</h1><p className="site-muted">This address does not exist.</p>
    <button type="button" className="site-button secondary" onClick={() => go('/')}>Back to home</button></div></div>
}
