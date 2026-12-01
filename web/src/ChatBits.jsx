import { serviceCost } from './AccountPanel.jsx'
import { useEffect, useState } from 'react'
import { ArrowUp, Check, Code2, Copy, LoaderCircle, Pause } from './icons.jsx'
export function UsageLine({records=[],compute}){
  const model=records.reduce((total,record)=>total+serviceCost(record),0)
  const workspace=Number(compute?.service_estimated_cost_usd||0)
  const modelLabel=records.some(record=>record?.scope==='model_and_tools')?'Model & tools':'Model'
  const pending=records.some(record=>Number(record?.service_reserved_usd||record?.unresolved_reservation_usd||0)>0)
  const money=amount=>`$${amount.toFixed(5)}`
  // The published commission, shown openly: provider cost + Kaelia's fee = what you pay (see /pricing).
  const provider=records.reduce((total,record)=>total+Number(record?.estimated_cost_usd||0),0)
  const fee=Math.max(0,model-provider)
  return <small className="message-cost run-usage" title="Provider cost plus Kaelia's published commission. Tax is added at checkout."><strong>{money(model+workspace)}</strong> estimated · {modelLabel} {money(model)}{provider>0&&` (provider ${money(provider)} + Kaelia ${money(fee)})`}{compute&&` · Workspace ${money(workspace)}`}{pending&&' · Usage pending'}</small>
}
export function WorkCard({task,taskId,onOpen,onResume,onPause,routingCost,compact}){
  const [pausing,setPausing]=useState(false),[pauseError,setPauseError]=useState('')
  async function pause(){
    setPausing(true);setPauseError('')
    try{await onPause(taskId)}catch(cause){setPauseError(cause.message)}finally{setPausing(false)}
  }
  const busy=['queued','running'].includes(task?.status)
  const answer=task?.pause_message?null:task?.report?.attempt_details?.at(-1)?.final_answer
  const artifactLink=/!\[[^\]\r\n]*\]\(\/vercel\/sandbox\/project\/(?:synvio-preview|kaelia-mobile)\.png\)/g
  const hasScreenshot=Boolean(answer?.match(artifactLink))
  const report=task?.report
  const hasChanges=['files_created','files_modified','files_deleted'].some(key=>report?.[key]?.length)
  return <>{!compact&&<button className="chat-work-card" onClick={()=>onOpen(taskId)}><span className={`work-status-icon ${busy?'working':''}`}>{busy?<LoaderCircle className="spin" size={17}/>:task?.status==='completed'?<Check size={17}/>:<Code2 size={17}/>}</span><span><strong>{busy?(task.status==='queued'?'Work queued':'Working on your project'):task?.status==='completed'?(task.operation==='verify'?'Checks finished':hasChanges?'Changes ready':'Run completed'):task?.status==='paused'?'Work paused':task?.status==='failed'?'Run finished with issues':'Open saved work'}</strong><small>View progress, checks and preview</small></span><ArrowUp size={14}/></button>}{task?.error&&<p className={`work-error ${task.pause_message?'work-pause-note':''}`} role="alert">{task.pause_message||task.error}</p>}{answer&&<MessageBody content={answer.replace(artifactLink,'').trim()}/>} {hasScreenshot&&<button type="button" className="pause-work-button" onClick={()=>onOpen(taskId,'browser')}>View captured screenshot</button>} {['paused','failed','cancelled'].includes(task?.status)&&!['manual_edit','import'].includes(task.operation)&&!task.resumed_by&&!task.report?.resume_blocked&&onResume&&<ResumeWork task={task} onResume={onResume}/>} {task?.report?.resume_blocked&&<p className="work-pause-note" role="status">Repair safety limit reached. Your files are saved. Review the issue and send revised instructions to continue.</p>} {task&&!compact&&<UsageLine records={[routingCost,task.cost_record]} compute={task.compute_usage}/>} {busy&&onPause&&!compact&&<button className="pause-work-button" disabled={pausing||task.pause_requested} onClick={pause}><Pause size={14}/>{pausing||task.pause_requested?'Pausing…':'Pause work'}</button>}{pauseError&&<p className="work-error" role="alert">{pauseError}</p>}</>
}
export function MessageBody({content=''}){return <div className="message-text">{content.split(/(```[\s\S]*?```)/g).map((chunk,index)=>chunk.startsWith('```')?<CodeBlock key={index} content={chunk.slice(3,-3).replace(/^\w*\n/,'')}/>:<p key={index}>{chunk}</p>)}</div>}
function CodeBlock({content}){const [copied,setCopied]=useState(false);return <div className="message-code"><button aria-label="Copy code" onClick={async()=>{try{await navigator.clipboard.writeText(content);setCopied(true)}catch{setCopied(false)}}}>{copied?<Check size={13}/>:<Copy size={13}/>} {copied?'Copied':'Copy'}</button><pre><code>{content}</code></pre></div>}

export function LiveProgress({events=[],status}){
  const items=events.filter(event=>['tool_call','command_result','browser_screenshot','strategy_change'].includes(event.event)).slice(-6)
  const context=[...events].reverse().find(event=>event.event==='context_usage')
  if(!items.length&&!context)return null
  const kilo=value=>value>=1000?`${Math.round(value/1000)}k`:String(value)
  return <div className="live-work-progress" aria-label="Recent agent activity"><strong>{['queued','running'].includes(status)?'Live activity':'Recent activity'}</strong>
    {context&&<div className="context-meter" title="How much of the model's context window the run uses. Older steps are summarised automatically before it fills up.">
      <span>Context {Math.round(context.percent)}%</span><i aria-hidden="true"><b style={{width:`${Math.min(100,context.percent)}%`}} className={context.percent>=85?'is-high':context.percent>=60?'is-mid':''}/></i>
      <small>{kilo(context.tokens)} of {kilo(context.limit)} tokens{context.compacted?' · older steps summarised':''}</small></div>}{items.map((event,index)=><div key={event.sequence||index}><span className="activity-dot"/><span>{event.event==='strategy_change'?'Changing approach after repeated results':event.event==='command_result'?'Ran command':event.event==='browser_screenshot'?'Captured browser screenshot':event.event==='model_thinking'?'Planning the next step':event.event==='preview_updated'?'Preview updated':event.tool==='dev_write_file'?'Saved file':event.tool==='dev_read_file'?'Read file':event.tool}<small>{event.command||event.path||event.arguments?.path||''}</small></span></div>)}</div>
}

function ResumeWork({task,onResume}){const [ack,setAck]=useState(false),[busy,setBusy]=useState(false),[error,setError]=useState('');const [now,setNow]=useState(()=>Date.now()/1000);useEffect(()=>{if(!task.retry_after||task.retry_after<=Date.now()/1000)return;const timer=setInterval(()=>{const value=Date.now()/1000;setNow(value);if(value>=task.retry_after)clearInterval(timer)},1000);return()=>clearInterval(timer)},[task.retry_after]);const cooldown=Math.max(0,Math.ceil((task.retry_after||0)-now));const unknown=Number(task.cost_record?.unresolved_reservation_usd||0)>0;return <div className="resume-work"><strong>Continue saved work</strong><p>Continue from the saved files. New model and workspace use will appear in the estimate.</p>{unknown&&<label><input type="checkbox" checked={ack} onChange={event=>setAck(event.target.checked)}/>A provider response was lost. I understand a new call may add cost; previous usage remains unresolved.</label>}<button disabled={busy||cooldown>0||(unknown&&!ack)} onClick={async()=>{setBusy(true);setError('');try{await onResume(task.id,ack)}catch(cause){setError(cause.message)}finally{setBusy(false)}}}>{busy?'Resuming...':cooldown>0?`Available in ${cooldown}s`:'Resume saved work'}</button>{error&&<p role="alert">{error}</p>}</div>}
