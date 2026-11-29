/**
 * Системные уведомления браузера об изменениях списка.
 * Опрос идёт, пока открыто приложение — в том числе на других разделах и во вкладке браузера.
 * Полностью закрытое приложение уведомления не получит.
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
                title: 'Chrome блокирует уведомления',
                detail:
                    'Страница открыта по обычному HTTP. Уведомления браузер даёт только для https:// или для http://localhost. Откройте приложение по HTTPS либо на этом компьютере как http://localhost:3000.',
                variant: 'warning',
            })
            return
        }
        if (typeof Notification === 'undefined') {
            enabled.value = false
            push({
                title: 'Уведомления не поддерживаются',
                detail: 'Этот браузер не показывает системные уведомления.',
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
                title: 'Нет разрешения на уведомления',
                detail:
                    'В адресной строке нажмите замок, откройте настройки сайта и разрешите уведомления. Затем обновите страницу и включите переключатель ещё раз.',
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

        const title = lines.length === 1 ? 'Здоровье сервисов' : `Здоровье сервисов · ${lines.length}`
        const body =
            lines.length > 4
                ? `${lines.slice(0, 3).join('\n')}\nи ещё ${lines.length - 3}`
                : lines.join('\n')
        const options: NotificationOptions = {
            body,
            icon: '/mbulak.jpeg',
            lang: 'ru',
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
