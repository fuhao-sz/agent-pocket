'use strict';
// Only the authenticated desktop renders this panel. No network checks on page load.
async function setupChecklist(){
 const card=document.createElement('section');
 card.className='card setup';
 $('#hostSettings').before(card);
 const t=(zh,en)=>english?en:zh;
 const labels={codex:'Codex CLI',claude:'Claude Code',tailscale:'Tailscale',speech:'Paraformer',
  app:'Agent Pocket',android:'Tailscale · Android',ntfy:'ntfy · Android',ios:'Tailscale · iPhone'};
 const links={codex:'https://developers.openai.com/codex/cli/',claude:'https://code.claude.com/docs/en/setup',
  tailscale:'https://tailscale.com/download/windows',android:'https://pkgs.tailscale.com/stable/#android',
  ios:'https://tailscale.com/download/ios',ntfy:'https://github.com/binwiederhier/ntfy-android/releases/latest',
  app:'https://github.com/fuhao-sz/agent-pocket/releases/latest',
  speech:'https://www.modelscope.cn/models/crazyant/speech_paraformer_asr_nat-zh-cn-16k-common-vocab8358-onnx/summary'};
 const link=(k,text)=>'<a href="'+links[k]+'" target="_blank" rel="noopener noreferrer">'+text+'</a>';
 const btn=(k,text,primary=false)=>'<button data-install="'+k+'"'+(primary?' class="primary"':'')+'>'+text+'</button>';
 const newer=(v,w)=>v&&w&&v.localeCompare(w,'en',{numeric:true})>0;
 let data,job,mobile='android',expanded=false;
 const mobilePanel=()=>{
  const el=card.querySelector('.getphone');
  if(!el)return;
  const k=mobile,ver=job.updates[k],ready=job.apks.includes(k);
  el.innerHTML='<div class="platforms">'+['android','ios','ntfy'].map(id=>
   '<button data-platform="'+id+'" aria-pressed="'+(k===id)+'">'+({android:t('安卓','Android'),ios:'iPhone',ntfy:t('ntfy 备用通知','ntfy alerts')})[id]+'</button>').join('')+'</div>'+
   '<div class="phone-code"><img width="146" height="146" src="/api/components/qr/'+k+'?v='+(ver||'site')+'" alt="'+labels[k]+'">'+
   '<div><b>'+labels[k]+(ver?' · '+html(ver):'')+'</b><p>'+
   (k==='ntfy'?t('仅安卓收不到系统推送时使用。','Only needed if Android push fails.'):t('扫码安装后，手机和电脑登录同一 Tailscale 私网。','Scan to install, then join the same Tailscale network as the PC.'))+
   ' '+link(k,t('官方下载','Official site'))+'</p>'+
   (k==='ios'?'':btn(k,ready?t('重新准备 APK','Refresh APK'):t('用电脑下载 APK','Get APK on PC'))+
   '<small>'+t('同一 Wi-Fi 下用「仅局域网」配对，手机在「设备 → 我的电脑」下载。','Pair over LAN only on trusted Wi-Fi. Download in Devices → Computers.')+'</small>')+'</div></div>';
  el.querySelectorAll('[data-install]').forEach(b=>b.disabled=job.busy);
 };
 const row=(k,desc,current='')=>{
  const v=job.updates[k],update=newer(v,current),present=k==='app'||data[k];
  let action='';
  if(k==='app')action=link(k,update?t('下载新版','Get update'):t('发布页','Releases'));
  else if(k==='speech'&&data.customSpeech)action='<small>'+t('自定义路径','Custom path')+'</small>';
  else if(k==='codex'||k==='claude'){
   action=link(k,t('指南','Guide'))+(data.winget?btn(k,present?t('检查升级','Upgrade'):t('安装','Install')):'');
  }else if(!present||update||(k==='speech'&&v&&!current)){
   action=btn(k,present?t('更新','Update'):t('安装','Install'));
  }
  return '<div class="pc"><div><b>'+labels[k]+'</b><small>'+desc+'</small></div>'+
   '<span class="setup-tag'+(present?' ok':'')+'">'+(present?html(current)||t('已检测到','Detected'):t('未检测到','Missing'))+
   (v&&(update||!present)?' → '+html(v):'')+'</span>'+action+'</div>';
 };
 function draw(){
  if(!card.isConnected)return;
  const missing=!data.tailscale||(!data.speech&&!data.customSpeech);
  card.innerHTML='<div class="host-heading"><h2>'+t('安装助手','Setup assistant')+'</h2><small>v'+html(data.version)+(data.offline?' · Full':' · Lite')+'</small></div>'+
   '<p>'+t('先登录下方任一 Agent。外出连接需要 Tailscale，中文离线听写按需安装。','Sign in to either agent. Tailscale enables mobile data access. Offline Chinese dictation is optional.')+'</p>'+
   row('codex',t('与 Claude Code 任选其一','Choose either agent'))+
   row('claude',t('可选','Optional'))+
   row('tailscale',!data.tailscale?t('手机远程访问','Remote access'):data.tsOnline?t('私网在线','Connected'):t('请打开 Tailscale 登录并连接','Open Tailscale and sign in'),data.tsVersion)+
   row('speech',t('本地中文听写 · 可选','Offline Chinese · Optional'),data.speechVersion)+
   row('app',t('电脑服务','PC service'),data.version)+
   '<div class="actions">'+(missing?btn('recommended',t('一键安装推荐组件','Install recommended'),true):'')+
   btn('check',t('检查更新','Check updates'))+'<button data-refresh-setup>'+t('重新检测','Rescan')+'</button>'+
   '<button data-skip>'+t('稍后配置','Set up later')+'</button></div>'+
   '<div class="setup-status" role="status"></div>'+
   '<details class="phone-help" '+(expanded?'open':'')+'><summary>'+t('手机安装助手 · 扫码下载','Phone setup · Scan to download')+'</summary><div class="getphone"></div></details>'+
   '<p>'+t('手机连接好 Tailscale 后，点击下方「开启远程访问」。用手机扫配对二维码，添加到主屏幕后输入 8 位码。','Once connected to Tailscale, enable remote access below. Scan the pairing QR, add to your home screen and enter the eight-digit code.')+'</p>'+
   '<button class="primary" data-pair-now>'+t('前往连接手机','Go to pairing')+'</button>';
  card.querySelector('details').ontoggle=e=>{expanded=e.target.open;if(expanded)mobilePanel()};
  if(expanded)mobilePanel();
  renderStatus();
 }
 function renderStatus(){
  const el=card.querySelector('.setup-status');
  if(!el||!card.isConnected)return;
  const j=job,name=labels[j.component]||'';
  card.querySelectorAll('[data-install],[data-refresh-setup]').forEach(b=>b.disabled=j.busy);
  let msg='';
  if(j.busy){
   const phases={prepare:t('正在准备','Preparing'),download:t('正在下载','Downloading'),verify:t('正在校验','Verifying'),
    check:t('正在查询官方版本','Checking official releases'),installer:t('请在 Windows 安装窗口中确认','Complete the Windows installer'),
    unpack:t('正在解压并测试听写','Extracting and testing speech'),retry:t('正在重试','Retrying')};
   msg=name+' '+phases[j.phase]+(j.attempt>1?' ('+j.attempt+'/3)':'');
   if(j.phase==='download')msg+=' · '+(j.received/1048576).toFixed(1)+(j.total?' / '+Math.ceil(j.total/1048576):'')+' MB';
   msg+='<progress '+(j.total&&j.phase==='download'?'value="'+j.received+'" max="'+j.total+'"':'')+'></progress>';
  }else if(j.phase==='failed'){
   msg=j.failed.map(k=>labels[k]||k).join(', ')+t(' 未完成。请检查网络、磁盘空间或安装窗口。',' did not finish. Check the connection, disk space or installer.')+
    j.failed.map(k=>btn(k,t('重试 ','Retry ')+(labels[k]||k))+(links[k]?' '+link(k,t('官网','Official site')):'')).join(' ');
  }else if(j.phase==='done'){
   if(j.action==='check')msg=t('查询完成。可用新版显示在对应组件旁，手机端见扫码下载。','Check complete. Updates appear beside components. See phone setup for mobile versions.');
   else if(j.action==='android'||j.action==='ntfy')msg=t('APK 已校验，可从已配对手机的「设备 → 我的电脑」下载。','Verified APK ready in Devices → Computers on paired phones.');
   else msg=j.reboot?t('安装完成，请重启 Windows。','Installed. Restart Windows.'):t('操作完成。新装的程序请先登录，未检测到时重启 Agent Pocket。','Done. Sign in to newly installed apps. Restart Agent Pocket if needed.');
  }
  if(j.failedChecks.length)msg+='<p>'+t('无法检查以下组件，请稍后重试。','Check unavailable. Try again later. ')+j.failedChecks.map(k=>labels[k]).join(', ')+'</p>';
  el.innerHTML=msg;
 }
 async function refresh(){
  try{
   [data,job]=await Promise.all([api('setup'),api('components')]);
   draw();
   if(job.busy)setTimeout(poll,800);
  }catch(e){if(card.isConnected)card.textContent=e.message}
 }
 async function poll(){
  if(!card.isConnected)return;
  try{
   job=await api('components');
   if(!job.busy)return refresh();
   renderStatus();
   setTimeout(poll,800);
  }catch(e){toast(e.message);setTimeout(poll,3000)}
 }
 card.onclick=async e=>{
  const b=e.target.closest('button');if(!b)return;
  if(b.hasAttribute('data-skip')){localStorage.setItem('setupSkipped','1');showTab('home');return}
  if(b.hasAttribute('data-pair-now')){(document.querySelector('.paircard')||document.querySelector('[data-mode=remote]')).scrollIntoView({block:'center'});return}
  if(b.hasAttribute('data-refresh-setup'))return refresh();
  if(b.dataset.platform){mobile=b.dataset.platform;mobilePanel();return}
  const action=b.dataset.install;
  if(!action||job.busy)return;
  const names=action==='recommended'?[!data.tailscale&&'Tailscale',!data.speech&&!data.customSpeech&&'Paraformer'].filter(Boolean):[labels[action]];
  if(action!=='check'){
   const prompt=names.join(' + ')+ '\n'+(action==='android'||action==='ntfy'?
    t('从官方源下载或使用本地包，校验后允许已配对的手机获取 APK。','Download or reuse a verified APK and share it with paired phones.'):
    action==='codex'||action==='claude'?t('使用 WinGet 安装或升级，请在 Windows 窗口中确认。','Use WinGet to install or upgrade. Confirm in the Windows window.'):
    t('使用本地离线包或联网获取组件。','Use offline files or download components.')+
    (names.includes('Tailscale')?t('Tailscale 将更改 Windows 网络服务，可能短暂断开连接。请确认安装窗口并自行登录。','Tailscale changes Windows networking and may interrupt connections. Confirm the installer and sign in.'):'')+
    (names.includes('Paraformer')?t('听写模型约 78 MB，校验后自动启用。','The 78 MB speech model activates after verification.'):''));
   if(!confirm(prompt))return;
  }
  job.busy=true;job.phase='prepare';renderStatus();
  try{job=await api('components',{action});await poll()}catch(err){toast(err.message);await refresh()}
 };
 await refresh();
}
