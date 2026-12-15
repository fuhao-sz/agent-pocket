'use strict';
// Capture for local transcription only. Nothing goes through the attachment API.
let voiceCapture=null,localDictation=false;
function cancelVoice(){
 const state=voiceCapture;
 if(!state)return;
 voiceCapture=null;
 clearInterval(state.timer);
 state.abort.abort();
 state.stream?.getTracks().forEach(t=>t.stop());
 state.button.classList.remove('listening');
 state.button.disabled=false;
 state.button.setAttribute('aria-label','语音转文字');
 state.hint.textContent='';
}
function finishVoice(){
 const state=voiceCapture;
 if(state?.recorder?.state!=='recording')return;
 clearInterval(state.timer);
 state.button.disabled=true;
 state.hint.textContent='正在转成文字…';
 state.recorder.stop();
 state.stream.getTracks().forEach(t=>t.stop());
}
async function encodeVoice(blob){
 const ctx=new OfflineAudioContext(1,1,16000);
 const audio=await ctx.decodeAudioData(await blob.arrayBuffer());
 const n=Math.min(audio.length,960000);
 const buffer=new ArrayBuffer(44+2*n),view=new DataView(buffer);
 const tag=(offset,text)=>[...text].forEach((c,i)=>view.setUint8(offset+i,c.charCodeAt(0)));
 const u32=(offset,value)=>view.setUint32(offset,value,true);
 const u16=(offset,value)=>view.setUint16(offset,value,true);
 tag(0,'RIFF');u32(4,36+n*2);tag(8,'WAVEfmt ');u32(16,16);u16(20,1);u16(22,1);
 u32(24,16000);u32(28,32000);u16(32,2);u16(34,16);tag(36,'data');u32(40,n*2);
 const channel=audio.getChannelData(0);
 for(let i=0;i<n;i++)view.setInt16(44+2*i,Math.max(-1,Math.min(1,channel[i]))*32767,true);
 return buffer;
}

function insertSpeech(input,text){
 const start=input.selectionStart,end=input.selectionEnd;
 if(input.value.length+text.length-(end-start)>input.maxLength)throw Error('草稿过长，请先缩短内容');
 input.setRangeText(text,start,end,'end');
 input.dispatchEvent(new Event('input'));
}
async function startVoice(button,input,hint){
 if(voiceCapture)return finishVoice();
 if(!localDictation||!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder||!window.OfflineAudioContext)
  return dictate(button,input,hint);
 endSpeech();
 const state={button,hint,abort:new AbortController()};
 voiceCapture=state;
 state.button.classList.add('listening');
 state.button.setAttribute('aria-label','停止听写');
 function fail(message){
  if(voiceCapture!==state)return;
  cancelVoice();hint.textContent=message;
 }
 function status(text){
  hint.textContent=text+' ';
  const cancel=document.createElement('button');
  cancel.type='button';cancel.textContent='取消';cancel.onclick=cancelVoice;hint.append(cancel);
 }
 status('正在打开麦克风…');
 try{
  const stream=await navigator.mediaDevices.getUserMedia({audio:true});
  if(voiceCapture!==state){stream.getTracks().forEach(t=>t.stop());return}
  state.stream=stream;
  const recorder=state.recorder=new MediaRecorder(stream);
  const chunks=[];
  recorder.ondataavailable=e=>{if(e.data.size)chunks.push(e.data)};
  recorder.onerror=()=>fail('听写中断，请重试');
  recorder.onstop=async()=>{
   if(voiceCapture!==state)return;
   state.stream.getTracks().forEach(t=>t.stop());
   clearInterval(state.timer);
   const timer=setTimeout(()=>state.abort.abort(),30000);
   try{
    const body=await encodeVoice(new Blob(chunks,{type:recorder.mimeType}));
    if(voiceCapture!==state||!input.isConnected)return;
    const resp=await fetch('/api/dictate',{method:'POST',body,signal:state.abort.signal,
      headers:{'X-Pocket':'1','Content-Type':'audio/wav'}});
    if(resp.status===401)lock();
    const data=await resp.json().catch(()=>({}));
    if(voiceCapture!==state||!input.isConnected)return;
    if(!resp.ok||!data.text)throw Error(systemText(data.detail)||'听写失败，请重试');
    insertSpeech(input,data.text);
    cancelVoice();
   }catch(e){fail(e.name==='Error'?e.message:'无法转文字，请重试或使用系统键盘听写')}
   finally{clearTimeout(timer)}
  };
  recorder.start();
  const start=Date.now();
  const tick=()=>{
   const elapsed=Math.floor((Date.now()-start)/1000);
   if(elapsed>=60)return finishVoice();
   status('正在听写 '+elapsed+' 秒 · 再点麦克风结束');
  };
  tick();state.timer=setInterval(tick,1000);
 }catch{fail('请允许浏览器访问麦克风，或使用系统键盘听写。')}
}
