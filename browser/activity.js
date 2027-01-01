// Local status, never message text or URLs. Poll backs up DOM transitions.
let busy=false, previous='', last=0, finishedUntil=0, finish=''
function send(state,front){
  const ts=Date.now()
  if (previous===state+front && ts-last<25000) return
  previous=state+front
  last=ts
  chrome.runtime.sendMessage({state,front}).then(ok=>{if(!ok)previous=''}).catch(()=>{previous=''})
}
function check(){
  const stop = document.querySelector('button[data-testid="stop-button"],button[aria-label="Stop generating"],button[aria-label="Stop response"],button[aria-label="Stop Response"]')
  const waiting = document.querySelector('button[data-testid="approve-button"],button[data-testid="confirm-button"]')
  const front = document.hasFocus() && !document.hidden
  if (waiting||stop) {
    busy=true
    finishedUntil=0
    send(waiting?'Waiting for input':'Thinking',front)
  } else if(busy){
    busy=false
    finish=document.querySelector('[data-testid="error-message"],[data-testid="retry-button"]')?'Failed':'Completed'
    finishedUntil=Date.now()+16000
    send(finish,false)
  } else if(Date.now()>=finishedUntil)send(front?'Working':'Idle',front)
}
let refresh
new MutationObserver(()=>{if(!refresh)refresh=setTimeout(()=>{refresh=null;check()},150)}).observe(document.body,{childList:true,subtree:true})
setInterval(check,1500)
document.addEventListener('visibilitychange',check)
window.addEventListener('pagehide',()=>{if(busy||Date.now()>=finishedUntil)send('Idle',false)})
check()

