'use strict';
const dialog=document.querySelector('#workspace');
let createBusy=false, modalEpoch=0;
const memories=new Map();
const machineDrafts=new Map();
function notice(msg){
 if(dialog.open&&$('#notice'))$('#notice').textContent=msg;
 else toast(msg);
}
function modal(title,body){
 modalEpoch++;
 dialog.innerHTML='<div class="sheethead"><h2>'+html(title)+'</h2><button class="close" aria-label="关闭">×</button></div>'+
  '<div class="sheetbody">'+body+'<p id="notice" role="status"></p></div>';
 dialog.querySelector('.close').onclick=()=>{if(!createBusy)dialog.close()};
 if(!dialog.open)dialog.showModal();
 return modalEpoch;
}
dialog.addEventListener('cancel',e=>{if(createBusy)e.preventDefault()});
dialog.addEventListener('close',()=>{modalEpoch++;dialog.innerHTML=''});
function bytes(n){
 if(n<1024)return n+' B';
 return n<1048576?(n/1024).toFixed(1)+' KB':(n/1048576).toFixed(1)+' MB';
}
function attachments(files=[]){
 return files.filter(f=>/^[a-f0-9]{40}$/.test(f.id)).map(f=>{
  const url='/api/'+route('files/'+selected+'/'+f.id);
  let media='';
  if(f.kind==='image')media='<button class="art-image" data-img="'+url+'" data-name="'+html(f.name)+'"><img loading="lazy" alt="'+html(f.name)+'" src="'+url+'"></button>';
  if(f.kind==='video'||f.kind==='audio')media='<'+f.kind+' controls playsinline preload="none" src="'+url+'"></'+f.kind+'>';
  return '<section class="attachment">'+media+'<div><a href="'+url+'" target="_blank" rel="noopener noreferrer">'+
   html(f.name)+'</a><small>'+bytes(f.size)+'</small><a href="'+url+'?download=true" download>下载</a></div></section>';
 }).join('');
}
document.addEventListener('click',e=>{
 const button=e.target.closest('[data-img]');
 if(!button)return;
 modal(button.dataset.name,'<img class="fullImage" src="'+button.dataset.img+'" alt=""><div class="actions">'+
 '<a href="'+button.dataset.img+'" target="_blank" rel="noopener">查看原图</a><a href="'+button.dataset.img+'?download=true" download>下载原图</a></div>');
});
function toolLine(){
 const tools=selections.get(selected)||[];
 $('#chosenTools').textContent=tools.map(t=>t.label).join(' · ');
 $('#chooseTools').textContent=tools.length?'已选 '+tools.length+' 项':'技能与插件';
}
function selectedOptions(){
 return Array.from(dialog.querySelectorAll('[data-option]:checked')).map(n=>({id:n.value,label:n.dataset.option}));
}
let optionEpoch=0;
async function loadOptions(provider,scope,chosen=[]){
 const target=$('#options'),epoch=++optionEpoch;
 target.innerHTML='<p>正在读取项目工具…</p>';
 try{
  const items=await api('options?provider='+provider+'&'+scope);
  if(epoch!==optionEpoch||!target.isConnected)return;
  target.innerHTML=['skill','plugin'].map(kind=>{
   const matches=items.filter(i=>i.kind===kind);
   if(!matches.length)return '';
   return '<h3>'+(kind==='skill'?'技能':'插件')+'</h3><div class="tools">'+matches.map(i=>
    '<label><input type="checkbox" value="'+html(i.id)+'" data-option="'+html(i.label)+'" '+
    (chosen.some(m=>m.id===i.id)?'checked':'')+'><span>'+html(i.label)+'</span></label>').join('')+'</div>';
  }).join('')||'<p>项目中没有可用的技能或插件</p>';
  if(items.length)target.insertAdjacentHTML('beforeend','<p>'+(provider==='claude'?'Claude 以文字指令指定工具。':'空闲时直接引用工具，忙时随排队消息附上工具名称。')+' 仅用于本条消息。</p>');
 }catch(e){if(epoch===optionEpoch)target.innerHTML='<p class="error">'+html(e.message)+'</p>'}
}
document.querySelector('#chooseTools').onclick=()=>{
 const row=current();if(!row||submitting)return;
 modal('技能与插件','<p>'+html(machineLabel)+' · '+html(row.project)+'</p><div id="options"></div><div class="sheetbar"><button id="clear">清空</button><button id="apply" class="primary">应用到消息</button></div>');
 $('#clear').onclick=()=>{dialog.querySelectorAll('[data-option]').forEach(c=>c.checked=false)};
 $('#apply').onclick=()=>{
  if(selected!==row.id)return dialog.close();
  const selectedTools=selectedOptions();
  if(selectedTools.length>16)return notice('最多选择 16 项');
  selections.set(row.id,selectedTools);toolLine();dialog.close();
 };
 loadOptions(row.id.split('-')[0],'sid='+row.id,selections.get(row.id));
};

async function openCreate(root){
 endSpeech();
 if(!online||submitting||createBusy)return toast('请等待连接或消息投递完成');
 const epoch=modal('新建会话','<div id="newform"><p>正在加载 '+html(machineLabel)+' 的项目…</p></div>');
 try{
  const data=await api('projects');
  if(epoch!==modalEpoch)return;
  if(!data.projects.length)return $('#newform').innerHTML='<p>请在电脑控制台的「设备 → 项目目录」中添加文件夹。</p>';
  const last=memories.get(machineId)||{};
  const found=data.projects.find(p=>p.id===root)||data.projects.find(p=>p.id===last.project)||data.projects.find(p=>p.id===current()?.root)||data.projects[0];
  $('#newform').innerHTML='<div class="hostnote">'+html(machineLabel)+' · 后台运行</div>'+
   '<label class="field">项目文件夹<select id="project">'+data.projects.map(p=>
    '<option value="'+p.id+'" '+(p===found?'selected':'')+'>'+html(p.name)+' · '+html(p.path)+'</option>').join('')+'</select></label>'+
   '<p id="projectPath"></p><label class="field">Agent<select id="provider"><option value="codex">Codex</option>'+
   (data.claude?'<option value="claude">Claude Code</option>':'')+'</select></label>'+
   '<label class="field" for="first">第一条消息</label><div class="compose-controls" id="newControls">'+
   '<div class="compose-row"><button type="button" id="optionCount" aria-expanded="false">技能与插件</button></div>'+
   '<div id="options" hidden></div><div class="extras"></div>'+
   '<div class="input-row"><textarea id="first" rows="2" maxlength="4000" placeholder="希望 Agent 做什么？"></textarea>'+
   '<button type="button" id="startJob" class="sendbtn" aria-label="创建并发送">'+icon('send')+'</button></div>'+
   '<div class="tray"></div></div><p>发送后创建会话，使用本机账号和额度。</p>';
  $('#optionCount').onclick=()=>{
   $('#options').hidden=!$('#options').hidden;
   $('#optionCount').setAttribute('aria-expanded',String(!$('#options').hidden));
  };
  if(last.provider&&(!last.provider.startsWith('claude')||data.claude))$('#provider').value=last.provider;
  $('#first').value=found.id===last.project?last.text||'':'';
  let chosen=found.id===last.project?last.chosen||[]:[];
  function saveDraft(){
   const prev=memories.get(machineId)||{};
   memories.set(machineId,{...prev,text:$('#first').value,provider:$('#provider').value,project:$('#project').value,chosen});
  }
  function update(){
   $('#projectPath').textContent=data.projects.find(p=>p.id===$('#project').value).path;
   $('#optionCount').textContent=chosen.length?'工具 · '+chosen.length:'技能与插件';
   setupComposer($('#newControls'),newKey(),$('#provider').value,'project='+$('#project').value,$('#first'));
   loadOptions($('#provider').value,'project='+$('#project').value,chosen);
  }
  $('#project').onchange=$('#provider').onchange=()=>{chosen=[];saveDraft();update()};
  $('#first').oninput=saveDraft;
  $('#options').onchange=()=>{chosen=selectedOptions();saveDraft();$('#optionCount').textContent=chosen.length?'工具 · '+chosen.length:'技能与插件'};
  update();
  $('#startJob').onclick=async()=>{
   if(createBusy)return;
   saveDraft();
   if(voiceCapture||recording)return notice('请先结束听写');
   const draft=memories.get(machineId),{project,provider}=draft,text=draft.text.trim()||filePrompt(newKey());
   if(!text.trim())return notice('请输入第一条消息');
   if(chosen.length>16)return notice('最多选择 16 项');
   const tools=chosen.map(t=>t.id);
   const context=newKey();
   let settings;
   try{settings=chosenParams(context)}catch(e){return notice(e.message)}
   if(!settings)return;
   endSpeech();
   const signature=JSON.stringify([text,project,provider,tools,settings]);
   if(signature!==draft.signature){draft.key=crypto.randomUUID();draft.signature=signature}
   createBusy=true;
   dialog.querySelectorAll('input,button,select,textarea').forEach(el=>el.disabled=true);
   notice('正在后台创建会话…');
   try{
    let job=await api('start',{key:draft.key,text,provider,project,tools,...settings});
    for(let i=0;i<30&&!job.sid&&job.state==='starting';i++){
     await new Promise(r=>setTimeout(r,550));
     job=await api('start/'+draft.key);
    }
    if(job.state==='failed'){if(!job.sid)draft.signature='';return notice(job.info)}
    if(!job.sid)return notice('仍在创建。可关闭后检查会话列表，原样重试会查询同一请求。');
    resetMessage(context);
    memories.set(machineId,{project,provider});
    dialog.close();
    $('#query').value='';filter='全部';
    const d=await api('sessions');
    rows=d.rows;
    if(rows.some(r=>r.id===job.sid))select(job.sid);
    toast('已创建会话 · '+machineLabel);
   }catch(e){notice(e.message)}
   finally{
    createBusy=false;
    dialog.querySelectorAll('input,button,select,textarea').forEach(el=>el.disabled=false);
   }
  };
 }catch(e){notice(e.message)}
}
document.querySelector('#create').onclick=()=>openCreate();

function storeDrafts(){
 if(selected)drafts.set(selected,textarea.value);
 machineDrafts.set(machineId,[new Map(drafts),new Map(selections),new Map(requests)]);
}
function switchMachine(id,label){
 if(submitting||createBusy)return toast('请等待当前投递完成');
 endSpeech();storeDrafts();
 machineId=id;machineLabel=label;generation++;revision++;loading=false;
 [drafts,selections,requests].forEach((m,i)=>{
  m.clear();for(const [k,v] of machineDrafts.get(id)?.[i]||[])m.set(k,v);
 });
 selected='';pendingSession='';textarea.value='';rows=[];filter='全部';logs='';online=false;
 $('#query').value='';$('#warning').textContent='正在连接 '+label+'…';$('#machineName').textContent=label;
 $('#feed').innerHTML='';$('#receipt').textContent='';$('#topic').innerHTML='';$('#composer').hidden=true;
 dialog.close();history.replaceState(null,'','/');
 showTab('home');sync();
}
document.querySelector('#machine').onclick=()=>{
 if(!admin)showTab('phone');
};
async function hostSettings(){
 const box=$('#hostSettings');if(!box)return;
 box.innerHTML='<h2>我的电脑</h2><p>正在扫描已加入私网的电脑…</p>';
 try{
  const d=await api('hosts');
  if(!box.isConnected)return;
  const computers=[{id:'',host:d.primary,online:true},...d.saved];
  box.innerHTML='<h2>我的电脑</h2>'+computers.map(h=>
   '<div class="pc"><div><b>'+html(h.host.split('.')[0])+'</b><small>'+(h.id?(h.online?'私网在线':'私网离线'):'主电脑')+'</small></div>'+
   (h.id===machineId?'<span class="badge running">当前</span>':'<button data-switch="'+h.id+'">切换</button>')+
   (h.id?'<button data-remove="'+h.id+'">移除</button>':'')+'</div>').join('')+
   '<p>第二台电脑登录同一 Tailscale 网络并启动 Agent Pocket 后，使用它的 8 位配对码添加。推送设置针对主电脑。</p>'+
   (d.available.length?'<form id="linkHost"><select aria-label="选择电脑">'+d.available.map(h=>'<option value="'+html(h.host)+'">'+html(h.name)+(h.online?'':' · 离线')+'</option>').join('')+
     '</select><input required autocomplete="off" inputmode="numeric" maxlength="8" pattern="[0-9]{8}" placeholder="配对码"><button class="primary">配对</button></form>':'<p>尚未发现其他电脑</p>')+
   '<button id="refreshHosts">刷新电脑</button>'+
   (d.installer?'<p><a href="/api/installer" download>下载第二台电脑的 Windows 便携包</a></p>':'');
  box.querySelectorAll('[data-switch]').forEach(b=>b.onclick=()=>switchMachine(b.dataset.switch,computers.find(h=>h.id===b.dataset.switch).host.split('.')[0]));
  box.querySelectorAll('[data-remove]').forEach(b=>b.onclick=async()=>{
   if(!confirm('移除这台电脑的连接？'))return;
   try{
    const r=await api('hosts/'+b.dataset.remove+'/remove',{});
    if(!r.revoked)toast('本机已移除，请到目标电脑撤销「电脑中转」授权');
    if(machineId===b.dataset.remove)switchMachine('',d.primary);else hostSettings();
   }catch(e){toast(e.message)}
  });
  $('#refreshHosts').onclick=hostSettings;
  if($('#linkHost'))$('#linkHost').onsubmit=async e=>{
   e.preventDefault();const form=e.currentTarget;
   const host=form.querySelector('select').value;
   form.querySelector('button').disabled=true;
   try{
    const result=await api('hosts',{host,code:form.querySelector('input').value});
    switchMachine(result.id,host.split('.')[0]);
   }catch(err){toast(err.message)}finally{form.querySelector('button').disabled=false}
  };
 }catch(e){box.innerHTML='<h2>我的电脑</h2><p>'+html(e.message)+'</p><button data-action="devices">重试</button>'}
}
async function folderSettings(){
 const box=$('#hostSettings');
 try{
  const paths=await api('folders');
  if(!box.isConnected)return;
  box.innerHTML='<h2>项目目录</h2><p>Codex 登记的项目会自动显示。可在此添加其他文件夹，允许配对手机在其中启动任务。</p>'+
   paths.map((path,i)=>'<div class="pc"><small>'+html(path)+'</small><button data-folder="'+i+'">移除</button></div>').join('')+
   '<form id="addFolder"><input placeholder="粘贴本机项目的完整目录路径" required><button>添加</button></form>';
  const update=async(path,remove=false)=>{
   try{await api('folders',{path,remove});folderSettings()}catch(err){toast(err.message)}
  };
  $('#addFolder').onsubmit=e=>{e.preventDefault();update($('#addFolder input').value)};
  box.querySelectorAll('[data-folder]').forEach(b=>b.onclick=()=>update(paths[Number(b.dataset.folder)],true));
 }catch(e){box.textContent=e.message}
}

async function setupChecklist(){
 const parent=$('#hostSettings');
 const card=document.createElement('div');card.className='card setup';
 parent.before(card);
 try{
  const data=await api('setup');
  if(!card.isConnected)return;
  card.innerHTML='<div class="host-heading"><h2>系统检查</h2><small>v'+html(data.version)+'</small></div>'+
   [['codex','Codex CLI','https://developers.openai.com/codex/cli/'],['claude','Claude Code','https://code.claude.com/docs/en/setup'],['tailscale','Tailscale','https://tailscale.com/download/windows'],['speech','Paraformer','']].map(([key,name,link])=>
    '<div class="pc"><div>'+name+'</div>'+(data[key]?'<span class="badge running">可用</span>':link?'<a href="'+link+'" rel="noreferrer noopener" target="_blank">安装指南</a>':'<small>未安装或未检测到</small>')+'</div>').join('')+
    '<p>先在电脑上登录已安装的 Agent，再连接 Tailscale 并扫码配对。</p>';
 }catch(e){card.textContent=e.message}
}
