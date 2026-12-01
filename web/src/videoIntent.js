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
  // Animating a button or a page is app work for Codex, not a motion graphic.
  const appWork = /\b(?:ui|css|react|jsx|component\w*|komponent\w*|przycisk\w*|buttons?|stron\w*|website|page|aplikacj\w*)\b/.test(plain)
  if (!appWork && !/\b(?:do not|don't|nie)\s+(?:animate|make|create|zrob|stworz|animuj|ozyw)\b/.test(plain) &&
      (/^(?:(?:please|prosze|can you|czy mozesz|mozesz)\s+)*(?:animate|animuj|ozyw)\s+(?:this |ten |to )?(?:image|picture|photo|obraz|zdjecie|ilustracje)\b/.test(plain) ||
       /^(?:(?:please|prosze|can you|czy mozesz|mozesz)\s+)*(?:create|make|design|generate|zrob|stworz|wygeneruj|zaprojektuj)\s+(?:(?:me|mi|a|an|the|short|animated|animowany|krotka|krotki)\s+)*(?:motion graphic|animated banner|baner|banner|animacje|animation|petle|loop)\b(?!\s+(?:studio|app|editor|component|library|generator|w\s+mojej\s+aplikacji)\b)/.test(plain))) {
    return { type: 'motion', text }
  }
  // Looser phrasing ("wygenerujesz mi film motion…", "can you make a 3D animation of…") mentioning motion or animation.
  if (/^(?:(?:czy|can you|could you|please|prosze)\s+)*(?:mozesz\s+|potrafisz\s+)?(?:wygen\w*|wyger\w*|generuj\w*|zrob\w*|stworz\w*|zaprojektuj\w*|animuj\w*|generate|make|create|design|animate)\b.{0,60}\b(?:motion|animacj\w*|animation|animowan\w*|3d)\b/.test(plain) && !appWork) {
    return { type: 'motion', text }
  }
  // A bare description of an animated 3D/logo shot ("Logo w 3D … obraca się … pętla") is a motion brief, not a question.
  if (!appWork && !/^(?:jak|how|what|why|co|dlaczego|ile|which|ktor\w*)\b/.test(plain) &&
      !/\b(?:blender|after effects|premiere|davinci)\b/.test(plain) &&
      /\b(?:3d|logo\w*|motion)\b/.test(plain) &&
      /\b(?:obraca\w*|obrot\w*|krec\w*|rotat\w*|rotuj\w*|spin\w*|petl\w*|loop\w*|animac\w*|animuj\w*|animat\w*|kolysz\w*|unosi\w*|float\w*)\b/.test(plain)) {
    return { type: 'motion', text }
  }
  if (!requestsVideoRender(text)) return null
  return { type: /\b(?:z kodu|kodem|with code|from code|using code)\b/.test(plain) ? 'motion' : 'scene', text }
}
