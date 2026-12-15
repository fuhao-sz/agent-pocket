const { chromium }=require("playwright-core");
const assert=require("node:assert/strict");
const path=require("node:path");
const shot=name=>path.join(process.env.TEMP,name+'.png');
(async()=>{
 const browser=await chromium.launch({channel:"msedge",headless:true,args:["--no-first-run","--disable-background-networking"]});
 try{
 const page=await browser.newPage({viewport:{width:1300,height:850}});
 const errs=[];
 page.on('pageerror',x=>errs.push(x.message));
 await page.goto(process.env.POCKET_URL);
 await page.waitForSelector('.row',{timeout:7000});
 console.log("sessions",await page.locator('.row').count());
 await page.click('header [data-tab=phone]');
 await page.waitForSelector('.paircard');
 await page.click('[data-mode=renew]');
 await page.waitForSelector('.digits');
 const pin=await page.locator('.digits').innerText();
 const url=await page.locator('.paircard p').first().innerText();
 const dev=await browser.newContext({isMobile:true,hasTouch:true,viewport:{width:390,height:844},userAgent:'Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) AppleWebKit/605.1.15 Version/18.0 Mobile Safari/604.1'});
 const phone=await dev.newPage();
 phone.on('pageerror',x=>errs.push(x.message));
 await phone.goto(url);
 await phone.fill('#code',pin);
 await phone.click('#pair button');
 await phone.waitForSelector('.row',{timeout:9000});
 console.log("paired",await phone.locator('.row').count());
 // Mask real user content in layout screenshots.
 await phone.evaluate(()=>{
  document.querySelectorAll('.row strong').forEach((v,i)=>v.textContent=['开发 Agent 手机监控应用','检查组件测试结果','整理移动端产品文档','更新首页交互'][i%4]);
  document.querySelectorAll('.project').forEach((v,i)=>v.lastChild.textContent=['手机监控','前端组件库','移动端','网站'][i%4])
 });
 await phone.screenshot({path:shot('mobile')});
 await phone.locator('.row').first().click();
 await phone.waitForSelector('#feed .message');
 await phone.fill('textarea','第一条草稿');
 await phone.click('.back');
 await phone.locator('.row').nth(1).click();
 assert.equal(await phone.locator('textarea').inputValue(),'');
 await phone.click('.back');
 await phone.locator('.row').first().click();
 assert.equal(await phone.locator('textarea').inputValue(),'第一条草稿');
 let calls=0;
 await phone.route('**/api/sessions/*',route=>{
  if(route.request().method()==='POST'){
   assert.equal(route.request().postDataJSON().text,'第一条草稿');
   calls++;return route.fulfill({json:{state:'sending'}});
  }
  return route.continue();
 });
 await phone.click('.sendbtn');
 await phone.waitForFunction(()=>document.querySelector('textarea').value==='');
 assert.equal(calls,1);
 await phone.click('.back');
 await phone.click('[data-filter="Claude Code"]');
 await phone.waitForSelector('.avatar.claude');
 console.log("Claude filter OK");
 await phone.fill('#query','test-no-results-404xyz');
 await phone.waitForSelector('#list .empty');
 await phone.click('footer [data-tab=pulse]');
 await phone.waitForSelector('.update');
 await phone.click('footer [data-tab=phone]');
 await phone.waitForSelector('[data-action=logout]');
 await phone.click('[data-action=logout]');
 await phone.waitForSelector('#code');
 console.log("logout OK; browser errors",errs.length);
 assert.equal(errs.length,0);
 await page.click('[data-mode=renew]');
 await page.waitForSelector('.digits');
 }finally{await browser.close()}
})().catch(e=>{console.error(e.name,String(e.message).replace(/https?:\S+/g,'URL').slice(0,200));process.exitCode=1});
