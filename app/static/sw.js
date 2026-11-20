self.addEventListener('install',e=>self.skipWaiting());
self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));
self.addEventListener('fetch',e=>{});
// reminder notifications: clicking one brings DreamOS to the front
self.addEventListener('notificationclick',e=>{e.notification.close();e.waitUntil(self.clients.matchAll({type:'window',includeUncontrolled:true}).then(cs=>{
  for(const c of cs){if('focus' in c)return c.focus()}return self.clients.openWindow('/')}))});

// real push (Web Push): shown even when no DreamOS tab is open
self.addEventListener('push',e=>{let d={title:'DreamOS',body:''};try{d=Object.assign(d,e.data.json())}catch(x){try{d.body=e.data.text()}catch(y){}}
  e.waitUntil(self.registration.showNotification(String(d.title).slice(0,80),{body:String(d.body).slice(0,900),icon:'/static/icon-192.png',badge:'/static/icon-192.png',tag:'dreamos-push-'+Date.now()}))});
