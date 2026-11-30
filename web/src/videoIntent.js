export function requestsVideoRender(message) {
  const plain = message.toLowerCase().normalize('NFD').replace(/\p{Diacritic}/gu, '').trim()
  if (/\b(?:do not|don't|nie) (?:generate|render|create|wygeneruj|generuj|renderuj)\b/.test(plain)) return false
  const request = /^(?:(?:can you|could you|please|czy mozesz|mozesz|prosze)\s+)*(?:generate|render|make|create|wygeneruj|wyrenderuj|zrob|stworz)\s+(?:(?:me|mi|a|an|the|new|short|krotk[ai]|now[ey]|pionow[y]|poziom[y])\s+)*(video|film|wideo|klip|clip|animation|animacje)\b(?!\s+(?:player|editor|studio|component|app|uploader|generator)\b)/.exec(plain)
  if (!request) return false
  if (request[1] !== 'animation' && request[1] !== 'animacje') return true
  return !/\b(?:ui|css|react|vite|jsx|page|website|interfejs\w*|stron\w*|buttons?|przycisk\w*|panel\w*|menu|hover|focus|tabs?|zakladk\w*|modal\w*|sidebar|component\w*|komponent\w*)\b/.test(plain)
}

export function videoStudioAction(message, studioOpen) {
  const text = message.trim()
  const plain = text.toLowerCase().normalize('NFD').replace(/\p{Diacritic}/gu, '')
  if (/^(?:\/video-model)(?:\s+(?:480p|720p|1080p))?$/i.test(text) ||
      (studioOpen && /^(?:please\s+|prosze\s+)?(?:choose|select|pick|wybierz|dobierz|ustaw)\s+.{0,80}\b(?:model|render(er)?)\b/.test(plain))) {
    return { type: 'model', resolution: plain.match(/\b(?:480p|720p|1080p)\b/)?.[0] || null }
  }
  const newScene = text.match(/^\/scene\s+([\s\S]+)$/i) ||
    (studioOpen && text.match(/^(?:add (?:a |new )?scene|dodaj (?:nową )?scenę)[: ]+([\s\S]+)$/i))
  if (newScene) return { type: 'scene', text: newScene[1].trim() }
  const scene = text.match(/^\/scene-edit\s+([\s\S]+)$/i) ||
    (studioOpen && text.match(/^(?:edit scene|update scene direction|set scene direction|zmień opis sceny|ustaw opis sceny)(?:\s+to|\s+na)?[: ]+([\s\S]+)$/i))
  if (scene) return { type: 'edit-scene', text: scene[1].trim() }
  const motion = text.match(/^\/motion(?:\s+([\s\S]+))?$/i)
  if (motion) return { type: 'motion', text: motion[1]?.trim() || '' }
  if (!/\b(?:do not|don't|nie)\s+(?:animate|make|create|zrob|stworz|animuj|ozyw)\b/.test(plain) &&
      (/^(?:(?:please|prosze|can you|czy mozesz|mozesz)\s+)*(?:animate|animuj|ozyw)\s+(?:this |ten |to )?(?:image|picture|photo|obraz|zdjecie|ilustracje)\b/.test(plain) ||
       /^(?:(?:please|prosze|can you|czy mozesz|mozesz)\s+)*(?:create|make|design|generate|zrob|stworz|wygeneruj|zaprojektuj)\s+(?:(?:me|mi|a|an|the|short|animated|animowany|krotka|krotki)\s+)*(?:motion graphic|animated banner|baner|banner|animacje|animation|petle|loop)\b(?!\s+(?:studio|app|editor|component|library|generator|w\s+mojej\s+aplikacji)\b)/.test(plain))) {
    return { type: 'motion', text }
  }
  if (!requestsVideoRender(text)) return null
  return { type: /\b(?:z kodu|kodem|with code|from code|using code)\b/.test(plain) ? 'motion' : 'scene', text }
}
