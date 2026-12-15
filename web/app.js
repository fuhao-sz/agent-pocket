'use strict';
const $ = s => document.querySelector(s);
const html = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const icons = {
 overview:'M3 4h18v12H3z M12 16v4 M7 20h10 M7 12V9 M12 12V7 M17 12v-2',
 mic:'M9 5a3 3 0 1 1 6 0v6a3 3 0 1 1-6 0z M5 10v1a7 7 0 1 0 14 0v-1 M12 18v4 M9 22h6',
 plus:'M12 5v14M5 12h14',
 photo:'M5 3h14q2 0 2 2v14q0 2-2 2H5q-2 0-2-2V5q0-2 2-2 M3 17l5-5 4 4 4-6 5 6 M8 8a1 1 0 1 0 2 0 1 1 0 1 0-2 0',
 camera:'M4 7h3l2-3h6l2 3h3q2 0 2 2v9q0 2-2 2H4q-2 0-2-2V9q0-2 2-2 M8 13a4 4 0 1 0 8 0 4 4 0 1 0-8 0',
 document:'M5 3h9l5 5v13H5z M14 3v6h5 M9 13h6 M9 17h4',
 home:'M4 4h6v6H4z M14 4h6v6h-6z M4 14h6v6H4z M14 14h6v6h-6z',
 pulse:'M2 12h5l3-9 4 18 3-9h5',
 phone:'M7 2h10a2 2 0 0 1 2 2v16a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2 M11 18h2',
 search:'M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0 M15 15l6 6',
 back:'M15 5l-7 7 7 7',
 send:'M12 20V4m-7 7 7-7 7 7',
 terminal:'M5 6l6 6-6 6m8 0h6',
 folder:'M3 6a1 1 0 0 1 1-1h5l2 2h9a1 1 0 0 1 1 1v10a1 1 0 0 1-1 1H4a1 1 0 0 1-1-1z',
 down:'M6 9l6 6 6-6', right:'M9 6l6 6-6 6',
 shield:'M12 2L3 6v6q1 7 9 10 8-3 9-10V6z M8 12l3 3 5-6',
 clock:'M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0 M12 7v5l3 2',
};
const icon = name => '<svg width="20" height="20" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" fill="none" aria-hidden="true"><path d="'+icons[name]+'"/></svg>';
document.querySelectorAll('[data-icon]').forEach(n=> n.innerHTML=icon(n.dataset.icon));
const local = location.hostname==='127.0.0.1' && location.port==='8765';
const states = {running:'进行中',done:'已完成',failed:'失败',stopped:'已中断',unknown:'待核实',waiting:'待处理'};
const tabs={home:'会话',overview:'总览',pulse:'动态',phone:'设备'};
let admin=false, rows=[], selected='', filter='全部', tab='home', online=false, authenticated=false;
let timer, loading=false, revision=0, logs='', submitting=false, networkBusy=false;
let machineId='',machineLabel='',generation=0;
const selections=new Map();
function route(path){
 return machineId&&/^(sessions|projects|options|controls|live|task|uploads|outbox|goals|files|start)([/?]|$)/.test(path)?'remote/'+machineId+'/'+path:path;
}
const drafts=new Map(), requests=new Map(), textarea=$('textarea');
const current=()=>rows.find(r=>r.id===selected);
const short=ts=>new Date(ts).toLocaleTimeString('zh-CN',{hour:'2-digit',minute:'2-digit',hour12:false});
const today=ts=>new Date(ts).toDateString()===new Date().toDateString();
function when(seconds){
 const ts=seconds*1000, age=(Date.now()-ts)/1000;
 if(age<60)return '刚刚';
 if(age<3600)return Math.floor(age/60)+' 分钟前';
 if(today(ts))return short(ts);
 return new Date(ts).toLocaleDateString('zh-CN',{month:'numeric',day:'numeric'});
}
function agent(row){
 return row.agent==='Codex'?'<b class="avatar codex">'+icon('terminal')+'</b>':'<b class="avatar claude">✳</b>';
}
function badge(row){return '<span class="badge '+row.status+'">'+states[row.status]+'</span>'}
function toast(msg){clearTimeout(timer); $('#toast').textContent=msg; $('#toast').hidden=false; timer=setTimeout(()=>$('#toast').hidden=true,3900)}
function lock(){
 disconnectLive();endSpeech();
 authenticated=false; $('#app').hidden=true; $('#login').hidden=false;
 if(local){
  $('#pairtitle').textContent='连接本机控制台'; $('#pairhint').textContent='输入启动窗口中的本机登录码，或从启动脚本重新打开。';
  $('#code').maxLength=80; $('#code').inputMode='text'; $('#code').placeholder='本机登录码';
 }
}
async function api(path, body){
 const resp=await fetch('/api/'+route(path), {cache:'no-store',signal:AbortSignal.timeout(30000),
  ...(body!==undefined?{method:'POST',headers:{'Content-Type':'application/json','X-Pocket':'1'},body:JSON.stringify(body)}:{})});
 if(resp.status===401)lock();
 await translations;
 const data=translateResponse(await resp.json().catch(()=>({})));
 if(!resp.ok)throw Error(typeof data.detail==='string'?data.detail:'连接失败，请检查网络');
 return data;
}
async function login(code){
 try{await api('login',{code}); $('#code').value=''; $('#loginError').textContent=''; await sync()}
 catch(e){lock();$('#loginError').textContent=e.message}
}
$('#pair').onsubmit=e=>{e.preventDefault();login($('#code').value.trim())};
function nav(){
 document.querySelectorAll('nav').forEach(n=>n.innerHTML=Object.entries(tabs).map(([id,label])=>
  '<button data-tab="'+id+'" class="'+(tab===id?'active':'')+'">'+icon(id)+label+'</button>').join(''));
 $('#home').hidden=tab!=='home'; $('#page').hidden=tab==='home';
}
function showTab(t){
 disconnectLive();endSpeech();
 tab=t; $('#app').classList.remove('reading'); nav();
 if(t==='phone')devices();
 if(t==='pulse')activity();
 if(t==='overview')overview();
 if(t==='home'){render();detail(true)}
}
function metric(label, num, f){
 return '<button data-filter="'+f+'"><b>'+num+'</b><span>'+label+'</span></button>'
}
function matches(r,f){
 return f==='全部'||r.agent===f||r.status===f||
  (f==='attention'&&['failed','waiting'].includes(r.status))||
  (f==='today'&&r.status==='done'&&today(r.end*1000));
}
function groupList(list,card,q){
 const groups=new Map();
 for(const r of list){
  if(!groups.has(r.group))groups.set(r.group,[]);
  groups.get(r.group).push(r);
 }
 const ordered=Array.from(groups.values()).sort((a,b)=>Number(b[0].group==='default')-Number(a[0].group==='default'));
 return ordered.map(items=>{
  const r=items[0],key='fold.'+machineId+'.'+r.group,stored=localStorage.getItem(key);
  const open=q||filter!=='全部'||(stored===null?(r.group!=='default'||items.length<=4||list[0]?.group===r.group):stored==='open');
  const active=items.filter(x=>x.status==='running').length;
  return '<section class="group"><div class="group-head"><button class="fold" data-group="'+html(r.group)+'" aria-expanded="'+!!open+'">'+
   icon(open?'down':'right')+'<span>'+html(r.project)+(r.groupPath?'<small>'+html(r.groupPath)+'</small>':'')+'</span>'+
   (active?'<em>'+active+' 进行中</em>':'')+'<b>'+items.length+'</b></button>'+
   (r.root?'<button data-new="'+html(r.root)+'" aria-label="在此项目新建会话">＋</button>':'')+'</div>'+
   (open?items.map(card).join(''):'')+'</section>';
 }).join('');
}
function render(){
 $('#metrics').innerHTML=[['进行中','running'],['今日完成','today'],['需关注','attention']].map(([l,f])=>metric(l,rows.filter(r=>matches(r,f)).length,f)).join('');
 const filters={'全部':'全部','Codex':'Codex','Claude Code':'Claude Code',running:'进行中'};
 if(filter==='today'||filter==='attention') filters[filter]=filter==='today'?'今日完成':'需关注';
 $('#filters').innerHTML=Object.entries(filters).map(([f,l])=>'<button data-filter="'+f+'" class="'+(filter===f?'on':'')+'">'+l+'</button>').join('');
 const q=$('#query').value.trim().toLowerCase();
 const list=rows.filter(r=>matches(r,filter)&&[r.title,r.project,r.agent].join(' ').toLowerCase().includes(q));
 const markup=groupList(list,r=>'<button class="row '+(selected===r.id?'chosen':'')+'" data-id="'+r.id+'">'+agent(r)+
  '<div class="summary"><div class="line"><span>'+r.agent+'</span>'+badge(r)+'<time>'+when(r.updated)+'</time></div><strong>'+html(r.title)+'</strong><div class="project">'+icon('folder')+html(r.project)+(r.queue?' · '+r.queue+' 条排队':'')+'</div></div></button>',q);
 $('#list').innerHTML=markup||'<div class="empty">没有匹配的会话</div>';
}
$('#query').oninput=render;
function activity(){
 $('#page').innerHTML='<h1>最近动态</h1><p>按每个会话最近一次更新排序</p>'+rows.slice(0,40).map(r=>'<button class="card update" data-id="'+r.id+'"><div class="line">'+agent(r)+r.agent+badge(r)+'<time>'+when(r.updated)+'</time></div><strong>'+html(r.title)+'</strong><p>'+html(r.preview)+'</p></button>').join('');
}
function select(id){
 endSpeech();
 if(selected)drafts.set(selected,textarea.value);
 selected=id; textarea.value=drafts.get(id)||''; logs=''; revision++;
 tab='home';nav(); $('#app').classList.add('reading');
 if(location.hash!=='#thread')history.pushState(null,'','#thread');
 render();$('#feed').textContent='';$('#receipt').textContent=''; detail(true);
}
window.onpopstate=()=>{endSpeech();$('#app').classList.remove('reading')};
function timeline(events){
 let out='', tools=[];
 function flush(){
  if(!tools.length)return;
  out+='<details><summary>'+icon('terminal')+html(tools.at(-1).text)+(tools.length>1?' 等 '+tools.length+' 项':'')+icon('down')+'</summary>'+
   tools.map(x=>'<div><time>'+short(x.time)+'</time>'+html(x.text)+'</div>').join('')+'</details>';tools=[];
 }
 let date='';
 for(const e of events){
  const d=today(e.time)?'今天':new Date(e.time).toLocaleDateString('zh-CN');
  if(date!==d){flush();out+='<div class="day">'+d+'</div>';date=d}
  if(e.role==='tool'){tools.push(e);continue}
  flush();
  const mine=e.role==='user';
  out+='<div class="message '+(mine?'user':'agent')+'"><div class="who">'+(mine?'我':agent(current())+current().agent)+'<time>'+short(e.time)+'</time></div><div class="bubble'+(mine?'':' markdown')+'">'+(mine?html(e.display??e.text):markdown(e.display??e.text))+'</div>'+attachments(e.files)+'</div>';
 }
 flush();return out;
}
async function detail(force=false){
 const r=current(), rev=++revision;
 $('#composer').hidden=!r;connectLive(r);
 if(!r){$('#topic').innerHTML=''; $('#feed').innerHTML='<div class="empty">选择一个会话查看进度</div>';return}
 $('#topic').innerHTML='<button class="back" aria-label="返回" data-action="back">'+icon('back')+'</button>'+agent(r)+
 '<div class="summary"><strong>'+html(r.title)+'</strong><div class="line">'+r.agent+' · '+html(r.project)+' · '+html(r.id.split('-')[1])+'</div></div>'+badge(r);
 textarea.placeholder='发送消息给 '+r.agent+'…';
 $('#tip').textContent=machineLabel+' · '+(r.queue?r.queue+' 条排队中 · ':'')+(r.agent==='Codex'?'后台处理 · 忙时排队':'后台恢复已关闭的 Claude 会话');
 toolLine();refreshComposer(r);
 enable();
 try{
  const d=await api('sessions/'+r.id);
  if(rev!==revision||selected!==r.id)return;
  const last=d.receipts.at(-1);
  showReceipt(last,r);
  const key=JSON.stringify(d.events);
  if(!force&&logs===key)return;
  logs=key;
  const feed=$('#feed'), bottom=feed.scrollHeight-feed.clientHeight-feed.scrollTop<90;
  const expanded=Array.from(feed.querySelectorAll('details')).map(n=>n.open);
  feed.innerHTML=timeline(d.events)||'<div class="empty">暂无对话记录</div>';
  liveFeed();
  if(!force)feed.querySelectorAll('details').forEach((n,i)=>n.open=!!expanded[i]);
  if(force||bottom)feed.scrollTop=feed.scrollHeight;
 }catch(e){if(rev===revision)$('#receipt').textContent=e.message}
}
const heldDrafts=new Map();
function showReceipt(last,row){
 const box=$('#receipt');
 if(!last){box.textContent='';box.className='';return}
 const wait=last.state==='waiting'&&/^[a-f0-9-]{32,36}$/.test(last.ticket);
 const branch=/^codex-[a-f0-9-]{36}$/.test(last.branch);
 const desc=[last.model,last.mode!=='default'?modes[last.mode]:'',last.effort?efforts[last.effort]:''].filter(Boolean).join(' · ');
 const content='<span>'+html(last.info)+(desc?' · '+html(desc):'')+' · '+short(last.time)+'</span>'+
  (wait?'<div><button data-defer="fork">在分支执行</button><button data-defer="cancel">取消等待</button></div>':'')+
  (branch?'<button data-branch>查看分支</button>':'')+
  (last.state==='cancelled'&&heldDrafts.has(last.key)?'<button data-restore>恢复草稿</button>':'');
 if(box.innerHTML===content&&box.dataset.ticket===String(last.ticket))return;
 box.dataset.ticket=last.ticket;
 box.className=last.state||'';box.innerHTML=content;
 if(box.querySelector('[data-restore]'))box.querySelector('[data-restore]').onclick=()=>{
  const saved=heldDrafts.get(last.key);
  if(!saved||saved.context!==contextKey())return;
  if(textarea.value||preferences(saved.context).items.length||selections.get(row.id)?.length)return toast('请先处理当前草稿');
  composing.set(saved.context,saved.prefs);
  selections.set(row.id,saved.tools);
  textarea.value=saved.text;
  heldDrafts.delete(last.key);
  $('#replyControls').dataset.key='';refreshComposer(row);toolLine();enable();showReceipt(last,row);
 };
 if(branch)box.querySelector('[data-branch]').onclick=async()=>{
  if(rows.some(r=>r.id===last.branch))return select(last.branch);
  pendingSession=last.branch;await sync();
 };
 for(const button of box.querySelectorAll('[data-defer]'))button.onclick=async()=>{
  const action=button.dataset.defer;
  if(action==='fork'&&!confirm('在同一目录创建带原会话上下文的分支，立即按所选设置执行？原会话会继续运行，请避免同时修改同一文件。'))return;
  const epoch=generation;
  try{
   const result=await api('outbox/'+last.ticket+'/'+action,{});
   if(epoch!==generation||row.id!==selected)return;
   showReceipt(result,row);await detail();
  }catch(e){toast(e.message)}
 };
}
function enable(){
 $('.sendbtn').disabled=(!textarea.value.trim()&&!filePrompt(contextKey()))||submitting||!online||!current();
 $('#replyControls').inert=submitting;
}
textarea.oninput=enable;
$('#send').onsubmit=async e=>{
 e.preventDefault();
 const r=current(),text=textarea.value.trim()||filePrompt(contextKey());
 if(!r||!text||submitting||!online)return;
 if(voiceCapture||recording)return toast('请先结束听写');
 if(r.agent==='Claude Code'&&!confirm('在原项目中使用 Claude Code 恢复此会话并执行这条消息？将使用电脑上的账号和额度。'))return;
 const prev=requests.get(r.id),tools=(selections.get(r.id)||[]).map(t=>t.id);
 const context=contextKey(r.id);
 let settings;
 try{settings=chosenParams(context)}catch(err){return toast(err.message)}
 if(!settings)return;
 const signature=JSON.stringify([text,tools,settings]);
 const key=prev?.signature===signature?prev.key:crypto.randomUUID();
 requests.set(r.id,{signature,key});endSpeech();submitting=true;enable();
 try{
  const result=await api('sessions/'+r.id,{text,key,tools,...settings});
  if(result.state==='error'){
   requests.delete(r.id);
   await detail();
   return toast(result.info);
  }
  if(result.state==='waiting'){
   const prefs=preferences(context);
   heldDrafts.set(key,{context,prefs,tools:selections.get(r.id)||[],text:textarea.value.trim()===text?textarea.value:text});
   composing.delete(context);
   if(heldDrafts.size>10){
    const oldest=heldDrafts.keys().next().value;
    heldDrafts.get(oldest).prefs.items.forEach(i=>{if(i.preview)URL.revokeObjectURL(i.preview)});
    heldDrafts.delete(oldest);
   }
  }else resetMessage(context);
  if(selected===r.id)$('#replyControls').dataset.key='';
  requests.delete(r.id);
  selections.delete(r.id);
  if(selected===r.id&&textarea.value.trim()===text)textarea.value='';
  if(drafts.get(r.id)?.trim()===text)drafts.delete(r.id);
  if(result.state==='waiting'&&selected===r.id)showReceipt(result,r);
  await detail();
 }catch(e){toast(e.message)}finally{submitting=false;enable()}
};
async function sync(){
 if(loading)return;
 loading=true;const epoch=generation;
 try{
  const d=await api('sessions');if(epoch!==generation)return;
  if(!Array.isArray(d.rows)||d.rows.some(r=>!/^(codex|claude)-[a-f0-9-]{36}$/.test(r.id)||!Object.hasOwn(states,r.status)))throw Error('会话数据不兼容，请更新电脑服务');
  if(authenticated&&online)foregroundAlerts(rows,d.rows);
  if(!machineId)localDictation=!!d.dictation;
  rows=d.rows;admin=d.admin;machineLabel=d.machine||'当前电脑';
  $('#machineName').textContent=machineLabel;
  $('#machine').disabled=admin;
  if(!authenticated){authenticated=true;$('#login').hidden=true;$('#app').hidden=false;nav()}
  online=true;
  $('#warning').textContent=d.errors.join(' · ');
  if(!current()){
   if(selected){drafts.set(selected,textarea.value);$('#app').classList.remove('reading')}
   selected=rows[0]?.id||'';logs='';textarea.value=drafts.get(selected)||''
  }
  if(pendingSession){
   const id=pendingSession;pendingSession='';
   if(rows.some(r=>r.id===id)){select(id);return}
   toast('该会话已归档或不可用');
  }
  if(tab==='home'){render();await detail()}
  if(tab==='pulse')activity();
  if(tab==='phone'&&admin&&!networkBusy&&$('.paircard')){
   const s=await api('network');
   if(!networkBusy&&$('.digits')&&($('.digits').textContent!==(s.code||'请重新生成')||!s.url))devices();
  }
 }catch(e){
  if(epoch!==generation)return;
  online=false;
  const offline=e.name==='TypeError'||e.name==='TimeoutError'?'连接中断，请确认手机 Tailscale 已连接，电脑已开机。':e.message;
  if(authenticated){$('#warning').textContent=offline;$('#receipt').textContent=offline}
  if(!authenticated){lock();if(e.message!=='请先配对')$('#loginError').textContent=offline}
 }finally{
  if(epoch!==generation)return;
  loading=false;
  $('#live').innerHTML='<i></i>'+(online?'已连接':'重新连接');
  $('#live').className=online?'':'offline';enable();
 }
}
async function devices(mode, revoke){
 if(networkBusy)return;
 networkBusy=true;
 const page=$('#page');
 page.innerHTML='<h1>设备连接</h1><p>正在获取连接状态…</p>';
 try{
  let panel='';
  if(admin){
   let data, error='';
   try{data=revoke?await api('revoke/'+revoke,{}):await api('network',mode?{mode}:undefined)}
   catch(e){error=e.message; data=await api('network')}
   const lan=data.fingerprint;
   panel='<div class="card"><h2>连接手机</h2><p>电脑和手机登录同一个 Tailscale 网络，手机使用流量也能访问。</p>'+
    '<div class="actions"><button class="primary" data-mode="remote">开启远程访问</button><button data-mode="lan">仅局域网</button></div>'+
    '<p class="error">'+html(error)+'</p></div>';
   if(data.url)panel+='<div class="card paircard"><h2>'+(lan?'局域网':'Tailscale 私网')+' · 等待配对</h2><img width="176" height="176" src="/api/qr" alt="连接二维码"><p>'+html(data.url)+'</p>'+
    (lan?'<p>仅限可信 Wi-Fi。自签证书 SHA-256 指纹</p><code>'+html(lan)+'</code>':'')+
    '<div class="digits">'+html(data.code||'请重新生成')+'</div><p>配对码 5 分钟内有效，仅限一台设备。扫码后先添加到主屏幕，再打开应用输入配对码。</p>'+
    '<div class="actions"><button data-mode="renew">生成新码</button><button data-mode="off">关闭手机访问</button></div></div>';
   panel+='<div class="card"><h2>已配对设备</h2>'+data.devices.map(d=>'<div class="line">'+d.label+' · '+d.id.slice(-4)+(d.pushEnabled?' · 已开启推送':'')+'<button data-revoke="'+d.id+'">撤销</button></div>').join('')+'<p>'+(data.devices.length?'授权有效期 30 天。撤销后下次请求即失效。':'暂无配对设备')+'</p><button data-action="devices">刷新设备</button></div>';
  }else{
   panel=pushPanel+'<div class="card"><h2>主电脑</h2><p>'+html(location.host)+'</p><button data-action="logout">解除本机配对</button></div>';
  }
  if(tab==='phone')page.innerHTML='<h1>设备连接</h1>'+panel+'<div class="card"><h2>安装到手机</h2><p>iPhone 在 Safari 分享菜单中选「添加到主屏幕」。安卓在 Chrome 菜单中选「安装应用」或「添加到主屏幕」。</p>'+(admin?'<button data-action="shutdown">停止电脑服务</button>':'')+'</div>';
  if(tab==='phone'){
   page.querySelector('h1').insertAdjacentHTML('afterend','<div class="card" id="hostSettings"></div>');
   if(admin){folderSettings();setupChecklist()}else{hostSettings();setupPush()}
  }
 }catch(e){toast(e.message)}finally{networkBusy=false}
}
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b)return;
 const {id,tab:t,action,mode,revoke,filter:f}=b.dataset;
 if(b.dataset.group){
  const key='fold.'+machineId+'.'+b.dataset.group;
  if(filter!=='全部'||$('#query').value.trim())return toast('筛选时显示全部匹配会话');
  localStorage.setItem(key,b.getAttribute('aria-expanded')==='true'?'closed':'open');render();
 }
 if(b.dataset.new)openCreate(b.dataset.new);
 if(id)select(id);
 if(t)showTab(t);
 if(f){filter=f===filter?'全部':f;render();$('#list').scrollTop=0}
 if(mode||revoke)devices(mode,revoke);
 if(action==='back'){endSpeech();if(location.hash==='#thread')history.back();else $('#app').classList.remove('reading')}
 if(action==='refresh')sync();
 if(action==='devices')devices();
 if(action==='shutdown'&&confirm('停止电脑服务并断开所有手机？'))api('shutdown',{}).then(()=>{
  authenticated=false;$('#app').hidden=true;toast('服务已停止，双击 start.cmd 可重新启动');
 }).catch(e=>toast(e.message));
 if(action==='logout')api('logout',{}).then(()=>location.reload()).catch(e=>toast(e.message));
});
const key=location.hash.slice(1), openPair=local&&location.search==='?pair';
let pendingSession=new URLSearchParams(location.search).get('session');
if(!local&&'serviceWorker'in navigator){
 navigator.serviceWorker.addEventListener('message',e=>{
  if(e.data?.type==='session'){
   if(machineId){toast('主电脑有新通知，请切回查看');return}
   pendingSession=e.data.session;sync()
  }
 });
}
history.replaceState(null,'','/');
if(key&&local&&key!=='thread'){
 login(key).then(()=>{if(openPair&&admin&&!localStorage.getItem('setupSkipped'))showTab('phone')});
}else sync();
setInterval(()=>{if(!document.hidden&&authenticated)sync()},3000);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)sync()});
