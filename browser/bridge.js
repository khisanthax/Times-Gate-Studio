chrome.runtime.onMessage.addListener((msg,sender,reply)=>{
  if(!sender.tab || !sender.url)return;
  const service={'chatgpt.com':'ChatGPT','claude.ai':'Claude'}[new URL(sender.url).hostname];
  if(!service)return;
  chrome.runtime.sendNativeMessage('local.timesgate.studio',{service,state:msg.state,task:'tab'+sender.tab.id,front:!!msg.front},()=>{
    reply(!chrome.runtime.lastError)
  });
  return true;
});

