import { formatErrorDetail } from '~/composables/useToast'

/**
 * Набор базовых URL API. Checklist-запросы идут на адрес, выбранный на экране входа.
 * Admin API сначала берёт тот же хост, с которого открыта страница, затем сохранённый адрес.
 */
export const API_BASE_URLS = ['http://localhost:8081']

export const ADMIN_API_BASE_URLS = ['http://localhost:8082']

export type ApiService = 'checklist' | 'admin'

const SERVICE_CONFIG: Record<ApiService, { urls: string[]; storageKey: string }> = {
    checklist: {
        urls: API_BASE_URLS,
        storageKey: 'allgreen-api-base-preference',
    },
    admin: {
        urls: ADMIN_API_BASE_URLS,
        storageKey: 'allgreen-admin-api-base-preference',
    },
}

type ServiceState = {
    preferenceIndex: Ref<number>
    preferenceLoaded: boolean
    lastConnectionError: Ref<string | null>
    /** Свой адрес. Пустая строка — берётся адрес из списка по индексу. */
    customBaseUrl: Ref<string>
}

const CUSTOM_URL_KEYS: Record<ApiService, string> = {
    checklist: 'allgreen-api-base-custom',
    admin: 'allgreen-admin-api-base-custom',
}

const serviceState: Partial<Record<ApiService, ServiceState>> = {}

function stateFor(service: ApiService): ServiceState {
    let state = serviceState[service]
    if (!state) {
        state = {
            preferenceIndex: ref(0),
            preferenceLoaded: false,
            lastConnectionError: ref<string | null>(null),
            customBaseUrl: ref(''),
        }
        serviceState[service] = state
    }
    return state
}

function recordConnectionError(state: ServiceState, err: unknown) {
    const text = formatErrorDetail(err)?.trim()
    if (text) state.lastConnectionError.value = text
}

/** Таймаут одного HTTP-запроса к любому эндпоинту API */
const FETCH_TIMEOUT_MS = 120_000

async function fetchWithTimeout(url: string, init?: RequestInit): Promise<Response> {
    const controller = new AbortController()
    const timer = setTimeout(() => controller.abort(), FETCH_TIMEOUT_MS)

    const upstream = init?.signal
    const onUpstreamAbort = () => {
        clearTimeout(timer)
        controller.abort()
    }
    if (upstream) {
        if (upstream.aborted) {
            clearTimeout(timer)
            controller.abort()
        } else {
            upstream.addEventListener('abort', onUpstreamAbort, { once: true })
        }
    }

    try {
        return await fetch(url, {
            ...init,
            signal: controller.signal,
        })
    } finally {
        clearTimeout(timer)
        if (upstream) upstream.removeEventListener('abort', onUpstreamAbort)
    }
}

function clampIndex(i: number, length: number): number {
    if (length <= 0) return 0
    return Math.max(0, Math.min(i, length - 1))
}

function loadPreference(service: ApiService) {
    const state = stateFor(service)
    const { urls, storageKey } = SERVICE_CONFIG[service]
    if (!import.meta.client || state.preferenceLoaded) return
    state.preferenceLoaded = true
    try {
        const v = localStorage.getItem(storageKey)
        if (v === 'primary') {
            state.preferenceIndex.value = 0
            localStorage.setItem(storageKey, '0')
            return
        }
        if (v === 'secondary') {
            state.preferenceIndex.value = Math.min(1, urls.length - 1)
            localStorage.setItem(storageKey, String(state.preferenceIndex.value))
            return
        }
        const parsed = parseInt(v ?? '', 10)
        if (Number.isFinite(parsed)) state.preferenceIndex.value = clampIndex(parsed, urls.length)
        state.customBaseUrl.value = (localStorage.getItem(CUSTOM_URL_KEYS[service]) ?? '').trim()
    } catch {}
}

export function normalizeServerUrl(raw: string): string {
    let url = raw.trim()
    if (!url) return ''
    if (!/^https?:\/\//i.test(url)) url = `http://${url}`
    return url.replace(/\/$/, '')
}

function persistCustomUrl(service: ApiService, url: string) {
    const state = stateFor(service)
    state.customBaseUrl.value = url
    if (!import.meta.client) return
    try {
        if (url) localStorage.setItem(CUSTOM_URL_KEYS[service], url)
        else localStorage.removeItem(CUSTOM_URL_KEYS[service])
    } catch {}
}

function persistPreference(service: ApiService, index: number) {
    const state = stateFor(service)
    const { urls, storageKey } = SERVICE_CONFIG[service]
    state.preferenceIndex.value = clampIndex(index, urls.length)
    if (!import.meta.client) return
    try {
        localStorage.setItem(storageKey, String(state.preferenceIndex.value))
    } catch {}
}

/** Сбой соединения / таймаут — пробуем следующий базовый URL */
function isNetworkFailure(err: unknown): boolean {
    if (err instanceof TypeError) return true
    if (err instanceof DOMException && err.name === 'AbortError') return true
    const msg = err instanceof Error ? err.message : String(err)
    return /failed to fetch|networkerror|load failed|network request failed/i.test(msg)
}

/** HTTP «шлюз/сервис недоступен» — пробуем следующий базовый URL */
function isServerUnavailableHttpStatus(status: number): boolean {
    return [408, 502, 503, 504, 521, 522, 523].includes(status)
}

function sameApiHost(pageHost: string, urlHost: string): boolean {
    const local = pageHost === 'localhost' || pageHost === '127.0.0.1' || pageHost === '::1'
    const urlLocal = urlHost === 'localhost' || urlHost === '127.0.0.1' || urlHost === '::1'
    if (local && urlLocal) return true
    return pageHost === urlHost
}

/** Адрес админки на хосте открытой страницы, затем сохранённый индекс и остальные. */
export function adminTargetUrls(urls: string[], pageHost: string, preferenceIndex: number): string[] {
    const order: number[] = []
    const pageIdx = urls.findIndex((url) => {
        try {
            return sameApiHost(pageHost, new URL(url).hostname)
        } catch {
            return false
        }
    })
    if (pageIdx >= 0) order.push(pageIdx)
    const count = urls.length
    const start = clampIndex(preferenceIndex, Math.max(count, 1))
    for (let attempt = 0; attempt < count; attempt++) {
        const idx = (start + attempt) % count
        if (!order.includes(idx)) order.push(idx)
    }
    return order.map((idx) => urls[idx])
}

function joinBasePath(base: string, path: string): string {
    const b = base.replace(/\/$/, '')
    const p = path.startsWith('/') ? path : `/${path}`
    return `${b}${p}`
}

async function drainResponseBody(response: Response) {
    try {
        await response.body?.cancel?.()
    } catch {
        try {
            await response.text()
        } catch {
            /* ignore */
        }
    }
}

function applyRuntimeUrls(service: ApiService) {
    const runtime = useRuntimeConfig()
    const raw = service === 'checklist'
        ? String(runtime.public.serviceApiUrl || '')
        : String(runtime.public.adminApiUrl || '')
    const parsed = raw.split(',').map((item) => item.trim().replace(/\/$/, '')).filter(Boolean)
    if (parsed.length) SERVICE_CONFIG[service].urls = parsed
}

export function useApiBaseUrl(service: ApiService = 'checklist') {
    applyRuntimeUrls(service)
    const state = stateFor(service)
    const urls = SERVICE_CONFIG[service].urls
    loadPreference(service)

    const serverUrls = computed(() => [...urls])

    const activeBaseUrl = computed(() => {
        const custom = state.customBaseUrl.value.trim()
        if (custom) return custom
        return urls[clampIndex(state.preferenceIndex.value, urls.length)]
    })

    function selectedBaseUrl(): string {
        const custom = state.customBaseUrl.value.trim()
        if (custom) return custom
        return urls[clampIndex(state.preferenceIndex.value, urls.length)]
    }

    /**
     * Запоминает адрес, на который пойдут запросы этого API.
     * Адрес из списка выбирает его индекс. Любой другой сохраняется как свой.
     */
    function setSelectedServer(raw: string) {
        loadPreference(service)
        const url = normalizeServerUrl(raw)
        if (!url) return
        const idx = urls.indexOf(url)
        if (idx >= 0) {
            persistCustomUrl(service, '')
            persistPreference(service, idx)
            return
        }
        persistCustomUrl(service, url)
    }

    async function fetchWithFailover(path: string, init?: RequestInit): Promise<Response> {
        loadPreference(service)
        const n = urls.length
        if (n === 0 && !state.customBaseUrl.value.trim()) throw new Error('Список API URL пуст')

        const chosen = selectedBaseUrl()
        const pageHost = import.meta.client ? window.location.hostname : ''
        const targets: string[] = service === 'checklist' || state.customBaseUrl.value.trim()
            ? [chosen]
            : adminTargetUrls(urls, pageHost, state.preferenceIndex.value)

        let lastThrow: unknown = null

        for (const base of targets) {
            const url = joinBasePath(base, path)

            try {
                const response = await fetchWithTimeout(url, init)
                if (isServerUnavailableHttpStatus(response.status)) {
                    recordConnectionError(
                        state,
                        new Error(`Сервер недоступен (HTTP ${response.status}) — ${base}`)
                    )
                    await drainResponseBody(response)
                    lastThrow = new Error(`HTTP ${response.status}`)
                    continue
                }
                const idx = urls.indexOf(base)
                if (idx >= 0) persistPreference(service, idx)
                return response
            } catch (e) {
                recordConnectionError(state, e)
                if (isNetworkFailure(e)) {
                    lastThrow = e
                    continue
                }
                throw e
            }
        }

        throw lastThrow instanceof Error ? lastThrow : new Error('Нет доступных серверов')
    }

    return {
        activeBaseUrl,
        serverUrls,
        /** Индекс предпочитаемого сервера в списке адресов этого сервиса */
        preferenceIndex: readonly(state.preferenceIndex),
        lastConnectionError: readonly(state.lastConnectionError),
        customBaseUrl: readonly(state.customBaseUrl),
        fetchWithFailover,
        setApiPreference: (index: number) => {
            persistCustomUrl(service, '')
            persistPreference(service, index)
        },
        setSelectedServer,
    }
}
