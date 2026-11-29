/* Показ уведомлений и возврат в приложение по нажатию. Нужен и на телефоне (PWA с экрана «Домой»). */
self.addEventListener('install', () => {
    self.skipWaiting()
})

self.addEventListener('activate', (event) => {
    event.waitUntil(self.clients.claim())
})

self.addEventListener('message', (event) => {
    if (event.data?.type !== 'health-notify') return
    const port = event.ports?.[0]
    const { title, options } = event.data
    event.waitUntil((async () => {
        try {
            await self.registration.showNotification(title, options)
            port?.postMessage({ ok: true })
        } catch {
            port?.postMessage({ ok: false })
        }
    })())
})

self.addEventListener('notificationclick', (event) => {
    event.notification.close()
    const target = new URL('/', self.location.origin).href
    event.waitUntil((async () => {
        const windows = await self.clients.matchAll({ type: 'window', includeUncontrolled: true })
        const health = windows.find((client) => {
            try {
                return new URL(client.url).pathname === '/'
            } catch {
                return false
            }
        })
        const existing = health || windows[0]
        if (existing && 'focus' in existing) {
            await existing.focus()
            return
        }
        await self.clients.openWindow(target)
    })())
})
