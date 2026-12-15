'use strict';
self.addEventListener('install',event=>event.waitUntil(self.skipWaiting()));
self.addEventListener('activate',event=>event.waitUntil(self.clients.claim()));

self.addEventListener('push',event=>{
 let data={};
 try{data=event.data.json()}catch{}
 const session=/^(codex|claude)-[a-f0-9-]{36}$/.test(data?.session)?data.session:'';
 event.waitUntil(self.registration.showNotification(data?.title || 'Agent Pocket',{
  body:data?.body || '任务有新进展',icon:'/web/icon-192.png',
  data:{session},tag:session || 'test'
 }));
});

self.addEventListener('notificationclick',event=>{
 event.notification.close();
 const session=event.notification.data?.session;
 event.waitUntil((async()=>{
  const windows=await self.clients.matchAll({type:'window',includeUncontrolled:true});
  const page=windows.find(win=>new URL(win.url).origin===self.location.origin);
  if(page){
   await page.focus();
   if(session)page.postMessage({type:'session',session});
   return;
  }
  await self.clients.openWindow(session?'/?session='+encodeURIComponent(session):'/');
 })());
});
