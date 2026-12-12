'use strict';
const $=id=>document.getElementById(id);let token='',busy=false,demo=false;
const glyphs={claude:'✳',chatgpt:'◎',vscode:'⌘',labview:'▷',pycharm:'▣',explorer:'▱',powershell:'>_',taskmgr:'▥'};
function result(message,error=false){$('result').textContent=message;$('result').classList.toggle('error',error);}
async function api(path,body){const opts={headers:{Authorization:'Bearer '+token},cache:'no-store'};if(body!==undefined){opts.method='POST';opts.headers['Content-Type']='application/json';opts.body=JSON.stringify(body);}const r=await fetch('/api/'+path,opts);const j=await r.json();if(!r.ok||!j.ok){const e=new Error(j.error||'Request failed');e.status=r.status;throw e;}return j.data;}
function disconnect(){resetRemote();token='';$('token').value='';$('dashboard').hidden=true;$('login').hidden=false;$('connection').textContent='Disconnected';$('connection').classList.remove('online');$('computer').textContent='PC';$('history').replaceChildren();$('processList').replaceChildren();result('Ready.');}
function displayStatus(s){demo=s.demo;$('computer').textContent=s.computer;$('info').textContent=(s.demo?'DEMO · no PC actions':'Agent v'+s.version)+' · Uptime '+Math.floor(s.uptime_s/60)+' min';}
function text(tag,s,cls){const e=document.createElement(tag);e.textContent=s;if(cls)e.className=cls;return e;}
function renderShortcuts(group,items,action){const root=$(group);root.replaceChildren();if(!items.length){root.append(text('p','No shortcuts configured. Edit config.json on the PC.'));return;}for(const item of items){const b=document.createElement('button');b.type='button';b.className=group==='apps'?'tile':'rowbtn';b.append(text('span',group==='apps'?(glyphs[item.id]||'▣'):group==='folders'?'▱':'>_','glyph'),text('span',item.name));if(group!=='apps')b.append(text('span','›'));b.addEventListener('click',()=>execute({action,id:item.id}));root.append(b);}}
async function history(){const rows=await api('history');$('history').replaceChildren();if(!rows.length)$('history').append(text('p','No commands yet.'));for(const r of rows){const d=document.createElement('div');d.className='record';d.append(text('strong',r.name),text('small',r.time+' · '+r.message));$('history').append(d);}}
async function connect(){if(busy)return;busy=true;$('connect').disabled=true;$('loginError').textContent='';token=$('token').value.trim();try{const s=await api('status');const c=await api('catalog');displayStatus(s);renderShortcuts('apps',c.apps,'app');renderShortcuts('folders',c.folders,'folder');renderShortcuts('scripts',c.scripts,'script');$('power').hidden=!c.allow_power_actions;$('remoteControls').hidden=!c.allow_remote_control;$('remoteDisabled').hidden=!!c.allow_remote_control;await history();$('token').value='';$('login').hidden=true;$('dashboard').hidden=false;$('connection').textContent=s.demo?'Demo online':'Online';$('connection').classList.add('online');}catch(e){token='';$('loginError').textContent=e.message;}finally{busy=false;$('connect').disabled=false;}}
async function execute(body){if(busy||remoteBusy)return;busy=true;const controls=Array.from($('dashboard').querySelectorAll('button'));controls.forEach(b=>b.disabled=true);result('Sending command…');try{const d=await api('execute',body);result(d.message);if(d.screenshot)displayFrame(d);if(d.status)displayStatus(d.status);if(d.processes){$('processList').replaceChildren();for(const p of d.processes){const r=document.createElement('div');r.className='record';r.append(text('strong',p.ProcessName+' · '+p.Id),text('small',p.MainWindowTitle||''));$('processList').append(r);}if(!d.processes.length)$('processList').append(text('p','No visible windows found.'));}await history();$('connection').textContent=demo?'Demo online':'Online';$('connection').classList.add('online');}catch(e){if(e.status===401){disconnect();$('loginError').textContent='Session not authorized. Reconnect.';}else{result(e.message,true);if(!e.status){$('connection').textContent='Connection lost';$('connection').classList.remove('online');}}}finally{busy=false;controls.forEach(b=>b.disabled=false);syncRemote();}}
function sendCommand(){const t=$('command').value.trim();if(!t)return;const power=/^(lock|restart|shutdown)(\s+pc)?$/i.test(t);if(power&&!window.confirm('Execute '+t+' on the PC?'))return;execute({action:'command',text:t,confirm:power});}
$('connect').onclick=connect;$('token').addEventListener('keydown',e=>{if(e.key==='Enter')connect();});$('logout').onclick=disconnect;$('send').onclick=sendCommand;$('command').addEventListener('keydown',e=>{if(e.key==='Enter')sendCommand();});$('openFolder').onclick=()=>execute({action:'folder_path',path:$('folderPath').value.trim()});$('status').onclick=()=>execute({action:'status'});$('processes').onclick=()=>execute({action:'processes'});$('refresh').onclick=()=>history().catch(e=>result(e.message,true));document.querySelectorAll('[data-power]').forEach(b=>b.onclick=()=>{if(window.confirm('Execute '+b.dataset.power+' on the PC?'))execute({action:'power',id:b.dataset.power,confirm:true});});

let frame=null,still=null,activeTarget=null,remoteBusy=false,liveTimer=null,liveOn=false,generation=0,lastPoint={x:.5,y:.5};
const mods=new Set();
function syncRemote(){
 const armed=$('remoteEnable').checked&&!remoteBusy&&!busy;
 for(const b of $('keypad').children)b.disabled=!armed||!activeTarget?.id;
 for(const b of $('modifiers').children)b.disabled=!armed;
 for(const id of ['sendText','sendEnter'])$(id).disabled=!armed||!activeTarget?.id;
 for(const id of ['scrollUp','scrollDown','padLeft','padRight','padDouble','padUp','padDown'])$(id).disabled=!armed||!frame;
 for(const id of ['clipRead','clipWrite'])$(id).disabled=!armed;
 for(const id of ['saveScreen','shareScreen'])$(id).disabled=!still;
}
function target(t){activeTarget=t;$('activeWindow').textContent=t?.title||'No active window';syncRemote();}
function stopLive(){liveOn=false;clearTimeout(liveTimer);liveTimer=null;$('live').textContent='Start live view';}
function resetRemote(){generation++;stopLive();setExpanded(false);$('clipText').value='';$('clipInfo').textContent='';padPending={dx:0,dy:0};frame=null;still=null;activeTarget=null;lastPoint={x:.5,y:.5};mods.clear();$('remoteEnable').checked=false;$('screenImage').removeAttribute('src');$('screenImage').hidden=true;$('screenEmpty').hidden=false;$('screenInfo').textContent='';$('keyboardInfo').textContent='';$('keyboardText').value='';$('activeWindow').textContent='No active window checked';for(const b of $('modifiers').children)b.setAttribute('aria-pressed','false');syncRemote();}
function displayFrame(d){frame=d.screenshot;if(frame.image.startsWith('data:image/png;'))still=frame;$('screenImage').src=frame.image;$('screenImage').hidden=false;$('screenEmpty').hidden=true;$('screenInfo').textContent=(frame.demo?'SIMULATION · ':'')+frame.width+' × '+frame.height+' · '+new Date().toLocaleTimeString();target(d.foreground);}
async function remote(body,statusId,cb,quiet=false){
 if(busy||remoteBusy||!token)return false;
 const gen=generation;remoteBusy=true;syncRemote();if(!quiet)$(statusId).textContent='Sending…';
 try{const d=await api('execute',body);if(gen!==generation)return false;if(!quiet)$(statusId).textContent=d.message;cb(d);return true;}
 catch(e){if(gen!==generation)return false;$(statusId).textContent=e.message;if(e.status===401){disconnect();$('loginError').textContent='Session not authorized. Reconnect.';}else if(body.action==='keyboard'){target(null);}if(!e.status)stopLive();return false;}
 finally{remoteBusy=false;syncRemote();}
}
$('capture').onclick=()=>{stopLive();remote({action:'screenshot'},'screenInfo',displayFrame);};
async function liveTick(){if(!liveOn)return;if(!gesture&&!padGesture&&!padPending.dx&&!padPending.dy)await remote({action:'screenshot',live:true,quality:$('quality').value},'screenInfo',displayFrame,true);if(liveOn)liveTimer=setTimeout(liveTick,({fast:250,balanced:500,sharp:850})[$('quality').value]);}
$('live').onclick=()=>{if(liveOn){stopLive();return;}liveOn=true;$('live').textContent='Stop live view';liveTick();};
function filename(){return 'RoBo-PC-'+new Date().toISOString().replace(/[:.]/g,'-')+'.png';}
function download(){if(!still)return;const a=document.createElement('a');a.href=still.image;a.download=filename();document.body.append(a);a.click();a.remove();}
$('saveScreen').onclick=download;
$('shareScreen').onclick=async()=>{if(!still)return;try{const bytes=Uint8Array.from(atob(still.image.split(',')[1]),c=>c.charCodeAt(0));const f=new File([bytes],filename(),{type:'image/png'});if(navigator.share&&navigator.canShare&&navigator.canShare({files:[f]}))await navigator.share({files:[f],title:'PC screenshot'});else{download();$('screenInfo').textContent='Share unavailable in this browser context. Use the downloaded PNG in Files/Gallery.';}}catch(e){if(e.name!=='AbortError')$('screenInfo').textContent=e.message;}};
$('remoteEnable').onchange=()=>{if($('remoteEnable').checked&&!confirm('Enable full desktop mouse and keyboard input on your PC?'))$('remoteEnable').checked=false;if(!$('remoteEnable').checked){padPending={dx:0,dy:0};mods.clear();for(const b of $('modifiers').children)b.setAttribute('aria-pressed','false');}syncRemote();};
function pointer(kind,p,delta){if(!$('remoteEnable').checked||!frame)return;remote({action:'pointer',confirm:true,bounds:frame.bounds,kind,...p,delta},'keyboardInfo',d=>target(d.foreground));}
$('screenImage').onclick=e=>{const r=e.currentTarget.getBoundingClientRect();if(!r.width||!r.height||$('mouseMode').value==='drag')return;lastPoint={x:Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),y:Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))};pointer($('mouseMode').value,lastPoint);};
$('scrollUp').onclick=()=>pointer('scroll',lastPoint,120);$('scrollDown').onclick=()=>pointer('scroll',lastPoint,-120);
$('focusCheck').onclick=()=>remote({action:'foreground'},'keyboardInfo',d=>target(d.foreground));
async function sendKeys(body){if(!$('remoteEnable').checked||!activeTarget?.id)return false;return remote({action:'keyboard',confirm:true,target:activeTarget,...body},'keyboardInfo',d=>target(d.foreground));}
async function sendText(enter){const t=$('keyboardText').value;if(!t)return;const value=t+(enter?'\n':'');if(value.length>1500){$('keyboardInfo').textContent='Maximum 1500 characters including Enter.';return;}if(enter&&!confirm('Send text and press Enter in '+activeTarget?.title+'?'))return;if(await sendKeys({mode:'text',text:value}))$('keyboardText').value='';}
$('sendText').onclick=()=>sendText(false);$('sendEnter').onclick=()=>sendText(true);
for(const m of ['ctrl','alt','shift','win']){const b=text('button',m.toUpperCase());b.setAttribute('aria-pressed','false');b.onclick=()=>{if(mods.has(m))mods.delete(m);else mods.add(m);b.setAttribute('aria-pressed',String(mods.has(m)));};$('modifiers').append(b);}
const keys=[['Esc','escape'],['Tab','tab'],['Enter','enter'],['⌫','backspace'],['Del','delete'],['Space','space'],['←','left'],['↑','up'],['↓','down'],['→','right'],['Home','home'],['End','end'],['PgUp','pageup'],['PgDn','pagedown'],...Array.from({length:12},(_,i)=>['F'+(i+1),'f'+(i+1)]),...Array.from('abcdefghijklmnopqrstuvwxyz0123456789',k=>[k.toUpperCase(),k])];
for(const [label,key] of keys){const b=text('button',label);b.onclick=async()=>{if(await sendKeys({mode:'key',key,mods:[...mods]})){mods.clear();for(const x of $('modifiers').children)x.setAttribute('aria-pressed','false');}};$('keypad').append(b);}
syncRemote();

function setExpanded(on){$('remotePanel').classList.toggle('expanded',on);document.body.classList.toggle('remote-expanded',on);$('fullScreen').textContent=on?'Exit expanded view':'Expand desktop';}
$('fullScreen').onclick=()=>setExpanded(!$('remotePanel').classList.contains('expanded'));
$('mouseMode').onchange=()=>{$('screenImage').classList.toggle('drag-mode',$('mouseMode').value==='drag');};
let gesture=null,padGesture=null,padPending={dx:0,dy:0},padTimer=null;
function point(e){const r=$('screenImage').getBoundingClientRect();return {x:Math.max(0,Math.min(1,(e.clientX-r.left)/r.width)),y:Math.max(0,Math.min(1,(e.clientY-r.top)/r.height))};}
$('screenImage').onpointerdown=e=>{if($('mouseMode').value!=='drag'||!$('remoteEnable').checked||!frame)return;e.preventDefault();gesture={id:e.pointerId,point:point(e),bounds:frame.bounds};e.currentTarget.setPointerCapture(e.pointerId);};
$('screenImage').onpointerup=e=>{if(!gesture||gesture.id!==e.pointerId)return;const g=gesture;gesture=null;const end=point(e);if(!$('remoteEnable').checked)return;remote({action:'drag',confirm:true,bounds:g.bounds,...g.point,end_x:end.x,end_y:end.y},'keyboardInfo',d=>target(d.foreground));};
$('screenImage').onpointercancel=()=>{gesture=null;};
function padAction(kind,extra={}){if(!$('remoteEnable').checked||!frame)return Promise.resolve(false);return remote({action:'pointer',kind,confirm:true,bounds:frame.bounds,...extra},'keyboardInfo',d=>target(d.foreground),true);}
async function flushPad(){padTimer=null;if(!$('remoteEnable').checked||!frame){padPending={dx:0,dy:0};return;}if(busy||remoteBusy){padTimer=setTimeout(flushPad,60);return;}const dx=Math.max(-500,Math.min(500,padPending.dx)),dy=Math.max(-500,Math.min(500,padPending.dy));if(!dx&&!dy)return;padPending.dx-=dx;padPending.dy-=dy;await padAction('relative',{dx,dy});if(padPending.dx||padPending.dy)padTimer=setTimeout(flushPad,50);}
function schedulePad(){if(padTimer===null)padTimer=setTimeout(flushPad,50);}
$('touchpad').onpointerdown=e=>{if(!$('remoteEnable').checked||!frame||padGesture)return;e.preventDefault();padGesture={id:e.pointerId,x:e.clientX,y:e.clientY,moved:0};e.currentTarget.setPointerCapture(e.pointerId);};
$('touchpad').onpointermove=e=>{if(!padGesture||padGesture.id!==e.pointerId)return;const dx=e.clientX-padGesture.x,dy=e.clientY-padGesture.y;padGesture.x=e.clientX;padGesture.y=e.clientY;padGesture.moved+=Math.abs(dx)+Math.abs(dy);padPending.dx=Math.max(-1500,Math.min(1500,padPending.dx+Math.round(dx*2)));padPending.dy=Math.max(-1500,Math.min(1500,padPending.dy+Math.round(dy*2)));schedulePad();};
$('touchpad').onpointerup=e=>{if(!padGesture||padGesture.id!==e.pointerId)return;const g=padGesture;padGesture=null;if(g.moved<5){padPending={dx:0,dy:0};padAction('current_click');}};
$('touchpad').onpointercancel=()=>{padGesture=null;padPending={dx:0,dy:0};};
$('padLeft').onclick=()=>padAction('current_click');$('padRight').onclick=()=>padAction('current_right');$('padDouble').onclick=()=>padAction('current_double');$('padUp').onclick=()=>padAction('current_scroll',{delta:120});$('padDown').onclick=()=>padAction('current_scroll',{delta:-120});
$('clipRead').onclick=()=>{if(!$('remoteEnable').checked||!confirm('Read text from the PC clipboard?'))return;remote({action:'clipboard_read',confirm:true},'clipInfo',d=>{$('clipText').value=d.text;});};
$('clipWrite').onclick=()=>{if(!$('remoteEnable').checked||!confirm('Replace the PC clipboard with this text?'))return;remote({action:'clipboard_write',confirm:true,text:$('clipText').value},'clipInfo',()=>{});};
$('clipCopy').onclick=async()=>{try{if(navigator.clipboard?.writeText){await navigator.clipboard.writeText($('clipText').value);$('clipInfo').textContent='Copied on phone.';return;}}catch(e){}$('clipText').focus();$('clipText').select();$('clipInfo').textContent='Select Copy using the phone selection menu.';};
$('clipClear').onclick=()=>{$('clipText').value='';$('clipInfo').textContent='Local text cleared.';};
syncRemote();
