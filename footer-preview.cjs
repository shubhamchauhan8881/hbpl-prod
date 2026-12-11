const fs=require('fs');
(async()=>{
const tabs=await(await fetch('http://localhost:9335/json/list')).json();
const ws=new WebSocket(tabs.find(t=>t.type==='page').webSocketDebuggerUrl);
await new Promise(r=>ws.onopen=r);let id=0;const pending=new Map();ws.onmessage=e=>{const d=JSON.parse(e.data);if(d.id){pending.get(d.id)(d.result);pending.delete(d.id)}};
const call=(method,params={})=>new Promise(r=>{pending.set(++id,r);ws.send(JSON.stringify({id,method,params}))});
fs.mkdirSync('artifacts/footer',{recursive:true});
for(const page of ['home','about'])for(const mobile of [false,true]){
await call('Emulation.setDeviceMetricsOverride',{width:mobile?390:1440,height:mobile?844:1000,deviceScaleFactor:1,mobile:false});
await call('Page.navigate',{url:'http://localhost:3000/'+(page==='home'?'':'about')});
await new Promise(r=>setTimeout(r,8000));
const result=await call('Runtime.evaluate',{expression:"(()=>{document.documentElement.style.scrollBehavior='auto';const f=document.querySelector('footer');window.scrollTo(0,0);const r=f.getBoundingClientRect();return {x:0,y:window.scrollY+r.top,width:innerWidth,height:r.height,logo:f.querySelector('img').naturalWidth,overflow:document.documentElement.scrollWidth>innerWidth}})()",returnByValue:true});
console.log(page,mobile,result.result.value);
await new Promise(r=>setTimeout(r,1000)); const rect=result.result.value;
const shot=await call('Page.captureScreenshot',{format:'png',captureBeyondViewport:true,clip:{x:0,y:rect.y,width:rect.width,height:rect.height,scale:1}});
fs.writeFileSync('artifacts/footer/'+page+'-'+(mobile?'mobile':'desktop')+'.png',Buffer.from(shot.data,'base64'));
}ws.close();
})();


