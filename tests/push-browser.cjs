/* Run in an isolated Edge context. The test subscription is revoked in finally. */
const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true});
 const admin=await browser.newPage();
 let phone, paired=false, testId;
 const errors=[];
 try{
  await admin.goto(process.env.POCKET_URL);
  await admin.waitForSelector('.row');
  const config=await admin.evaluate(()=>api('network',{mode:'renew'}));
  const context=await browser.newContext({permissions:['notifications'],viewport:{width:390,height:844},isMobile:true,hasTouch:true});
  phone=await context.newPage();
  phone.on('pageerror',e=>errors.push(e.name));
  await phone.goto(config.url);
  await phone.fill('#code',config.code);
  await phone.click('#pair button');
  await phone.waitForSelector('.row');
  paired=true;
  const pairedDevices=await admin.evaluate(()=>api('network'));
  testId=pairedDevices.devices.find(d=>!config.devices.some(old=>old.id===d.id))?.id;
  await phone.click('footer [data-tab=phone]');
  await phone.waitForSelector('[data-push=on]',{timeout:8000});
  assert.equal(await phone.evaluate(async()=>!!(await navigator.serviceWorker.ready).active),true);
  console.log('HTTPS worker ready');
  await phone.click('#directPanel summary');
  await phone.click('[data-direct=on]');
  await phone.waitForSelector('[data-direct=test]');
  const result=await phone.evaluate(async()=>{
   const url=new URL(document.querySelector('#directActions a').href);
   const stream=await fetch(url.pathname+'/json?since=none',{credentials:'omit',signal:AbortSignal.timeout(9000)});
   const reader=stream.body.pipeThrough(new TextDecoderStream()).getReader();
   const first=JSON.parse((await reader.read()).value);
   await api('direct/test',{});
   const msg=JSON.parse((await reader.read()).value);
   await reader.cancel();
   await api('direct/off',{});
   const disabled=await fetch(url.pathname+'/json?poll=1',{credentials:'omit'});
   return [first.event,msg.event,msg.title.includes('测试'),disabled.status];
  });
  assert.deepEqual(result,['open','message',true,404]);
  console.log('Tailscale ntfy stream OK');
  if(process.env.REAL_PUSH){
   await phone.click('[data-push=on]');
   await phone.waitForFunction(()=>!pushBusy,null,{timeout:18000});
   console.log('permission',await phone.evaluate(()=>Notification.permission),'state',await phone.textContent('#pushState'));
   if(!await phone.locator('[data-push=test]').count())console.log('provider', (await phone.textContent('#toast')).slice(0,95));
   if(await phone.locator('[data-push=test]').count()){
    await phone.click('[data-push=test]');
    await phone.waitForFunction(()=>!pushBusy,null,{timeout:18000});
    console.log('push accepted', (await phone.textContent('#toast')).includes('已接收'));
    await phone.click('[data-push=off]');
    await phone.waitForSelector('[data-push=on]');
   }
  }
  const id=await phone.evaluate(()=>rows[1].id);
  const session=await context.newCDPSession(phone);
  const {registrationId}=await new Promise(async(resolve,reject)=>{
   const timer=setTimeout(()=>reject(Error('registration timeout')),5000);
   session.on('ServiceWorker.workerRegistrationUpdated',({registrations})=>{
    const r=registrations.find(r=>!r.isDeleted);
    if(r){clearTimeout(timer);resolve(r)}
   });
   await session.send('ServiceWorker.enable');
  });
  await session.send('ServiceWorker.deliverPushMessage',{origin:config.url,registrationId,data:JSON.stringify({title:'Agent Pocket test',session:id})});
  await phone.waitForFunction(async id=>(await (await navigator.serviceWorker.ready).getNotifications()).some(n=>n.data.session===id),id,{timeout:7000});
  console.log('browser notification displayed');
  await phone.evaluate(async()=>{for(const n of await (await navigator.serviceWorker.ready).getNotifications())n.close()});
  await phone.goto(config.url+'/?session='+id);
  await phone.waitForSelector('.reading #feed .message',{timeout:7000});
  assert.equal(await phone.evaluate(()=>selected),id);
  assert.deepEqual(errors,[]);
  console.log('deep link OK');
 }finally{
  if(paired){
   try{await phone.evaluate(()=>api('logout',{}))}
   catch{if(testId)await admin.evaluate(id=>api('revoke/'+id,{}),testId)}
  }
  await browser.close();
 }
})().catch(e=>{console.log(e.name,e.message.split('\n')[0].replace(/https?:\S+/g,'URL'));process.exitCode=1});
