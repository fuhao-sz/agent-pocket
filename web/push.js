'use strict';
function foregroundAlerts(previous,next){
 if(admin||document.hidden||!previous.length||localStorage.getItem('inApp')==='off')return;
 const old=new Map(previous.map(r=>[r.id,r]));
 const changed=next.filter(r=>{
  const before=old.get(r.id);
  return before&&['done','failed','waiting'].includes(r.status)&&(before.status!==r.status||r.end>before.end);
 });
 if(!changed.length)return;
 const r=changed[0];
 toast(changed.length===1?r.agent+' · '+r.project+' · '+states[r.status]:changed.length+' 个会话有新进展');
}
const pushPanel='<div class="card"><h2>连接与提醒</h2><p>'+
 (location.hostname.endsWith('.ts.net')?'Tailscale 私网已连接。外出时保留 VPN，安卓可在系统 VPN 设置中开启「始终开启」，iPhone 可在 Tailscale 设置按需连接。':'当前使用本地连接。使用移动网络请连接 Tailscale 并打开私网地址。')+
 '</p><p>只看页面内的提醒，无需启动 ntfy。需要锁屏提醒时，先测试下方手机推送。</p>'+
 '<button id="inApp"></button></div>'+'<div class="card push-card"><div class="line"><h2>手机推送</h2><span id="pushState" class="badge">检查中</span></div>'+
 '<p>任务完成、失败或需要处理时通知我。锁屏仅显示 Agent 名称和状态。</p>'+
 '<div id="pushActions" class="actions"></div><p id="pushHint" role="status"></p>'+
 '<details id="directPanel" hidden><summary>安卓备用通道 · ntfy</summary>'+
 '<p>浏览器收不到通知时，安装 <a href="https://ntfy.sh/#subscribe" target="_blank" rel="noopener noreferrer">ntfy 安卓版</a>，再用下方按钮订阅。请保持 Tailscale 在线，并允许 ntfy 在后台运行。</p>'+
 '<div id="directActions" class="actions"></div><p id="directHint" role="status"></p></details></div>';
let pushConfig, pushReg, pushBusy=false;
const appleMobile=/iPhone|iPad|iPod/.test(navigator.userAgent)||
 (navigator.platform==='MacIntel'&&navigator.maxTouchPoints>1);

function pushView(state, hint, buttons={}){
 if(!$('#pushState'))return;
 $('#pushState').textContent=state;
 $('#pushState').className='badge'+(state==='已开启'?' running':'');
 $('#pushHint').textContent=hint;
 $('#pushActions').innerHTML=Object.entries(buttons).map(([key,label],i)=>
  '<button data-push="'+key+'" class="'+(!i?'primary':'')+'">'+label+'</button>').join('');
}

async function setupPush(){
 if(!$('#pushState')||pushBusy)return;
 const toggle=$('#inApp');
 const update=()=>toggle.textContent='应用内提醒 · '+(localStorage.getItem('inApp')==='off'?'已关闭':'已开启');
 toggle.onclick=()=>{localStorage.setItem('inApp',localStorage.getItem('inApp')==='off'?'on':'off');update()};
 update();
 try{
  pushConfig=await api('push');
  if(!appleMobile)directView(pushConfig.direct);
 }catch{
  pushView('无法连接','请检查电脑端服务是否已更新。',{refresh:'重新检查'});return;
 }
 if(appleMobile&&!navigator.standalone&&!matchMedia('(display-mode: standalone)').matches){
  pushView('需安装','请在 iOS 16.4 或更高版本的 Safari 里选择「分享 → 添加到主屏幕」，再从图标打开并授权。');return;
 }
 if(!window.isSecureContext||!('serviceWorker'in navigator)||!('PushManager'in window)||!('Notification'in window)){
  pushView('暂不可用','请使用支持推送的系统浏览器，通过 Tailscale 的 HTTPS 地址访问。');return;
 }
 try{
  await navigator.serviceWorker.register('/sw.js',{scope:'/'});
  pushReg=await navigator.serviceWorker.ready;
  const sub=await pushReg.pushManager.getSubscription();
  if(Notification.permission==='denied'){
   pushView('权限关闭','请在系统和浏览器的网站设置中允许通知，再重新打开此页。',pushConfig.enabled?{off:'关闭推送'}:{});
  }else if(pushConfig.enabled&&sub&&Notification.permission==='granted'){
   pushView('已开启',pushConfig.error||'请先发送测试通知。收到后可以只用系统推送，不必常驻 ntfy。',{test:'发送测试通知',...(pushConfig.direct?{single:'已收到，仅保留系统推送'}:{}),off:'关闭推送'});
  }else{
   pushView('未开启',pushConfig.error||'使用浏览器的加密推送服务。电脑需保持运行。',{on:'开启手机推送'});
  }
 }catch{
  pushView('暂不可用','请检查 HTTPS 证书及网络，更新浏览器后重试。',{refresh:'重新检查'});
 }
}

function directView(link){
 const panel=$('#directPanel');
 if(!panel)return;
 panel.hidden=false;
 if(link)panel.open=true;
 $('#directActions').innerHTML=link?
  '<a class="primary" href="'+html(link)+'">打开 ntfy 订阅</a>'+
  '<button data-direct="test">测试私网通知</button><button data-direct="off">停用</button>':
  '<button data-direct="on">启用私网通知</button>';
 $('#directHint').textContent=link?'订阅链接仅供本机使用。请选择 JSON over HTTP 连接协议。':'';
}

function applicationKey(key){
 const str=key.replace(/-/g,'+').replace(/_/g,'/');
 return Uint8Array.from(atob(str+'='.repeat((4-str.length%4)%4)),c=>c.charCodeAt(0));
}

async function pushAction(action){
 if(pushBusy)return;
 if(action==='refresh')return setupPush();
 pushBusy=true;
 document.querySelectorAll('[data-push]').forEach(btn=>btn.disabled=true);
 let message='';
 try{
  if(action==='on'){
   // Request permission inside the tap handler, as required by iOS.
   const permission=await Notification.requestPermission();
   if(permission!=='granted')throw Error('需要允许系统通知才能开启推送');
   const key=applicationKey(pushConfig.publicKey);
   let sub=await pushReg.pushManager.getSubscription();
   if(sub&&sub.options.applicationServerKey&&String(new Uint8Array(sub.options.applicationServerKey))!==String(key)){
    await sub.unsubscribe();sub=null;
   }
   if(!sub)sub=await pushReg.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:key});
   await api('push',sub.toJSON());
   message='已开启，可发送测试通知';
  }else if(action==='single'){
   if(!confirm('确认已经收到系统推送？这会停用此手机的 ntfy 私网订阅。'))return;
   await api('direct/off',{});
   message='已停用 ntfy 订阅，可退出手机上的 ntfy';
  }else if(action==='off'){
   await api('push/off',{});
   const sub=await pushReg.pushManager.getSubscription();
   if(sub)await sub.unsubscribe();
   message='已关闭本机推送';
  }else if(action==='test'){
   await api('push/test',{});
   message='推送服务已接收，请查看手机通知栏';
  }
 }catch(e){
  message=e.name==='AbortError'||e.name==='NotAllowedError'?
   '无法订阅，请检查通知权限和浏览器推送服务的网络连接':e.message;
 }finally{
  pushBusy=false;
  await setupPush();
  if(message)toast(message);
 }
}
document.addEventListener('click',e=>{
 const btn=e.target.closest('[data-push]');
 if(btn)pushAction(btn.dataset.push);
 const direct=e.target.closest('[data-direct]');
 if(direct){
  direct.disabled=true;
  const action=direct.dataset.direct;
  api('direct/'+action,{}).then(result=>{
   directView(result.direct);
   if(action!=='test')setupPush();
   if(action==='test')toast('已写入私网通知队列，请查看 ntfy');
  }).catch(err=>{direct.disabled=false;toast(err.message)});
 }
});
