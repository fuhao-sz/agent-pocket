'use strict';
let overviewId=0;
function duration(seconds){
 if(seconds==null)return '—';
 const m=Math.floor(seconds/60);
 return m>=60?Math.floor(m/60)+'h '+m%60+'m':m?m+'m '+seconds%60+'s':seconds+'s';
}
function elapsed(row){
 const running=row.status==='running'&&row.start?Math.max(0,Math.floor(Date.now()/1000)-row.start):0;
 return row.seconds!=null||running?(row.seconds||0)+running:null;
}
function usageLabel(row){
 return [row.tokens!=null?(row.partial?'≈ ':'')+Number(row.tokens).toLocaleString()+' tokens':'',elapsed(row)!=null?duration(elapsed(row)):''].filter(Boolean).join(' · ');
}
async function hostRead(id,path){
 const response=await fetch('/api/'+(id?'remote/'+id+'/':'')+path,{signal:AbortSignal.timeout(12000),cache:'no-store'});
 if(response.status===401)lock();
 if(!response.ok)throw Error('无法读取电脑状态');
 return translateResponse(await response.json());
}
function limitsMarkup(data){
 if(!data.windows?.length)return '暂无额度数据';
 return data.windows.map(w=>{
  const hours=(w.windowDurationMins||0)/60;
  return (hours?hours+'h · ':'')+w.usedPercent+'% 已用'+(w.resetsAt?' · '+new Date(w.resetsAt*1000).toLocaleString()+' 重置':'');
 }).join(' / ')+(data.updated?' · '+when(data.updated):'');
}
function hostCard(host,data,quota){
 const sessions=data.rows;
 const active=sessions.filter(r=>r.status==='running'||r.status==='waiting'||r.queue);
 const tokens=sessions.filter(r=>r.tokens!=null);
 const times=sessions.filter(r=>elapsed(r)!=null);
 const display=active.length?active:sessions.slice(0,2);
 const sum=(list,get)=>list.reduce((a,r)=>a+get(r),0);
 return '<div class="host-heading"><h2>'+html(data.machine||host.host)+'</h2><span class="badge running">在线</span></div>'+
  '<div class="total-grid">'+[['运行中',sessions.filter(r=>r.status==='running').length],['待处理',sessions.filter(r=>r.status==='waiting'||r.queue).length],['今日完成',sessions.filter(r=>matches(r,'today')).length]].map(([k,n])=>'<div><b>'+n+'</b>'+k+'</div>').join('')+'</div>'+
  '<div class="usage-total"><b>'+(tokens.length?sum(tokens,r=>r.tokens).toLocaleString():'—')+' tokens</b><span>'+(times.length?duration(sum(times,elapsed)):'—')+'</span></div>'+
  '<small>'+tokens.length+' / '+sessions.length+' 个会话有用量记录</small>'+
  '<div class="quota"><span>'+html(limitsMarkup(quota))+'</span><button data-quota>查询 Codex 额度</button></div>'+
  '<h3>'+(active.length?'当前任务':'最近会话')+'</h3>'+
  display.map(r=>'<button class="task-row" data-open-session="'+html(r.id)+'">'+agent(r)+'<div><strong>'+html(r.title)+'</strong><small>'+html(r.project)+' · '+html(r.model||r.agent)+'</small></div>'+badge(r)+'</button>').join('')+
  '<button data-open-host>查看全部会话</button>';
}
async function overview(refresh=false){
 const epoch=++overviewId,page=$('#page');
 if(!refresh)page.innerHTML='<h1>多机总览</h1><p>正在同步已配对的电脑…</p>';
 try{
  const d=admin?{primary:machineLabel,saved:[]}:await api('hosts');
  const hosts=[{id:'',host:d.primary},...d.saved.filter(h=>/^[a-f0-9]{20}$/.test(h.id))];
  if(tab!=='overview'||epoch!==overviewId)return;
  const signature=hosts.map(h=>h.id).join(',')+'-hosts';
  if(!refresh||page.firstElementChild?.dataset.hosts!==signature){
   page.innerHTML='<div class="host-heading" data-hosts="'+signature+'"><h1>多机总览</h1><button id="reloadFleet">刷新</button></div>'+
    '<p>按电脑汇总可见会话累计用量和运行时间。长会话可能只包含部分 Claude 记录，分支可能包含共享历史。无记录显示 —。</p>'+
    hosts.map(h=>'<section class="card host-card" id="host-'+h.id+'"><h2>'+html(h.host.split('.')[0])+'</h2><p>正在连接…</p></section>').join('')+
    '<p>'+(admin?'多台电脑配对后，请从手机查看汇总。':'额度由各电脑上的 Codex 返回，可能因账号类型而不可用。')+'</p>';
   $('#reloadFleet').onclick=()=>overview();
  }
  await Promise.all(hosts.map(async host=>{
   const card=$('#host-'+host.id);
   try{
    const [data,quota]=await Promise.all([hostRead(host.id,'sessions'),hostRead(host.id,'quota').catch(()=>({}))]);
    if(!card.isConnected||epoch!==overviewId)return;
    const body=hostCard(host,data,quota);
    if(card.dataset.busy||card.innerHTML===body)return;
    card.innerHTML=body;
    const jump=sid=>{
     if(host.id!==machineId){
      switchMachine(host.id,data.machine);
      if(machineId===host.id)pendingSession=sid;
     }else{
      rows=data.rows;showTab('home');
      if(sid)select(sid);
     }
    };
    card.querySelectorAll('[data-open-session]').forEach(b=>b.onclick=()=>jump(b.dataset.openSession));
    card.querySelector('[data-open-host]').onclick=()=>jump('');
    card.querySelector('[data-quota]').onclick=async e=>{
     const button=e.currentTarget;
     card.dataset.busy='1';button.disabled=true;
     const text=card.querySelector('.quota span');
     text.textContent='正在查询…';
     try{text.textContent=limitsMarkup(await hostRead(host.id,'quota?refresh=true'))}
     catch{text.textContent='暂无额度数据'}
     finally{button.disabled=false;delete card.dataset.busy}
    };
   }catch{
    if(epoch===overviewId&&card.isConnected)card.innerHTML='<div class="host-heading"><h2>'+html(host.host.split('.')[0])+'</h2><span class="badge failed">离线或未授权</span></div><p>请检查该电脑上的服务和 Tailscale 连接。</p>';
   }
  }));
 }catch(e){if(tab==='overview'&&epoch===overviewId)page.textContent=e.message}
}
setInterval(()=>{if(!document.hidden&&authenticated&&tab==='overview')overview(true)},15000);
