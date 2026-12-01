import { useId, useRef } from 'react'

// A small set of choices shown all at once: every option visible, one tap to change.
// Keyboard: arrow keys move the choice, like a native radio group.
export default function Segmented({label, value, options, onChange, disabled = false, hideLabel = false}) {
  const group = useRef(null), id = useId()
  function move(event) {
    if (!['ArrowLeft', 'ArrowRight', 'ArrowUp', 'ArrowDown'].includes(event.key)) return
    event.preventDefault()
    const index = options.findIndex(option => option.value === value)
    const step = event.key === 'ArrowLeft' || event.key === 'ArrowUp' ? -1 : 1
    const next = options[(index + step + options.length) % options.length]
    onChange(next.value)
    requestAnimationFrame(() => group.current?.querySelector('[aria-checked="true"]')?.focus())
  }
  return <div className="segmented">
    <span className={`segmented-label${hideLabel ? ' visually-hidden' : ''}`} id={id}>{label}</span>
    <div className="segmented-track" role="radiogroup" aria-labelledby={id} ref={group} onKeyDown={move}>
      {options.map(option => {
        const selected = option.value === value
        return <button key={option.value} type="button" role="radio" aria-checked={selected} tabIndex={selected ? 0 : -1}
          disabled={disabled} onClick={() => onChange(option.value)}>{option.label}</button>
      })}
    </div>
  </div>
}
