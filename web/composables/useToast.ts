export type ToastVariant = 'error' | 'warning' | 'info'

export type ToastItem = {
    id: string
    title: string
    detail?: string
    variant: ToastVariant
}

const toasts = ref<ToastItem[]>([])
let idSeq = 0

const DEFAULT_DURATION_MS = 6000

function isLikelyNetworkError(err: unknown): boolean {
    if (err instanceof TypeError) return true
    if (err instanceof DOMException && err.name === 'AbortError') return true
    const msg = err instanceof Error ? err.message : String(err)
    return /failed to fetch|networkerror|load failed|network request failed/i.test(msg)
}

/** Текст с деталями для сетевых и прочих исключений */
export function formatErrorDetail(err: unknown): string {
    if (err === null || err === undefined) return ''
    if (err instanceof Error) {
        const parts = [`${err.name}: ${err.message}`]
        if (err.cause) parts.push(`Причина: ${String(err.cause)}`)
        if (isLikelyNetworkError(err)) {
            parts.push(
                'Проверьте подключение к сети, доступность сервера и настройки CORS/HTTPS.'
            )
        }
        return parts.join('\n')
    }
    return String(err)
}

export function useToast() {
    function remove(id: string) {
        toasts.value = toasts.value.filter((t) => t.id !== id)
    }

    function push(options: {
        title: string
        detail?: string
        variant?: ToastVariant
        durationMs?: number
    }) {
        const id = `toast-${++idSeq}-${Date.now()}`
        const item: ToastItem = {
            id,
            title: options.title,
            detail: options.detail?.trim() || undefined,
            variant: options.variant ?? 'error',
        }
        toasts.value = [...toasts.value, item]
        const ms = options.durationMs ?? DEFAULT_DURATION_MS
        setTimeout(() => remove(id), ms)
    }

    /** Ошибка ответа сервера (HTTP / JSON error) */
    function showServerError(message: string, extraDetail?: string) {
        push({
            title: message || 'Ошибка сервера',
            detail: extraDetail,
            variant: 'error',
        })
    }

    /** Исключение при запросе (часто сеть) */
    function showRequestFailed(context: string, err: unknown) {
        const detail = formatErrorDetail(err)
        push({
            title: context,
            detail: detail || undefined,
            variant: 'error',
            durationMs: isLikelyNetworkError(err) ? 9000 : DEFAULT_DURATION_MS,
        })
    }

    return {
        toasts: readonly(toasts),
        push,
        remove,
        showServerError,
        showRequestFailed,
    }
}
