// Kaelia herself: the approved robot with headphones, drawn inline so she can react.
// mood: 'idle' (blinks now and then), 'working' (headphones glow, eyes scan), 'done' (happy eyes), 'alert'.
export default function KaeliaMark({size = 32, mood = 'idle', title, className = ''}) {
  const label = title ? {role: 'img', 'aria-label': title} : {'aria-hidden': true}
  return <svg className={`kaelia-mark is-${mood} ${className}`} width={size} height={size} style={{width: size, height: size}} viewBox="0 0 100 100" {...label}>
    <g className="kaelia-mark-head" transform="translate(50 53) rotate(-6) skewX(-3) translate(-50 -50)">
      <path className="kaelia-mark-band" d="M12 55V42C12 23 22 13 39 13H59C76 13 86 23 86 42V55" fill="none" strokeWidth="5" strokeLinecap="round"/>
      <path className="kaelia-mark-body" d="M36 25H66Q83 25 83 45V63Q83 81 66 81H36Q15 81 15 61V46Q15 25 36 25Z"/>
      <rect className="kaelia-mark-face" x="25" y="36" width="48" height="34" rx="11"/>
      <g className="kaelia-mark-eyes">
        {mood === 'done'
          ? <g fill="none" strokeWidth="3.6" strokeLinecap="round"><path d="M37.5 55q3.8-5.5 7.6 0"/><path d="M52.9 55q3.8-5.5 7.6 0"/></g>
          : <><ellipse cx="41.3" cy="53" rx="3.8" ry="4.4"/><ellipse cx="56.7" cy="53" rx="3.8" ry="4.4"/></>}
      </g>
      <g className="kaelia-mark-phones">
        <rect x="6" y="44" width="11" height="26" rx="4"/>
        <rect x="81" y="44" width="11" height="26" rx="4"/>
      </g>
    </g>
  </svg>
}
