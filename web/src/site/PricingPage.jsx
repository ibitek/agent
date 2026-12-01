import { useEffect, useMemo, useState } from 'react'
import { Calculator, Check, Cpu, Eye, Film, Image, MessageSquare, Search } from './icons.jsx'
import { CATEGORIES, MINIMUM_TOP_UP, REFUND_DAYS, refundFor } from './pricing.js'

const CATEGORY_ICONS = { chat: MessageSquare, multimodal: Eye, image: Image, video: Film, compute: Cpu }

// Provider badges are neutral monograms in a fixed colour per provider: no third-party logos.
const PROVIDERS = {
  openai: ['OpenAI', '#10a37f'], anthropic: ['Anthropic', '#d97757'], google: ['Google', '#4285f4'], xai: ['xAI', '#e5e5e5'],
  meta: ['Meta', '#0866ff'], 'meta-llama': ['Meta', '#0866ff'], mistral: ['Mistral', '#fa520f'], mistralai: ['Mistral', '#fa520f'],
  deepseek: ['DeepSeek', '#4d6bfe'], alibaba: ['Alibaba', '#ff6a00'], qwen: ['Qwen', '#615ced'], moonshotai: ['Moonshot', '#9aa0a6'],
  cohere: ['Cohere', '#39594d'], amazon: ['Amazon', '#ff9900'], perplexity: ['Perplexity', '#20808d'], zai: ['Z.ai', '#8b8bff'],
}
const FALLBACK_COLOURS = ['#c084fc', '#60a5fa', '#34d399', '#fbbf24', '#f472b6', '#a3e635', '#22d3ee', '#fb923c']

export function providerInfo(id = '') {
  const key = String(id).toLowerCase()
  if (PROVIDERS[key]) return { name: PROVIDERS[key][0], colour: PROVIDERS[key][1] }
  const hash = [...key].reduce((total, char) => (total * 31 + char.charCodeAt(0)) >>> 0, 7)
  const name = key ? key.replace(/[-_]/g, ' ').replace(/\b\w/g, letter => letter.toUpperCase()) : 'Other'
  return { name, colour: FALLBACK_COLOURS[hash % FALLBACK_COLOURS.length] }
}

export function ProviderBadge({ provider, size = 22 }) {
  const { name, colour } = providerInfo(provider)
  // Two capitals when the name has them (OpenAI → OA, DeepSeek → DS), otherwise the first letter.
  const capitals = name.match(/[A-Z]/g) || []
  const letters = capitals.length >= 2 ? capitals.slice(0, 2).join('') : name.replace(/[^A-Za-z0-9]/g, '').slice(0, 1).toUpperCase()
  return <span className="site-badge" style={{ '--badge': colour, width: size, height: size, fontSize: size * .45 }} aria-hidden="true">{letters || '?'}</span>
}

const money = (value, digits = 2) => '$' + Number(value).toFixed(digits)

export default function Pricing() {
  const [data, setData] = useState(null), [failed, setFailed] = useState(false)
  const [query, setQuery] = useState(''), [provider, setProvider] = useState('all'), [category, setCategory] = useState('all')
  useEffect(() => {
    let live = true
    fetch('/api/pricing').then(r => r.ok ? r.json() : Promise.reject()).then(value => { if (live) setData(value) }).catch(() => { if (live) setFailed(true) })
    return () => { live = false }
  }, [])
  const categories = data?.categories?.map(item => ({ id: item.id, name: item.name, examples: item.covers, commission: item.commission_percent })) || CATEGORIES
  const models = data?.models || []
  const providers = useMemo(() => {
    const counts = {}
    for (const model of models) counts[model.provider] = (counts[model.provider] || 0) + 1
    return Object.entries(counts).sort((a, b) => b[1] - a[1])
  }, [models])
  const shown = models.filter(model => (provider === 'all' || model.provider === provider) && (category === 'all' || model.category === category)
    && (!query || (model.name + ' ' + model.id).toLowerCase().includes(query.toLowerCase())))
  const example = refundFor({ paid: 12.3, tax: 2.3, used: 4 })

  return <div className="site-wrap site-page">
    <h1 className="site-h1">Pricing</h1>
    <p className="site-sub">Provider cost plus a published commission. Nothing else.</p>
    <p className="site-note" role="note">Kaelia is in private beta: payments are not open yet and usage is shown as estimates. These are the rates that will apply when they open.</p>

    <h2 className="site-h2 small">Commission by category</h2>
    <div className="site-categories">{categories.map(item => {
      const Icon = CATEGORY_ICONS[item.id] || MessageSquare
      return <article key={item.id} className="site-category"><span className="site-icon"><Icon size={20}/></span>
        <div><h3>{item.name}</h3><p>{item.examples}</p></div><strong>+{item.commission}%</strong></article>
    })}</div>

    <div className="site-columns">
      <section><h2>How a price is made</h2><p>Price = provider cost × (1 + commission). A reply that costs the provider $0.010 with a chat model costs you $0.012. Each reply shows the provider cost and Kaelia's part separately.</p></section>
      <section><h2>Paying</h2><ul className="site-list"><li><Check size={15}/>Top up from ${MINIMUM_TOP_UP}. No subscription.</li><li><Check size={15}/>Sales tax or VAT is added at checkout for your country by Paddle, our Merchant of Record.</li><li><Check size={15}/>Balance does not expire. No inactivity fees.</li><li><Check size={15}/>Set a spending cap per message or per day.</li></ul></section>
      <section><h2>Refunds</h2><p>The unused part of a top-up returns to your card with the matching tax, within {REFUND_DAYS} days.</p>
        <p className="site-example">You pay {money(12.3)} ($10.00 + $2.30 VAT) and use $4.00 → refund {money(example.unused)} + {money(example.taxBack)} VAT = <b>{money(example.total)}</b>.</p>
        <p>Balance is not cash and cannot be withdrawn to a bank account. <a href="/legal/refunds">Refund Policy</a></p></section>
    </div>

    <h2 className="site-h2 small" id="models">Text models</h2>
    <p className="site-muted">Prices per million tokens. Image and video prices are shown in Images and Video before each generation, with their category commission.</p>
    {failed && <p className="site-note" role="status">The live model list could not be loaded. The commissions above still apply.</p>}
    {models.length > 0 && <>
      <div className="site-filters">
        <label className="site-search"><Search size={15}/><input type="search" placeholder="Search models" value={query} onChange={e => setQuery(e.target.value)} aria-label="Search models"/></label>
        <div className="site-chips" role="group" aria-label="Filter by provider">
          <button type="button" aria-pressed={provider === 'all'} onClick={() => setProvider('all')}>All providers</button>
          {providers.slice(0, 12).map(([id, count]) => <button key={id} type="button" aria-pressed={provider === id} onClick={() => setProvider(provider === id ? 'all' : id)}>
            <ProviderBadge provider={id} size={18}/>{providerInfo(id).name}<span className="site-count">{count}</span></button>)}
        </div>
        <div className="site-chips" role="group" aria-label="Filter by category">
          {['all', 'chat', 'multimodal'].map(id => { const Icon = CATEGORY_ICONS[id]; return <button key={id} type="button" aria-pressed={category === id} onClick={() => setCategory(id)}>
            {Icon && <Icon size={15}/>}{id === 'all' ? 'All text models' : categories.find(item => item.id === id)?.name}</button> })}
        </div>
      </div>
      <div className="site-table-wrap"><table className="site-table models">
        <thead><tr><th scope="col">Model</th><th scope="col">Category</th><th scope="col" className="num">Provider in / out</th><th scope="col" className="num">Kaelia in / out</th></tr></thead>
        <tbody>{shown.slice(0, 120).map(model => { const Icon = CATEGORY_ICONS[model.category] || MessageSquare; return <tr key={model.id}>
          <th scope="row"><span className="site-model"><ProviderBadge provider={model.provider}/><span><b>{model.name}</b><small>{providerInfo(model.provider).name}</small></span></span></th>
          <td><span className="site-tag"><Icon size={14}/>{model.category === 'chat' ? 'Chat' : 'Multimodal'}</span></td>
          <td className="num muted">{money(model.provider_input_per_million)} / {money(model.provider_output_per_million)}</td>
          <td className="num">{money(model.input_per_million)} / {money(model.output_per_million)}</td></tr> })}</tbody>
      </table></div>
      {shown.length > 120 && <p className="site-muted small">Showing 120 of {shown.length}. Narrow the search to see more.</p>}
      {shown.length === 0 && <p className="site-muted">No model matches these filters.</p>}
      <Estimator models={models}/>
    </>}
  </div>
}

function Estimator({ models }) {
  const [id, setId] = useState(() => (models.find(model => model.id === 'gpt-4o-mini') || models[0]).id)
  const [messages, setMessages] = useState(50), [input, setInput] = useState(2000), [output, setOutput] = useState(500)
  const model = models.find(item => item.id === id) || models[0]
  const perMessage = (input * Number(model.input_per_million) + output * Number(model.output_per_million)) / 1e6
  const month = perMessage * messages * 30
  return <section className="site-estimator" aria-labelledby="estimate-title">
    <h2 id="estimate-title"><Calculator size={20}/>Estimate a month</h2>
    <div className="site-estimator-grid">
      <label>Model<select value={id} onChange={e => setId(e.target.value)}>{models.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
      <label>Messages a day<input type="number" min={1} max={10000} value={messages} onChange={e => setMessages(Math.max(1, Math.min(10000, Number(e.target.value) || 1)))}/></label>
      <label>Tokens in per message<input type="number" min={1} max={200000} step={100} value={input} onChange={e => setInput(Math.max(1, Math.min(200000, Number(e.target.value) || 1)))}/></label>
      <label>Tokens out per message<input type="number" min={1} max={100000} step={100} value={output} onChange={e => setOutput(Math.max(1, Math.min(100000, Number(e.target.value) || 1)))}/></label>
    </div>
    <p className="site-estimate" aria-live="polite"><ProviderBadge provider={model.provider}/><span>About <b>{money(month)}</b> a month · {money(perMessage, 5)} per message, before tax.</span></p>
  </section>
}
