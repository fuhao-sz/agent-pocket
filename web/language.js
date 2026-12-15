'use strict';
const english=document.documentElement.lang==='en';
let strings={};
const translations=english?fetch('/web/messages.en.json').then(r=>r.json()).then(d=>strings=d):Promise.resolve();
function systemText(msg){
 if(!english||typeof msg!=='string')return msg;
 if(strings[msg])return strings[msg];
 return msg.replace(/[\u3400-\u9fff]+(?:[ ·，（）][\u3400-\u9fff]+)*/g,s=>strings[s]||s);
}
function translateResponse(data){
 if(!english||!data)return data;
 for(const row of data.rows||[]){
  if(row.group==='default')row.project=systemText(row.project);
 }
 for(const r of data.receipts||[])r.info=systemText(r.info);
 for(const e of data.events||[])if(e.role==='tool')e.text=systemText(e.text);
 for(const d of data.devices||[])d.label=systemText(d.label);
 if(data.errors)data.errors=data.errors.map(systemText);
 for(const attr of ['info','detail','error'])if(data[attr])data[attr]=systemText(data[attr]);
 return data;
}
document.addEventListener('click',e=>{
 if(!e.target.closest('[data-language]'))return;
 const dirty=document.querySelector('textarea')?.value||drafts.size&&Array.from(drafts.values()).some(Boolean)||
   Array.from(composing.values()).some(p=>p.items.length)||Array.from(memories.values()).some(d=>d.text);
 if(dirty&&!confirm(english?'Switching languages reloads this page and clears unsent drafts. Continue?':'切换语言会重新加载页面并清空未发送的草稿，继续吗？'))return;
 document.cookie='pocket_lang='+(english?'zh':'en')+'; Max-Age=31536000; Path=/; SameSite=Strict'+(location.protocol==='https:'?'; Secure':'');
 location.reload();
});
