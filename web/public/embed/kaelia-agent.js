/*! Kaelia site agent widget · https://usekaelia.xyz
 *
 *  <script src="https://usekaelia.xyz/embed/kaelia-agent.js" data-agent="kpk_..." async></script>
 *
 *  Optional attributes:
 *    data-identity-endpoint="/api/kaelia-token"  your endpoint returning {"token": "<signed identity JWT>"} for the signed-in user
 *    data-open="true"                             open on load
 *    data-api="https://usekaelia.xyz"         API origin (defaults to where this script is served from)
 *
 *  JavaScript API (window.KaeliaAgent):
 *    identify(tokenOrAsyncFunction)  sign the visitor in before the conversation starts (or call reset() after login/logout)
 *    context(objectOrFunction)       what the visitor is looking at (page, cart, open ticket), sent with each message as unverified hints
 *    open(), close(), toggle(), send(text), reset(), on(event, callback)
 *    events: ready, open, close, message, action, confirmation, approval, handoff, error
 */
(function () {
  'use strict'
  if (window.KaeliaAgent && window.KaeliaAgent.__loaded) return
  var script = document.currentScript || document.querySelector('script[data-agent]')
  if (!script) return
  var AGENT = script.getAttribute('data-agent')
  var API = (script.getAttribute('data-api') || new URL(script.src).origin).replace(/\/$/, '') + '/api/embed/v1'
  var IDENTITY_ENDPOINT = script.getAttribute('data-identity-endpoint')
  var STORE_KEY = 'kaelia-agent:' + AGENT
  var PL = /^pl\b/i.test(navigator.language || '')
  var T = PL ? {
    placeholder: 'Napisz wiadomość…', send: 'Wyślij', close: 'Zamknij', attach: 'Dodaj zdjęcie', confirm: 'Tak, wykonaj', cancel: 'Nie',
    confirmTitle: 'Potwierdź działanie', approval: 'Czeka na zatwierdzenie przez zespół', handoff: 'Rozmowę przejmie osoba z zespołu',
    error: 'Coś poszło nie tak. Spróbuj ponownie.', declined: 'Anulowano', done: 'Wykonano', failed: 'Nie udało się', refused: 'Niedozwolone',
    powered: 'Działa dzięki Kaelii', typing: 'Kaelia pisze…', image: 'zdjęcie', newChat: 'Nowa rozmowa', signIn: 'Zaloguj się na stronie, aby porozmawiać.'
  } : {
    placeholder: 'Write a message…', send: 'Send', close: 'Close', attach: 'Add a photo', confirm: 'Yes, do it', cancel: 'No',
    confirmTitle: 'Confirm this action', approval: 'Waiting for approval from the team', handoff: 'A person from the team will take over',
    error: 'Something went wrong. Please try again.', declined: 'Cancelled', done: 'Done', failed: 'Failed', refused: 'Not allowed',
    powered: 'Powered by Kaelia', typing: 'Kaelia is typing…', image: 'photo', newChat: 'New conversation', signIn: 'Sign in on the site to chat.'
  }

  var config = null, state = load(), identity = null, pageContext = null, listeners = {}, busy = false, opened = false, poller = null, ui = {}

  function load () { try { return JSON.parse(sessionStorage.getItem(STORE_KEY)) || null } catch (e) { return null } }
  function persist () { try { state ? sessionStorage.setItem(STORE_KEY, JSON.stringify(state)) : sessionStorage.removeItem(STORE_KEY) } catch (e) {} }
  function emit (name, detail) { (listeners[name] || []).forEach(function (fn) { try { fn(detail) } catch (e) {} }) }

  function request (method, path, body) {
    var headers = { 'Content-Type': 'application/json' }
    if (state && state.token) headers.Authorization = 'Bearer ' + state.token
    return fetch(API + path, { method: method, headers: headers, body: body ? JSON.stringify(body) : undefined, credentials: 'omit' })
      .then(function (response) {
        return response.json().catch(function () { return {} }).then(function (data) {
          if (!response.ok) { var error = new Error(data.detail || T.error); error.status = response.status; throw error }
          return data
        })
      })
  }

  function identityToken () {
    if (typeof identity === 'function') return Promise.resolve(identity())
    if (identity) return Promise.resolve(identity)
    if (!IDENTITY_ENDPOINT) return Promise.resolve(null)
    return fetch(IDENTITY_ENDPOINT, { credentials: 'include' }).then(function (r) { return r.ok ? r.json() : null })
      .then(function (data) { return data && data.token }).catch(function () { return null })
  }

  function ensureConversation () {
    if (state && state.id) return Promise.resolve(state)
    return identityToken().then(function (token) {
      var body = { agent: AGENT }
      if (token) body.identity_token = token
      state = null
      return request('POST', '/conversations', body)
    }).then(function (data) {
      state = { id: data.conversation_id, token: data.token, next: 0 }
      persist()
      apply(data)
      return state
    })
  }

  // ---------------------------------------------------------------- rendering

  var CSS = ':host{all:initial}*{box-sizing:border-box;font-family:ui-sans-serif,system-ui,-apple-system,"Segoe UI",sans-serif}' +
    '.launcher{position:fixed;bottom:20px;z-index:2147483000;border:0;border-radius:999px;padding:12px 18px;color:#fff;font-size:15px;font-weight:600;cursor:pointer;box-shadow:0 8px 24px rgba(0,0,0,.18);display:flex;gap:8px;align-items:center}' +
    '.launcher:focus-visible,button:focus-visible,textarea:focus-visible{outline:3px solid #1d4ed8;outline-offset:2px}' +
    '.panel{position:fixed;bottom:84px;z-index:2147483001;width:380px;max-width:calc(100vw - 24px);height:600px;max-height:calc(100vh - 110px);background:#fff;color:#1c1c1c;border-radius:18px;box-shadow:0 18px 48px rgba(0,0,0,.22);display:flex;flex-direction:column;overflow:hidden}' +
    '.panel[hidden]{display:none}.right{right:20px}.left{left:20px}' +
    'header{padding:14px 16px;color:#fff;display:flex;align-items:center;gap:10px}header .t{flex:1;min-width:0}header b{display:block;font-size:15px}header small{opacity:.85;font-size:12px}' +
    'header button{background:transparent;border:0;color:#fff;font-size:20px;cursor:pointer;padding:4px 8px;border-radius:8px}' +
    '.log{flex:1;overflow-y:auto;padding:14px;display:flex;flex-direction:column;gap:8px;background:#f7f7f5}' +
    '.msg{max-width:85%;padding:9px 12px;border-radius:14px;font-size:14px;line-height:1.45;white-space:pre-wrap;word-wrap:break-word}' +
    '.assistant,.staff{background:#fff;border:1px solid #e6e4df;align-self:flex-start;border-bottom-left-radius:4px}.user{color:#fff;align-self:flex-end;border-bottom-right-radius:4px}' +
    '.staff .who{display:block;font-size:11px;font-weight:700;color:#555;margin-bottom:2px}' +
    '.note{align-self:center;font-size:12px;color:#555;background:#ecebe7;border-radius:999px;padding:4px 10px}' +
    '.card{align-self:stretch;background:#fff;border:1px solid #d8d5ce;border-radius:14px;padding:12px}.card b{font-size:13px;display:block;margin-bottom:4px}' +
    '.card p{margin:0 0 10px;font-size:14px}.card .row{display:flex;gap:8px}.card button{flex:1;border-radius:10px;padding:8px;font-size:14px;font-weight:600;cursor:pointer;border:1px solid #d0cdc6;background:#fff;color:#1c1c1c}' +
    '.card button.primary{color:#fff;border:0}' +
    'form{display:flex;gap:6px;padding:10px;border-top:1px solid #e6e4df;align-items:flex-end;background:#fff}' +
    'textarea{flex:1;resize:none;border:1px solid #d0cdc6;border-radius:12px;padding:9px 11px;font-size:14px;max-height:120px;min-height:40px;color:#1c1c1c;background:#fff}' +
    'form button{border:0;border-radius:12px;height:40px;min-width:40px;padding:0 12px;cursor:pointer;font-size:14px;font-weight:600}.send{color:#fff}.attach{background:#efede8;color:#333}' +
    '.thumbs{display:flex;gap:6px;padding:0 10px}.thumbs img{width:44px;height:44px;object-fit:cover;border-radius:8px;border:1px solid #ddd}' +
    'footer{font-size:11px;color:#777;text-align:center;padding:0 0 8px;background:#fff}footer a{color:inherit}' +
    '.typing{align-self:flex-start;font-size:12px;color:#666}' +
    '@media (max-width:520px){.panel{inset:0;width:100%;max-width:none;height:100%;max-height:none;border-radius:0}.launcher{bottom:14px}}' +
    '@media (prefers-reduced-motion:no-preference){.panel{animation:k .18s ease-out}@keyframes k{from{opacity:0;transform:translateY(8px)}}}'

  function el (tag, attrs, children) {
    var node = document.createElement(tag)
    Object.keys(attrs || {}).forEach(function (key) {
      if (key === 'text') node.textContent = attrs[key]
      else if (key.slice(0, 2) === 'on') node.addEventListener(key.slice(2), attrs[key])
      else node.setAttribute(key, attrs[key])
    })
    ;(children || []).forEach(function (child) { if (child) node.appendChild(child) })
    return node
  }

  function build () {
    var host = el('div', { id: 'kaelia-agent' })
    document.body.appendChild(host)
    var root = host.attachShadow({ mode: 'open' })
    var look = config.appearance, side = look.position === 'left' ? 'left' : 'right', color = look.color
    root.appendChild(el('style', { text: CSS + '.launcher,header,.user,.send,.card button.primary{background:' + color + '}' }))
    ui.launcher = el('button', { class: 'launcher ' + side, type: 'button', 'aria-expanded': 'false', 'aria-controls': 'kaelia-panel',
      onclick: function () { toggle() } }, [el('span', { text: '💬', 'aria-hidden': 'true' }), el('span', { text: look.launcher || 'Chat' })])
    ui.log = el('div', { class: 'log', role: 'log', 'aria-live': 'polite' })
    ui.input = el('textarea', { rows: '1', placeholder: T.placeholder, 'aria-label': T.placeholder,
      onkeydown: function (event) { if (event.key === 'Enter' && !event.shiftKey) { event.preventDefault(); submit() } } })
    ui.thumbs = el('div', { class: 'thumbs' })
    ui.file = el('input', { type: 'file', accept: 'image/png,image/jpeg,image/webp', hidden: '', onchange: pick })
    ui.images = []
    var form = el('form', { onsubmit: function (event) { event.preventDefault(); submit() } }, [
      config.accept_images ? el('button', { class: 'attach', type: 'button', 'aria-label': T.attach, title: T.attach, text: '＋',
        onclick: function () { ui.file.click() } }) : null,
      ui.input, ui.file, el('button', { class: 'send', type: 'submit', text: T.send })])
    ui.panel = el('div', { class: 'panel ' + side, id: 'kaelia-panel', role: 'dialog', 'aria-label': look.title, hidden: '' }, [
      el('header', {}, [el('div', { class: 't' }, [el('b', { text: look.title }), look.subtitle ? el('small', { text: look.subtitle }) : null]),
        el('button', { type: 'button', 'aria-label': T.newChat, title: T.newChat, text: '↺', onclick: function () { reset(); open() } }),
        el('button', { type: 'button', 'aria-label': T.close, title: T.close, text: '×', onclick: close })]),
      ui.log, ui.thumbs, form,
      el('footer', {}, [el('a', { href: 'https://usekaelia.xyz', target: '_blank', rel: 'noopener', text: T.powered })])])
    root.appendChild(ui.launcher)
    root.appendChild(ui.panel)
    root.addEventListener('keydown', function (event) { if (event.key === 'Escape') close() })
  }

  function addMessage (role, text, author) {
    var node = el('div', { class: 'msg ' + role })
    if (role === 'staff' && author) node.appendChild(el('span', { class: 'who', text: author }))
    // **bold** only; everything else stays plain text (no HTML from the model ever reaches the page)
    String(text || '').split(/(\*\*[^*\n]+\*\*)/).forEach(function (part) {
      if (/^\*\*[^*\n]+\*\*$/.test(part)) node.appendChild(el('b', { text: part.slice(2, -2) }))
      else if (part) node.appendChild(document.createTextNode(part))
    })
    ui.log.appendChild(node)
  }

  function addNote (text) { ui.log.appendChild(el('div', { class: 'note', text: text })) }

  function render (event) {
    if (event.type === 'message') {
      if (event.role === 'user') addMessage('user', event.text + (event.images ? ' 📎' : ''))
      else addMessage(event.role === 'staff' ? 'staff' : 'assistant', event.text, event.author)
      emit('message', event)
    } else if (event.type === 'action') {
      var label = { done: T.done, failed: T.failed, declined: T.declined, refused: T.refused }[event.status]
      if (label && event.status !== 'done') addNote(label)
      emit('action', event)
    } else if (event.type === 'approval_pending') {
      addNote(T.approval); emit('approval', event); startPolling()
    } else if (event.type === 'handoff') {
      addNote(event.message || T.handoff); emit('handoff', event); startPolling()
    } else if (event.type === 'confirmation_required') {
      emit('confirmation', event)
    }
  }

  function renderPending (pending) {
    var old = ui.log.querySelector('.card')
    if (old) old.remove()
    if (!pending || pending.kind !== 'confirm') return
    var card = el('div', { class: 'card', role: 'group', 'aria-label': T.confirmTitle }, [
      el('b', { text: T.confirmTitle }), el('p', { text: pending.preview }),
      el('div', { class: 'row' }, [
        el('button', { type: 'button', text: T.cancel, onclick: function () { decide(pending.id, false) } }),
        el('button', { type: 'button', class: 'primary', text: T.confirm, onclick: function () { decide(pending.id, true) } })])])
    ui.log.appendChild(card)
    card.querySelector('.primary').focus()
  }

  function apply (view) {
    ;(view.events || []).forEach(function (event) { if (event.index >= (state.next || 0)) render(event) })
    if (typeof view.next === 'number') state.next = view.next
    persist()
    renderPending(view.pending)
    if (view.status !== 'handoff' && !(view.pending && view.pending.kind === 'approve')) stopPolling()
    ui.log.scrollTop = ui.log.scrollHeight
  }

  function setBusy (value) {
    busy = value
    var typing = ui.log.querySelector('.typing')
    if (value && !typing) ui.log.appendChild(el('div', { class: 'typing', text: T.typing }))
    if (!value && typing) typing.remove()
    ui.log.scrollTop = ui.log.scrollHeight
  }

  function fail (error) {
    setBusy(false)
    if (error && error.status === 401 && state) { state = null; persist() }
    addNote(error && error.status === 401 && config.identity_required ? T.signIn : (error && error.message) || T.error)
    emit('error', error)
  }

  // ---------------------------------------------------------------- actions

  function submit () {
    var text = ui.input.value.trim()
    if (!text || busy) return
    var images = ui.images.slice()
    ui.input.value = ''; ui.images = []; ui.thumbs.textContent = ''
    send(text, images)
  }

  function send (text, images) {
    if (busy) return Promise.resolve()
    setBusy(true)
    return ensureConversation().then(function () {
      addMessage('user', text + (images && images.length ? ' 📎' : ''))
      state.next = (state.next || 0) + 1  // our own message is already on screen
      var context = typeof pageContext === 'function' ? pageContext() : pageContext
      return request('POST', '/conversations/' + state.id + '/messages', { text: text, images: images || [], context: context || null })
    }).then(function (view) { setBusy(false); apply(view) }).catch(fail)
  }

  function decide (pendingId, accept) {
    if (busy) return
    renderPending(null)
    setBusy(true)
    request('POST', '/conversations/' + state.id + '/confirm', { pending_id: pendingId, accept: accept })
      .then(function (view) { setBusy(false); apply(view) }).catch(fail)
  }

  function pick () {
    var file = ui.file.files && ui.file.files[0]
    ui.file.value = ''
    if (!file || ui.images.length >= 3) return
    var reader = new FileReader()
    reader.onload = function () {
      shrink(reader.result, function (data) {
        ui.images.push(data)
        ui.thumbs.appendChild(el('img', { src: data, alt: T.image }))
      })
    }
    reader.readAsDataURL(file)
  }

  function shrink (dataUrl, done) {
    var image = new Image()
    image.onload = function () {
      var scale = Math.min(1, 1280 / Math.max(image.width, image.height))
      var canvas = document.createElement('canvas')
      canvas.width = Math.round(image.width * scale); canvas.height = Math.round(image.height * scale)
      canvas.getContext('2d').drawImage(image, 0, 0, canvas.width, canvas.height)
      done(canvas.toDataURL('image/jpeg', 0.82))
    }
    image.src = dataUrl
  }

  function startPolling () {
    if (poller) return
    poller = setInterval(function () {
      if (!state || document.hidden) return
      request('GET', '/conversations/' + state.id + '?after=' + (state.next || 0)).then(apply).catch(function () {})
    }, 4000)
  }

  function stopPolling () { if (poller) { clearInterval(poller); poller = null } }

  function restore () {
    if (!state || !state.id) return Promise.resolve()
    var next = state.next
    state.next = 0
    return request('GET', '/conversations/' + state.id + '?after=0').then(apply).catch(function () { state = null; persist() })
      .then(function () { if (state && next > state.next) state.next = next })
  }

  function open () {
    if (!ui.panel) return
    opened = true
    ui.panel.hidden = false
    ui.launcher.setAttribute('aria-expanded', 'true')
    var first = state ? Promise.resolve() : ensureConversation().catch(fail)
    first.then(function () { ui.input.focus() })
    emit('open')
  }

  function close () {
    if (!ui.panel) return
    opened = false
    ui.panel.hidden = true
    ui.launcher.setAttribute('aria-expanded', 'false')
    ui.launcher.focus()
    emit('close')
  }

  function toggle () { opened ? close() : open() }

  function reset () {
    state = null; persist(); stopPolling()
    if (ui.log) ui.log.textContent = ''
  }

  window.KaeliaAgent = {
    __loaded: true,
    identify: function (value) { identity = value; return this },
    context: function (value) { pageContext = value; return this },  // object or function: page, cart, open ticket (unverified hints)
    open: open, close: close, toggle: toggle, reset: reset,
    send: function (text) { open(); return send(String(text || '')) },
    on: function (name, fn) { (listeners[name] = listeners[name] || []).push(fn); return this }
  }

  function boot () {
    fetch(API + '/agents/' + encodeURIComponent(AGENT), { credentials: 'omit' })
      .then(function (r) { return r.ok ? r.json() : Promise.reject(r) })
      .then(function (data) {
        config = data
        build()
        restore().then(function () {
          if (script.getAttribute('data-open') === 'true') open()
          emit('ready', { name: config.name })
        })
      })
      .catch(function () { if (window.console) console.warn('[Kaelia] This site is not allowed to use agent ' + AGENT + ', or the agent is off.') })
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', boot)
  else boot()
})()
