import { useEffect, useRef, useState } from 'react'
import { ArrowUpRight, Film, Play, RefreshCw } from 'lucide-react'
import { getJSON } from './api.js'
import { bestVideoModel } from './videoModel.js'

const activeStates = ['starting', 'pending', 'unconfirmed']
const pollingStates = ['starting', 'pending']
const currency = new Intl.NumberFormat('en-US', {
  style: 'currency', currency: 'USD', minimumFractionDigits: 2, maximumFractionDigits: 6,
})
const asUSD = value => currency.format(Number(value))

export default function VideoRender({ active, boardId, scene, ratio, revision, dirty, hasPrevious, imageCount, batchRefresh, modelRequest, onModelChoice }) {
  const endpoint = '/api/video-studio/' + boardId + '/scenes/' + scene.id + '/render'
  const [catalog, setCatalog] = useState(null)
  const [modelId, setModelId] = useState('')
  const [requestedResolution, setResolution] = useState('480p')
  const [includePrevious, setIncludePrevious] = useState(true)
  const [render, setRender] = useState(null)
  const [statusLoaded, setStatusLoaded] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [statusError, setStatusError] = useState('')
  const [pollVersion, setPollVersion] = useState(0)
  const [catalogVersion, setCatalogVersion] = useState(0)
  const pendingRequest = useRef(null)

  useEffect(() => {
    if (!active) return
    const controller = new AbortController()
    getJSON('/api/video-renderers', { signal: controller.signal }).then(result => {
      if (!controller.signal.aborted) {
        setCatalog(result)
      }
    }).catch(cause => {
      if (!controller.signal.aborted) setError(cause.message)
    })
    return () => controller.abort()
  }, [active, catalogVersion])

  useEffect(() => {
    if (!active) return
    const controller = new AbortController()
    let timer
    async function check() {
      if (document.hidden) {
        timer = setTimeout(check, 12000)
        return
      }
      let continuePolling = true
      try {
        const result = await getJSON(endpoint, { signal: controller.signal })
        if (controller.signal.aborted) return
        setRender(result.render)
        setStatusLoaded(true)
        setStatusError(result.warning || '')
        continuePolling = pollingStates.includes(result.render?.status)
      } catch (cause) {
        if (!controller.signal.aborted) setStatusError(cause.message)
      }
      if (!controller.signal.aborted && continuePolling) timer = setTimeout(check, 10000)
    }
    void check()
    return () => { controller.abort(); clearTimeout(timer) }
  }, [active, endpoint, pollVersion, batchRefresh])

  const requirements = { ratio, duration: scene.duration, imageCount, resolution: requestedResolution }
  const recommendation = bestVideoModel(catalog?.models || [], requirements, true)
  const manualModel = catalog?.models.find(item => item.id === modelId)
  const model = manualModel || recommendation?.model
  const resolution = manualModel
    ? (manualModel.rates[requestedResolution] ? requestedResolution : Object.keys(manualModel.rates)[0])
    : (recommendation?.resolution || requestedResolution)

  useEffect(() => {
    if (!modelRequest || !catalog || !active) return
    const choice = bestVideoModel(catalog.models, {
      ratio, duration: scene.duration, imageCount, resolution: modelRequest.resolution || '480p',
    }, !modelRequest.resolution)
    if (choice && catalog.connected) {
      setModelId('')
      setResolution(choice.resolution)
      onModelChoice(modelRequest, choice)
    } else {
      onModelChoice(modelRequest, null, catalog.connected ? 'incompatible' : 'disconnected')
    }
  }, [active, catalog, imageCount, modelRequest, onModelChoice, ratio, scene.duration])

  const supported = model?.ratios.includes(ratio) && model.durations.includes(scene.duration)
  const supportsInput = model && (model.supports_multiple_images || imageCount <= 1)
  const outputRate = Number(model?.rates[resolution] || 0)
  const imageCost = Number(model?.image_input_rate_usd || 0) * imageCount
  const price = outputRate ? outputRate * scene.duration + imageCost : 0
  const activeRender = activeStates.includes(render?.status)

  async function submit(event) {
    event.preventDefault()
    if (!model || !supported || !supportsInput || !scene.direction.trim() || !price || dirty ||
      submitting || activeRender || !statusLoaded || !catalog.connected) return
    setSubmitting(true)
    setError('')
    const options = { revision, model: model.id, resolution, estimate_usd: price.toFixed(9), include_previous: includePrevious }
    const key = JSON.stringify(options)
    if (pendingRequest.current?.key !== key) pendingRequest.current = { key, id: crypto.randomUUID().replaceAll('-', '') }
    try {
      const result = await getJSON(endpoint, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...options, request_id: pendingRequest.current.id }),
      })
      setRender(result)
      pendingRequest.current = null
    } catch (cause) {
      setError(cause.message)
    } finally {
      setSubmitting(false)
      setPollVersion(value => value + 1)
    }
  }

  async function resume() {
    if (submitting || !render?.can_resume) return
    setSubmitting(true)
    setError('')
    try {
      const result = await getJSON(endpoint + '/resume/' + render.id, { method: 'POST' })
      setRender(result)
    } catch (cause) {
      setError(cause.message)
    } finally {
      setSubmitting(false)
      setPollVersion(value => value + 1)
    }
  }

  return <>
    <div className="video-frame" data-ratio={render?.video_url ? render.ratio : ratio}>
      {render?.video_url ? <video key={render.id} src={render.video_url} controls playsInline preload="metadata"
        aria-label={'Rendered video for ' + (scene.title || 'this scene')} /> :
        scene.frame ? <img src={scene.frame} alt={'Frame reference for ' + (scene.title || 'this scene')} /> :
          <div className="video-frame-empty"><Film size={28} /><span>Add a frame reference or render from the scene description</span></div>}
    </div>
    <form className="video-render-controls" onSubmit={submit}>
      <div className="video-card-heading">
        <h3>Render this scene</h3>
        <button type="button" className="video-button" aria-label="Refresh render status and prices" disabled={submitting}
          onClick={() => { setError(''); setPollVersion(value => value + 1); setCatalogVersion(value => value + 1) }}><RefreshCw size={14} /></button>
      </div>
      {model && <div className="video-render-settings">
        <label className="video-field">Model
          <select value={manualModel?.id || ''} disabled={submitting || activeRender} onChange={event => setModelId(event.target.value)}>
            <option value="">Auto · best value</option>
            {catalog.models.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
          </select>
        </label>
        <label className="video-field">Resolution
          <select value={resolution} disabled={submitting || activeRender} onChange={event => setResolution(event.target.value)}>
            {(manualModel ? Object.keys(model.rates) : ['480p', '720p', '1080p'].filter(size =>
              bestVideoModel(catalog.models, { ...requirements, resolution: size }))).map(item =>
              <option key={item} value={item}>{item}</option>)}
          </select>
        </label>
      </div>}
      {!manualModel && recommendation && <p className="video-model-recommendation">
        <strong>{recommendation.model.label}</strong> · {recommendation.resolution} · {asUSD(recommendation.estimate)}
        <span>Lowest estimate for the scene's duration, format and references at this resolution.</span>
      </p>}
      {catalog?.connected && !recommendation && !manualModel && <p>No renderer fits this duration, format and reference count. Edit the scene settings to get a quote.</p>}
      {hasPrevious && <label className="video-continuity">
        <input type="checkbox" checked={includePrevious} disabled={submitting || activeRender}
          onChange={event => setIncludePrevious(event.target.checked)} />Include previous scene description
      </label>}
      {model && !supported && <p>This model needs a supported ratio and duration.</p>}
      {model && !supportsInput && <p>This model takes one starting image. Choose Wan to use separate character and frame references.</p>}
      {model?.follows_input_aspect_ratio && imageCount === 1 && <p>The clip follows the starting image's aspect ratio.</p>}
      {!!price && !!supportsInput && <p>
        {scene.duration}s × {asUSD(outputRate)}/s{imageCost > 0 && ' + ' + asUSD(imageCost) + ' image input'}
      </p>}
      {catalog && !catalog.connected && <p>Connect Vercel AI Gateway to render video.</p>}
      {dirty && <p>Save the storyboard to render its current version.</p>}
      {render && <div className="video-render-status" role="status">
        <strong>{{starting:'Submitting render…', pending:'Rendering in the background', completed:'Render ready',
          failed:'Render failed', unconfirmed:'Submission unconfirmed'}[render.status]}</strong>
        <span>{render.duration}s · {render.resolution} · Estimated {asUSD(render.estimate_usd)}</span>
        {Number(render.image_input_cost_usd) > 0 && <span>Includes {asUSD(render.image_input_cost_usd)} image input</span>}
        {render.error && <p>{render.error}</p>}
        {render.can_resume && <button type="button" className="video-button" disabled={submitting || !catalog?.connected} onClick={resume}>
          <RefreshCw size={14} />Resume same render
        </button>}
        {render.video_url && <a className="video-button" href={render.video_url} target="_blank" rel="noreferrer">
          Open hosted MP4<ArrowUpRight size={14} />
        </a>}
      </div>}
      {catalog && !model && catalog.models.length > 0 && <label className="video-field">Model
        <select value="" onChange={event => setModelId(event.target.value)}><option value="">Auto · best value</option>
          {catalog.models.map(item => <option key={item.id} value={item.id}>{item.label}</option>)}
        </select>
      </label>}
      {statusError && <p role="alert">{statusError}</p>}
      {error && <p role="alert">{error}</p>}
      <button type="submit" className="video-button primary"
        disabled={!catalog?.connected || !supported || !supportsInput || !price || !scene.direction.trim() ||
          dirty || submitting || activeRender || !statusLoaded}>
        <Play size={14} />{submitting ? 'Submitting…' : price ? 'Render · est. ' + asUSD(price) : 'Render scene'}
      </button>
    </form>
  </>
}
