'use strict';
const composing=new Map();
const modes={default:'普通',goal:'目标 Goal',plan:'计划 Plan'};
const efforts={none:'关闭',minimal:'极低',low:'低',medium:'中',high:'高',xhigh:'超高',max:'最大',ultra:'极致',persistent:'持续'};
const contextKey=(id=selected)=>machineId+'/'+id;
const newKey=()=>contextKey('new/'+$('#provider').value+'/'+$('#project').value);
function preferences(key){
 if(!composing.has(key))composing.set(key,{mode:'default',effort:'',model:'',items:[]});
 return composing.get(key);
}
function resetMessage(key){
 const prefs=preferences(key);
 prefs.items.forEach(item=>{if(item.preview)URL.revokeObjectURL(item.preview)});
 composing.delete(key);
}
function filePrompt(key){
 const prefs=composing.get(key);
 if(!prefs?.items.length||prefs.mode==='goal'||prefs.items.some(i=>!i.id))return '';
 return '请查看所附文件，概述内容。';
}
function chosenParams(key){
 const prefs=preferences(key);
 if(!prefs.ready&&(prefs.mode!=='default'||prefs.model||prefs.effort||prefs.items.length))throw Error('请等待设置加载完成，或更新目标电脑服务');
 if(prefs.items.some(i=>!i.id))throw Error('请等待附件上传完成，或移除失败的附件');
 if(prefs.mode==='goal'&&!confirm('用这条消息设定 Goal？Codex 将持续执行并使用额度，直到目标完成、受阻或暂停。已有暂停目标会被替换。'))return null;
 return {mode:prefs.mode,model:prefs.model,effort:prefs.effort,files:prefs.items.map(i=>i.id)};
}
let recording=null;
function endSpeech(){
 cancelVoice();
 if(!recording)return;
 const {engine,button}=recording;
 recording=null;
 button.classList.remove('listening');
 button.setAttribute('aria-label','语音转文字');
 try{engine.abort()}catch{}
}
function dictate(button,input,hint){
 if(recording?.button===button){recording.engine.stop();return}
 endSpeech();
 const Speech=window.SpeechRecognition||window.webkitSpeechRecognition;
 if(!Speech){
  input.focus();hint.textContent='此浏览器不支持网页听写，请点系统键盘的麦克风输入。';return;
 }
 if(!sessionStorage.getItem('speechNotice')){
  if(!confirm('使用浏览器中文听写？音频可能由系统或浏览器的在线服务处理。识别结果只写入草稿。'))return;
  sessionStorage.setItem('speechNotice','1');
 }
 const engine=new Speech();
 engine.lang='zh-CN';engine.interimResults=true;engine.continuous=false;
 recording={engine,button};
 button.classList.add('listening');
 button.setAttribute('aria-label','停止听写');
 hint.textContent='正在听写，再点麦克风停止…';
 let failed=false,done=false;
 engine.onresult=event=>{
  if(recording?.engine!==engine||!input.isConnected)return;
  let interim='';
  for(let i=event.resultIndex;i<event.results.length;i++){
   const result=event.results[i],text=result[0].transcript;
   if(result.isFinal){
    const start=input.selectionStart,end=input.selectionEnd;
    if(input.value.length+text.length-(end-start)>input.maxLength){failed=true;hint.textContent='草稿过长，请先缩短内容';return}
    input.setRangeText(text,start,end,'end');input.dispatchEvent(new Event('input'));done=true;
   }else interim+=text;
  }
  hint.textContent=interim||'听写已加入草稿，请核对后发送';
 };
 engine.onerror=e=>{
  if(recording?.engine!==engine)return;
  failed=true;
  hint.textContent=({'not-allowed':'麦克风或语音识别权限未开启','no-speech':'没有听到声音',network:'听写服务连接失败'})[e.error]||'听写不可用';
  hint.textContent+='，也可用系统键盘的麦克风。';
 };
 engine.onend=()=>{
  if(recording?.engine!==engine)return;
  if(!failed)hint.textContent=done?'听写已加入草稿，请核对后发送':'未识别到内容，请重试或使用键盘听写';
  endSpeech();
 };
 try{engine.start()}catch{endSpeech();hint.textContent='无法开始听写，请使用系统键盘麦克风。'}
}
function renderFiles(box,prefs){
 const list=box.querySelector('.file-list');
 list.innerHTML=prefs.items.map((item,i)=>'<div class="file-pill">'+
  (item.preview?'<img src="'+html(item.preview)+'" alt="">':icon('document'))+
  '<div><strong>'+html(item.name)+'</strong><small class="'+(item.error?'error':'')+'">'+html(item.error||(!item.id?'上传中…':bytes(item.size)))+'</small></div>'+
  '<button type="button" aria-label="移除附件" data-drop="'+i+'">×</button></div>').join('');
 list.querySelectorAll('[data-drop]').forEach(btn=>btn.onclick=()=>{
  const item=prefs.items.splice(Number(btn.dataset.drop),1)[0];
  item.abort?.abort();
  if(item.preview)URL.revokeObjectURL(item.preview);
  renderFiles(box,prefs);enable();
 });
}
async function addFiles(box,key,files){
 const prefs=preferences(key),hint=box.querySelector('.input-hint');
 if(files.length+prefs.items.length>6){hint.textContent='每条消息最多 6 个附件';return}
 const routeName=route('uploads');
 for(const file of files){
  if(!file.size||file.size>25*1024*1024){hint.textContent='请选择非空且不超过 25 MB 的文件';continue}
  const item={name:file.name,abort:new AbortController()};
  if(/^image\/(png|jpeg|gif|webp)$/.test(file.type))item.preview=URL.createObjectURL(file);
  prefs.items.push(item);
  renderFiles(box,prefs);
  const timer=setTimeout(()=>item.abort.abort(),180000);
  fetch('/api/'+routeName+'?'+new URLSearchParams({name:file.name}),{
    method:'POST',headers:{'X-Pocket':'1','Content-Type':'application/octet-stream'},body:file,signal:item.abort.signal
  }).then(async resp=>{
   if(resp.status===401)lock();
   const data=await resp.json().catch(()=>({}));
   if(!resp.ok||!data.id)throw Error(typeof data.detail==='string'?systemText(data.detail):'上传失败，请重新选择');
   Object.assign(item,data);
  }).catch(err=>item.error=err.name==='AbortError'?'上传超时':err.message)
   .finally(()=>{
    clearTimeout(timer);enable();
    for(const active of document.querySelectorAll('.compose-controls'))if(active.dataset.key===key)renderFiles(active,prefs);
   });
 }
}
function setupComposer(box,key,provider,scope,input){
 if(box.dataset.key===key)return;
 endSpeech();
 box.dataset.key=key;
 const prefs=preferences(key);
 const settings=box.querySelector('.compose-row'),line=input.parentElement,tray=box.querySelector('.tray');
 settings.querySelectorAll('select').forEach(el=>el.remove());
 settings.insertAdjacentHTML('beforeend','<select class="mode" aria-label="工作模式"></select>'+
  '<select class="effort" aria-label="推理强度"><option value="">推理强度</option></select>');
 box.querySelector('.extras').innerHTML='<div class="model-row"><select aria-label="选择模型" class="model"><option value="">跟随会话模型</option></select><span class="usage-note"></span></div><div class="file-list"></div><div class="mode-hint"></div><div class="input-hint" role="status"></div>';
 line.querySelectorAll('.pick,.voice').forEach(el=>el.remove());
 line.classList.add('input-row');
 input.insertAdjacentHTML('beforebegin','<button type="button" class="pick" aria-label="添加图片或文件" aria-expanded="false">'+icon('plus')+'</button>');
 input.insertAdjacentHTML('afterend','<button type="button" class="voice" aria-label="语音转文字" title="中文听写">'+icon('mic')+'</button>');
 tray.hidden=true;
 tray.innerHTML='<div class="tray-items">'+
  [['photo','图片','accept="image/*" multiple'],['camera','拍照','accept="image/*" capture="environment"'],['document','文件','multiple']].map(([id,title,attrs])=>
   '<button type="button" data-pick="'+id+'"><span>'+icon(id)+'</span>'+title+'</button><input type="file" hidden data-file="'+id+'" '+attrs+'>').join('')+
   '</div><small>最多 6 个，每个 25 MB。选中后上传至当前电脑，保留 7 天。</small>';
 const mode=box.querySelector('.mode'),effort=box.querySelector('.effort'),model=box.querySelector('.model');
 const hint=box.querySelector('.input-hint');
 function note(){
  box.querySelector('.mode-hint').textContent=prefs.mode==='goal'?'持续执行到目标完成或暂停，最长连续运行 6 小时。':prefs.mode==='plan'?'先分析并给出计划，需要互动确认时请回电脑处理。':'';
 }
 function setModes(names){
  mode.innerHTML=names.filter(n=>Object.hasOwn(modes,n)).map(n=>'<option value="'+n+'">'+modes[n]+'</option>').join('');
  mode.value=prefs.mode;
 }
 setModes(provider==='codex'?['default','plan','goal']:['default','plan']);
 mode.onchange=()=>{prefs.mode=mode.value;note();enable()};
 effort.onchange=()=>prefs.effort=effort.value;
 const plus=line.querySelector('.pick'),mic=line.querySelector('.voice');
 function expand(show){
  tray.hidden=!show;plus.setAttribute('aria-expanded',String(show));
  if(show)requestAnimationFrame(()=>tray.scrollIntoView({block:'nearest'}));
 }
 plus.onclick=()=>{endSpeech();expand(tray.hidden)};
 input.onfocus=()=>expand(false);
 for(const btn of tray.querySelectorAll('[data-pick]')){
  const picker=btn.nextElementSibling;
  btn.onclick=()=>picker.click();
  picker.onchange=()=>{
   if(!btn.isConnected||box.dataset.key!==key)return;
   expand(false);hint.textContent='';addFiles(box,key,Array.from(picker.files));picker.value='';
  };
 }
 mic.onclick=()=>{expand(false);startVoice(mic,input,hint)};
 renderFiles(box,prefs);note();
 if(prefs.effort)effort.add(new Option(efforts[prefs.effort],prefs.effort,true,true));
 api('controls?provider='+provider+'&'+scope).then(data=>{
  if(!mode.isConnected||box.dataset.key!==key)return;
  prefs.ready=true;
  setModes(data.modes);
  const choices=data.models||{};
  model.replaceChildren(new Option('默认 · '+(data.model||provider),''));
  for(const name of Object.keys(choices))model.add(new Option(name,name));
  if(prefs.model&&!Object.hasOwn(choices,prefs.model))prefs.model='';
  model.value=prefs.model;
  function setEffort(){
   const list=choices[prefs.model]||data.efforts;
   const label=!prefs.model&&efforts[data.effort];
  effort.innerHTML='<option value="">推理'+(label?' · '+label:'强度')+'</option>'+
   list.filter(v=>Object.hasOwn(efforts,v)).map(v=>'<option value="'+v+'">'+efforts[v]+' · '+v+'</option>').join('');
  effort.title=(data.model||provider)+' · 跟随默认或选择推理强度';
  if(!list.includes(prefs.effort))prefs.effort='';
  effort.value=prefs.effort;
  }
  setEffort();model.onchange=()=>{prefs.model=model.value;prefs.effort='';setEffort()};
 }).catch(()=>{if(mode.isConnected)hint.textContent='推理档位读取失败，请检查电脑服务版本。'});
}
function refreshComposer(row){
 const box=$('#replyControls');
 setupComposer(box,contextKey(row.id),row.id.split('-')[0],'sid='+row.id,textarea);
 box.querySelector('.usage-note').textContent=usageLabel(row);
 const banner=$('#goalState');
 const label={active:'执行中',complete:'已完成',paused:'已暂停',blocked:'需处理',usageLimited:'用量受限',budgetLimited:'达到预算'}[row.goal];
 banner.innerHTML=label&&!row.task?'Goal · '+label+(row.canPause?'<button type="button">暂停目标</button>':''):'';
 if(banner.querySelector('button'))banner.querySelector('button').onclick=async()=>{
  try{await api('goals/'+row.id+'/pause',{});toast('已请求暂停，当前一轮可能仍会继续完成')}catch(e){toast(e.message)}
 };
}
document.addEventListener('visibilitychange',()=>{if(document.hidden)endSpeech()});
document.querySelector('#workspace').addEventListener('close',endSpeech);
