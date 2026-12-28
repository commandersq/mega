const DB_NAME = 'darkgap-push';
const STORE_NAME = 'session';
function tokenDb() {
  return new Promise((resolve, reject) => {
    const request = indexedDB.open(DB_NAME, 1);
    request.onupgradeneeded = () => request.result.createObjectStore(STORE_NAME);
    request.onsuccess = () => resolve(request.result);
    request.onerror = () => reject(request.error);
  });
}
async function setToken(token) {
  const db = await tokenDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, 'readwrite');
    if (token) tx.objectStore(STORE_NAME).put(token, 'token');
    else tx.objectStore(STORE_NAME).delete('token');
    tx.oncomplete = () => { db.close(); resolve(true); };
    tx.onerror = () => { db.close(); reject(tx.error); };
  });
}
async function getToken() {
  const db = await tokenDb();
  return new Promise((resolve, reject) => {
    const tx = db.transaction(STORE_NAME, 'readonly');
    const request = tx.objectStore(STORE_NAME).get('token');
    request.onsuccess = () => { db.close(); resolve(request.result || ''); };
    request.onerror = () => { db.close(); reject(request.error); };
  });
}
const PAYAM_WORKER_VERSION = 'payam-2026-12-28-4';
const APP_CACHE = 'payam-app-' + PAYAM_WORKER_VERSION;
const STATIC_PATH = path => path.startsWith('/assets/') || path.startsWith('/fonts/') || path.startsWith('/icon') || path.startsWith('/manifest.webmanifest');
self.addEventListener('install', event => event.waitUntil((async () => {
  const cache = await caches.open(APP_CACHE);
  try {
    const response = await fetch('/', { cache: 'reload' });
    if (response.ok) {
      await cache.put('/', response.clone());
      const html = await response.text();
      const assets = [...html.matchAll(/(?:src|href)="([^"]+\.(?:js|css|woff2?|svg)(?:\?[^"]*)?)"/g)].map(match => new URL(match[1], self.location.origin).href);
      await Promise.all(assets.map(async url => { try { const asset = await fetch(url); if (asset.ok) await cache.put(url, asset); } catch {} }));
    }
  } catch {}
  await self.skipWaiting();
})()));
self.addEventListener('activate', event => event.waitUntil((async () => {
  const keys = await caches.keys();
  await Promise.all(keys.filter(key => key.startsWith('payam-app-') && key !== APP_CACHE).map(key => caches.delete(key)));
  await self.clients.claim();
})()));
self.addEventListener('message', event => {
  if (event.data?.type === 'DG_AUTH' && typeof event.data.token === 'string') {
    event.waitUntil(setToken(event.data.token).catch(() => {}));
  }
});
self.addEventListener('push', event => {
  event.waitUntil((async () => {
    let payload = {};
    try { payload = event.data ? event.data.json() : {}; } catch {}
    const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    const visible = windows.some(client => client.visibilityState === 'visible' && client.focused);
    if (visible) return;
    const chatId = String(payload.data?.chatId || '');
    await self.registration.showNotification(payload.title || 'پیام ● Payam Messenger', {
      body: String(payload.body || 'پیام جدید دریافت شد'),
      icon: payload.icon || '/icon.svg',
      badge: payload.badge || '/icon.svg',
      tag: payload.tag || 'payam-message',
      renotify: true,
      data: { chatId },
      actions: [{ action: 'read', title: 'علامت‌گذاری به‌عنوان خوانده' }],
      timestamp: Date.now()
    });
  })());
});
self.addEventListener('fetch', event => {
  const request = event.request;
  const url = new URL(request.url);
  if (request.method !== 'GET' || url.origin !== self.location.origin) return;
  if (url.pathname.startsWith('/api/')) return; // Never cache private API responses.
  if (request.mode === 'navigate') {
    event.respondWith((async () => {
      const cache = await caches.open(APP_CACHE);
      try {
        const response = await fetch(request);
        if (response.ok) await cache.put('/', response.clone());
        return response;
      } catch {
        const cached = await cache.match('/') || await cache.match('/index.html');
        return cached || new Response(
          '<!doctype html><html lang="fa" dir="rtl"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>پیام</title><body style="font-family:sans-serif;background:#0e0e10;color:white;padding:32px;text-align:center"><h2>اتصال برقرار نیست</h2><p>نسخه ذخیره‌شده پیام در دسترس نیست؛ یک‌بار با اینترنت وارد برنامه شوید.</p></body></html>',
          { headers: { 'Content-Type': 'text/html; charset=utf-8' } }
        );
      }
    })());
    return;
  }
  if (STATIC_PATH(url.pathname)) {
    event.respondWith((async () => {
      const cache = await caches.open(APP_CACHE);
      const cached = await cache.match(request);
      if (cached) return cached;
      try {
        const response = await fetch(request);
        if (response.ok) await cache.put(request, response.clone());
        return response;
      } catch { return new Response('', { status: 503, statusText: 'Offline' }); }
    })());
  }
});
self.addEventListener('notificationclick', event => {
  event.notification.close();
  event.waitUntil((async () => {
    const chatId = String(event.notification.data?.chatId || '');
    if (event.action === 'read') {
      try {
        const token = await getToken();
        if (token && chatId) await fetch('/api/push/read', {
          method: 'POST',
          headers: { 'Authorization': 'Bearer ' + token, 'Content-Type': 'application/json' },
          body: JSON.stringify({ chatId })
        });
      } catch (error) {
        console.error('Could not mark notification chat as read', error);
      }
      return;
    }
    const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true });
    if (windows.length) {
      const client = windows[0];
      await client.focus();
      if (chatId) client.postMessage({ type: 'OPEN_CHAT', chatId });
    } else {
      await self.clients.openWindow(chatId ? '/?chat=' + encodeURIComponent(chatId) : '/');
    }
  })());
});
