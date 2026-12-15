const {chromium}=require('playwright-core');
const assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({channel:'msedge',headless:true,args:[
  '--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream',
  '--use-file-for-fake-audio-capture='+process.env.POCKET_WAV]});
 const admin=await browser.newPage();
 const phone=await browser.newPage({isMobile:true,hasTouch:true,viewport:{width:390,height:844}});
 const errors=[];
 phone.on('pageerror',e=>errors.push(e.name));
 phone.setDefaultTimeout(12000);
 let paired=false;
 try{
  await admin.goto(process.env.POCKET_URL);
  await admin.waitForSelector('.row');
  const s=await admin.evaluate(()=>api('network',{mode:'renew'}));
  await phone.goto(s.url);
  await phone.fill('#code',s.code);
  await phone.click('#pair button');
  await phone.waitForSelector('.row');
  paired=true;
  const sent=[];
  await phone.route('**/api/**',r=>{
   if(r.request().method()==='POST'){
    const url=new URL(r.request().url());
    sent.push(url.pathname);
    if(url.pathname!=='/api/dictate')return r.abort();
   }
   return r.continue();
  });
  await phone.locator('.row').first().click();
  await phone.waitForSelector('#send .pick + textarea + .voice + .sendbtn');
  await phone.waitForSelector('#chooseTools + .mode + .effort');
  await phone.click('#send .pick');
  assert.equal(await phone.locator('#replyControls .tray button').count(),3);
  await phone.fill('#send textarea','测试。');
  await phone.click('#send .voice');
  await phone.waitForSelector('#send .listening');
  await phone.waitForTimeout(4600);
  await phone.click('#send .voice');
  await phone.waitForFunction(()=>document.querySelector('#send textarea').value.includes('介绍'));
  assert((await phone.inputValue('#send textarea')).startsWith('测试。'));
  assert.equal(await phone.locator('#replyControls .file-pill').count(),0);
  assert.deepEqual(sent,['/api/dictate']);
  assert.deepEqual(errors,[]);
  console.log('Live HTTPS, plus menu, ordered controls, microphone to editable Chinese draft, no attachment and no message posted');
 }finally{
  await phone.unrouteAll();
  if(paired)await phone.evaluate(()=>api('logout',{}));
  await admin.evaluate(()=>api('network',{mode:'renew'})).catch(()=>{});
  await browser.close();
 }
})().catch(e=>{console.log(e.name,e.message.split('\n')[0].replace(/https?:\S+/g,'URL'));process.exitCode=1});
