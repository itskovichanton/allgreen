/**
 * Browser system notifications for list changes.
 * Polling runs while the app is open — including other sections and background tabs.
 * A fully closed app will not receive notifications.
 */
const enabled = ref(false)
let notificationsReady = false

export function useBrowserNotifications() {
    const { push } = useToast()

    if (import.meta.client && !notificationsReady) {
        notificationsReady = true
        const KEY = 'browser-notifications-enabled'
        try {
            enabled.value =
                localStorage.getItem(KEY) === '1' &&
                typeof Notification !== 'undefined' &&
                Notification.permission === 'granted'
        } catch {}
        watch(enabled, (v) => {
            try {
                localStorage.setItem(KEY, v ? '1' : '0')
            } catch {}
        })
    }

    async function setEnabled(want: boolean) {
        if (!want) {
            enabled.value = false
            return
        }
        if (!import.meta.client) return
        if (!window.isSecureContext) {
            enabled.value = false
            push({
                title: 'Chrome blocks notifications',
                detail:
                    'This page is served over plain HTTP. Browsers only allow notifications on https:// or http://localhost. Open the app over HTTPS or as http://localhost:3000 on this machine.',
                variant: 'warning',
            })
            return
        }
        if (typeof Notification === 'undefined') {
            enabled.value = false
            push({
                title: 'Notifications not supported',
                detail: 'This browser does not show system notifications.',
                variant: 'warning',
            })
            return
        }
        const permission =
            Notification.permission === 'default'
                ? await Notification.requestPermission()
                : Notification.permission
        if (permission !== 'granted') {
            enabled.value = false
            push({
                title: 'Notification permission denied',
                detail:
                    'Click the lock in the address bar, open site settings, and allow notifications. Then refresh the page and turn the switch on again.',
                variant: 'warning',
            })
            return
        }
        enabled.value = true
        warmNotificationServiceWorker()
    }

    async function notify(lines: string[]) {
        if (!import.meta.client || !enabled.value || lines.length === 0) return
        if (typeof Notification === 'undefined' || Notification.permission !== 'granted') return

        const title = lines.length === 1 ? 'Service health' : `Service health · ${lines.length}`
        const body =
            lines.length > 4
                ? `${lines.slice(0, 3).join('\n')}\nand ${lines.length - 3} more`
                : lines.join('\n')
        const options: NotificationOptions = {
            body,
            icon: '/logo.png',
            lang: 'en',
            tag: `service-health-${Date.now()}`,
            data: { url: '/' },
        }
        await showSystemNotification(title, options)
    }

    return {
        browserNotificationsEnabled: enabled,
        setBrowserNotificationsEnabled: setEnabled,
        notifyServiceHealthChange: notify,
    }
}

export function warmNotificationServiceWorker() {
    if (typeof navigator === 'undefined' || !('serviceWorker' in navigator)) return
    navigator.serviceWorker.register('/sw.js').catch(() => {})
}

function showSystemNotification(title: string, options: NotificationOptions) {
    const hidden = typeof document !== 'undefined' && document.visibilityState === 'hidden'
    const controller = navigator.serviceWorker?.controller
    if (hidden && controller) {
        try {
            controller.postMessage({ type: 'health-notify', title, options })
            return
        } catch {}
    }
    try {
        new Notification(title, options)
        return
    } catch {}
    try {
        controller?.postMessage({ type: 'health-notify', title, options })
    } catch {}
}
