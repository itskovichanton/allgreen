import { formatErrorDetail } from '~/composables/useToast'

/**
 * API base URLs. Checklist requests use the address chosen on the sign-in screen.
 * Admin API prefers the host of the open page, then the saved address.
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
    /** Custom address. Empty string uses the list entry by index. */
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

/** Timeout for a single HTTP request to any API endpoint */
const FETCH_TIMEOUT_MS = 120_000

async function fetchWithTimeout(url: string, init?: RequestInit, timeoutMs = FETCH_TIMEOUT_MS): Promise<Response> {
    const controller = new AbortController()
    const timer = setTimeout(() => controller.abort(), timeoutMs)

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
        adoptStoredCustom(service)
    } catch {}
}

function apiPort(service: ApiService): string {
    return service === 'admin' ? '8082' : '8081'
}

/** Same machine as the open page, on the API port. Empty on localhost. */
function browserApiUrl(service: ApiService): string {
    if (!import.meta.client) return ''
    const host = window.location.hostname
    if (!host || host === 'localhost' || host === '127.0.0.1' || host === '::1') return ''
    const proto = window.location.protocol === 'https:' ? 'https' : 'http'
    return `${proto}://${host}:${apiPort(service)}`
}

export function normalizeServerUrl(raw: string, service: ApiService = 'checklist'): string {
    let url = raw.trim()
    if (!url) return ''
    if (!/^https?:\/\//i.test(url)) url = `http://${url}`
    url = url.replace(/\/$/, '')
    try {
        const parsed = new URL(url)
        const uiPort = import.meta.client ? window.location.port : ''
        const uiHost = import.meta.client ? window.location.hostname : ''
        const sameHost = Boolean(uiHost) && parsed.hostname === uiHost
        const pointsAtUi = parsed.port === '3000' || (sameHost && uiPort !== '' && parsed.port === uiPort && parsed.port !== apiPort(service))
        if (pointsAtUi) parsed.port = apiPort(service)
        return parsed.toString().replace(/\/$/, '')
    } catch {
        return url
    }
}

/** A saved site address (port 3000) is the UI, not the API. Point it at the API. */
function adoptStoredCustom(service: ApiService) {
    const state = stateFor(service)
    const urls = SERVICE_CONFIG[service].urls
    const storedRaw = (localStorage.getItem(CUSTOM_URL_KEYS[service]) ?? '').trim()
    const stored = normalizeServerUrl(storedRaw, service)
    if (!stored) {
        state.customBaseUrl.value = ''
        return
    }
    const idx = urls.indexOf(stored)
    if (idx >= 0) {
        state.customBaseUrl.value = ''
        state.preferenceIndex.value = idx
        localStorage.setItem(SERVICE_CONFIG[service].storageKey, String(idx))
        localStorage.removeItem(CUSTOM_URL_KEYS[service])
        return
    }
    state.customBaseUrl.value = stored
    if (stored !== storedRaw.replace(/\/$/, '')) localStorage.setItem(CUSTOM_URL_KEYS[service], stored)
}

/** The sign-in field is the service API. The catalog API is the same host on 8082. */
export function pairedAdminUrl(serviceUrl: string): string {
    const normalized = normalizeServerUrl(serviceUrl)
    if (!normalized) return ''
    try {
        const url = new URL(normalized)
        if (url.port === '8081') url.port = '8082'
        return url.toString().replace(/\/$/, '')
    } catch {
        return ''
    }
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

/** Connection failure / timeout — try the next base URL */
function isNetworkFailure(err: unknown): boolean {
    if (err instanceof TypeError) return true
    if (err instanceof DOMException && err.name === 'AbortError') return true
    const msg = err instanceof Error ? err.message : String(err)
    return /failed to fetch|networkerror|load failed|network request failed/i.test(msg)
}

/** HTTP gateway/service unavailable — try the next base URL */
function isServerUnavailableHttpStatus(status: number): boolean {
    return [408, 502, 503, 504, 521, 522, 523].includes(status)
}

function sameApiHost(pageHost: string, urlHost: string): boolean {
    const local = pageHost === 'localhost' || pageHost === '127.0.0.1' || pageHost === '::1'
    const urlLocal = urlHost === 'localhost' || urlHost === '127.0.0.1' || urlHost === '::1'
    if (local && urlLocal) return true
    return pageHost === urlHost
}

/** Admin URL on the page host, then saved index and the rest. */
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
    const page = browserApiUrl(service)
    const urls = page ? [page, ...parsed.filter((item) => item !== page)] : parsed
    if (urls.length) SERVICE_CONFIG[service].urls = urls
}

export function useApiBaseUrl(service: ApiService = 'checklist') {
    applyRuntimeUrls(service)
    const state = stateFor(service)
    const urls = SERVICE_CONFIG[service].urls
    loadPreference(service)

    const serverUrls = computed(() => [...urls])

    const activeBaseUrl = computed(() => normalizeServerUrl(selectedBaseUrl(), service))

    function selectedBaseUrl(): string {
        const custom = state.customBaseUrl.value.trim()
        const raw = custom || urls[clampIndex(state.preferenceIndex.value, urls.length)] || ''
        return normalizeServerUrl(raw, service)
    }

    /**
     * Remember the address used for this API.
     * A listed address sets its index. Any other is stored as custom.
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

    async function fetchWithFailover(path: string, init?: RequestInit, timeoutMs?: number): Promise<Response> {
        loadPreference(service)
        const n = urls.length
        if (n === 0 && !state.customBaseUrl.value.trim()) throw new Error('API URL list is empty')

        const chosen = selectedBaseUrl()
        const pageHost = import.meta.client ? window.location.hostname : ''
        const targets: string[] = service === 'checklist' || state.customBaseUrl.value.trim()
            ? [chosen]
            : adminTargetUrls(urls, pageHost, state.preferenceIndex.value)

        let lastThrow: unknown = null

        for (const base of targets) {
            const url = joinBasePath(base, path)

            try {
                const response = await fetchWithTimeout(url, init, timeoutMs)
                if (isServerUnavailableHttpStatus(response.status)) {
                    recordConnectionError(
                        state,
                        new Error(`Server unavailable (HTTP ${response.status}) — ${base}`)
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

        throw lastThrow instanceof Error ? lastThrow : new Error('No servers available')
    }

    return {
        activeBaseUrl,
        serverUrls,
        /** Preferred server index in this service address list */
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
