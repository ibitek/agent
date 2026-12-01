import { useEffect, useState } from 'react'
import { Braces, Sparkles } from './icons.jsx'
import MotionCode from './MotionCode.jsx'
import MotionStudio from './MotionStudio.jsx'

// Motion tab: AI-written animations (default) next to the original JSON presets.
export default function MotionWorkspace({ active, transfer, onTransfer, onAsk, conversationId, saved, onSaved }) {
  const [engine, setEngine] = useState('ai')
  // A saved preset project opens the preset editor; any text request goes to AI motion.
  useEffect(() => { if (transfer) setEngine(transfer.project ? 'presets' : 'ai') }, [transfer])
  return <section className="video-studio motion-workspace" aria-labelledby="motion-workspace-title">
    <header className="video-heading">
      <div><h2 id="motion-workspace-title">Motion</h2><p>Describe an animation and Kaelia writes it as code: 2D, real 3D, loops and typography.</p></div>
      <div className="motion-engine-switch" role="group" aria-label="Motion engine">
        <button type="button" aria-pressed={engine === 'ai'} onClick={() => setEngine('ai')}><Sparkles size={14}/>AI motion</button>
        <button type="button" aria-pressed={engine === 'presets'} onClick={() => setEngine('presets')}><Braces size={14}/>Presets</button>
      </div>
    </header>
    <div hidden={engine !== 'ai'}><MotionCode transfer={transfer?.project ? null : transfer} onTransfer={onTransfer}
      conversationId={conversationId} saved={saved} onSaved={onSaved}/></div>
    <div hidden={engine !== 'presets'}><MotionStudio active={active && engine === 'presets'} transfer={transfer?.project ? transfer : null} onTransfer={onTransfer} onAsk={onAsk}/></div>
  </section>
}
