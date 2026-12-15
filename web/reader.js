'use strict';
const md=window.markdownit({html:false,breaks:true,linkify:true,typographer:false})
 .disable(['image']);
md.validateLink=url=>/^https?:\/\//i.test(url);
md.renderer.rules.link_open=(tokens,index,options,env,self)=>{
 tokens[index].attrSet('rel','noreferrer noopener');
 tokens[index].attrSet('target','_blank');
 return self.renderToken(tokens,index,options);
};
md.renderer.rules.fence=(tokens,i)=>{
 const token=tokens[i],lang=token.info.trim().split(/\s/)[0].slice(0,32);
 const code=token.content;
 let result=html(code);
 if(code.length<=12000&&lang&&window.hljs?.getLanguage(lang)){
  try{result=hljs.highlight(code,{language:lang,ignoreIllegals:true}).value}catch{}
 }
 return '<div class="code-block"><div><span>'+html(lang||'code')+'</span><button data-copy>复制代码</button></div><pre><code class="hljs">'+result+'</code></pre></div>';
};
function markdown(text){
 try{return md.render(text||'')}catch{return html(text)}
}
document.addEventListener('click',async e=>{
 const button=e.target.closest('[data-copy]');
 if(!button)return;
 const code=button.closest('.code-block').querySelector('code');
 try{await navigator.clipboard.writeText(code.textContent);toast('代码已复制')}
 catch{
  const range=document.createRange();range.selectNodeContents(code);
  const selection=window.getSelection();selection.removeAllRanges();selection.addRange(range);
  toast('已选中，请手动复制');
 }
});
let transport=null,liveKey='',liveText='',liveTask=null;
function disconnectLive(){
 transport?.close();transport=null;liveKey='';liveText='';liveTask=null;
 document.getElementById('streaming')?.remove();
 document.getElementById('taskBar').replaceChildren();
}
function liveFeed(){
 const feed=$('#feed');
 if(!liveKey||!liveText)return;
 const bottom=feed.scrollHeight-feed.scrollTop-feed.clientHeight<100;
 let node=$('#streaming');
 if(!node){
  node=document.createElement('div');node.id='streaming';node.className='message agent';
  node.innerHTML='<div class="who"><i class="signal"></i>正在回复</div><div class="bubble"></div>';
  feed.append(node);
 }
 node.lastElementChild.textContent=liveText;
 if(bottom)feed.scrollTop=feed.scrollHeight;
}
function taskBar(task){
 const bar=$('#taskBar');
 if(!task){bar.replaceChildren();return}
 const labels={running:'运行中',paused:'已暂停',pausing:'正在暂停',resuming:'正在继续',stopping:'正在停止'};
 const btn=(name,title)=>'<button data-task="'+name+'">'+title+'</button>';
 const body='<span><i class="signal"></i>'+labels[task.state]+'</span>'+
  (task.state==='running'?btn('pause','暂停'):task.state==='paused'?btn('resume','继续'):'')+
  (['running','paused','pausing'].includes(task.state)?btn('stop','停止'):'');
 if(bar.innerHTML!==body)bar.innerHTML=body;
}
function connectLive(row){
 const key=row?.task?contextKey(row.id)+'/'+row.task.job:'';
 if(!key||tab!=='home'||document.hidden||!authenticated){disconnectLive();return}
 if(key===liveKey)return;
 disconnectLive();liveKey=key;liveTask=row.task;taskBar(row.task);
 const source=transport=new EventSource('/api/'+route('live/'+row.id));
 source.onmessage=e=>{
  if(source!==transport)return;
  const task=JSON.parse(e.data);
  if(!task||task.job!==row.task.job){disconnectLive();setTimeout(sync,350);return}
  liveTask=task;taskBar(task);
  if(task.text!==liveText){
   liveText=task.text;
   if(!liveText)$('#streaming')?.remove();else liveFeed();
  }
 };
 source.onerror=()=>{if(source===transport)disconnectLive()};
}
document.addEventListener('click',async e=>{
 const button=e.target.closest('[data-task]');
 if(!button||!liveTask)return;
 const action=button.dataset.task;
 if(action==='stop'&&!confirm('停止本轮执行？已完成的文件修改将保留。'))return;
 button.disabled=true;
 try{
  const result=await api('task/'+selected+'/'+action,{job:liveTask.job});
  if(button.isConnected)taskBar(result);
 }catch(err){toast(err.message)}finally{button.disabled=false}
});
document.addEventListener('visibilitychange',()=>{if(document.hidden)disconnectLive()});
