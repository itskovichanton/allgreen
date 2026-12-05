import type { DeployInfo } from '~/types/deploy'

const REFRESH_MS = 10 * 60 * 1000

export type ServiceCardModel = {
    key: string
    title: string
    /** Technical name for the page URL. */
    serviceName: string
    /** Name in parentheses next to the title when it differs from the display title. */
    name: string
    description: string
    env: string
    serviceType: string
    author: string
    group: string
    category: string
    categoryCode: string
    categoryName: string
    port: string
    portStatus: string
    listening: boolean | null
    url: string
    systemdName: string
    healthcheckEnabled: boolean
    searchText: string
}

function asText(value: unknown): string {
    if (typeof value === 'string') return value.trim()
    if (typeof value === 'number' && Number.isFinite(value)) return String(value)
    return ''
}

function collectText(value: unknown, out: string[]) {
    if (value == null) return
    if (typeof value === 'string' || typeof value === 'number') {
        const text = asText(value)
        if (text) out.push(text)
        return
    }
    if (Array.isArray(value)) {
        for (const item of value) collectText(item, out)
        return
    }
    if (typeof value === 'object') {
        for (const item of Object.values(value as Record<string, unknown>)) collectText(item, out)
    }
}

function machineText(machine: DeployInfo['machine']): string {
    if (!machine) return ''
    if (typeof machine === 'string') return machine.trim()
    return asText(machine.ip) || asText(machine.name)
}

export function isPortListening(status: string): boolean | null {
    const normalized = status.trim().toUpperCase()
    if (!normalized) return null
    if (normalized === 'LISTEN' || normalized === 'LISTENING') return true
    return false
}

export function toServiceCard(raw: DeployInfo, index: number): ServiceCardModel {
    const service = raw.service ?? undefined
    const name = asText(raw.name) || asText(service?.name)
    const title = asText(service?.title) || name || 'Untitled'
    const description = asText(service?.description)
    const categoryCode = asText(service?.category?.strid).toLowerCase()
    const categoryName = asText(service?.category?.name)
    const portStatus = asText(raw.port_status)
    const url = asText(raw.internal_url) || asText(raw.url)
    const texts: string[] = []
    collectText(raw, texts)
    const machine = machineText(raw.machine)
    if (machine) texts.push(machine)

    return {
        key: asText(raw.systemd_name) || `${name}:${machine}:${asText(raw.port)}:${index}`,
        title,
        serviceName: name,
        name: name && name !== title ? name : '',
        description,
        env: asText(raw.env),
        serviceType: asText(raw.service_type),
        author: asText(raw.author),
        group: asText(service?.group?.name),
        category: asText(service?.category?.name),
        categoryCode,
        categoryName,
        port: asText(raw.port),
        portStatus,
        listening: isPortListening(portStatus),
        url,
        systemdName: asText(raw.systemd_name),
        healthcheckEnabled: raw.healthcheck_enabled !== false,
        searchText: texts.join('\n').toLowerCase(),
    }
}

export function extractDeploys(data: unknown): DeployInfo[] {
    if (Array.isArray(data)) return data as DeployInfo[]
    if (!data || typeof data !== 'object') return []
    const record = data as Record<string, unknown>
    if (Array.isArray(record.deploys)) return record.deploys as DeployInfo[]
    if (Array.isArray(record.result)) return record.result as DeployInfo[]
    const nested = record.result
    if (nested && typeof nested === 'object' && Array.isArray((nested as Record<string, unknown>).deploys)) {
        return (nested as { deploys: DeployInfo[] }).deploys
    }
    return []
}

const LIST_CACHE_KEY = 'allgreen-service-info-list'

type ListCache = {
    items: ServiceCardModel[]
    updatedAt: number
}

function readListCache(): ListCache | null {
    if (!import.meta.client) return null
    try {
        const raw = sessionStorage.getItem(LIST_CACHE_KEY)
        if (!raw) return null
        const parsed = JSON.parse(raw) as ListCache
        if (!Array.isArray(parsed?.items) || parsed.items.length === 0) return null
        return parsed
    } catch {
        return null
    }
}

function writeListCache(next: ServiceCardModel[], updatedAt: Date) {
    if (!import.meta.client) return
    try {
        const payload: ListCache = { items: next, updatedAt: updatedAt.getTime() }
        sessionStorage.setItem(LIST_CACHE_KEY, JSON.stringify(payload))
    } catch {
        /* quota or private mode — list stays in memory */
    }
}

const storedList = readListCache()
const items = ref<ServiceCardModel[]>(storedList?.items ?? [])
const isLoading = ref(false)
const isRefreshing = ref(false)
const hasLoadError = ref(false)
const lastUpdateTime = ref<Date | null>(storedList ? new Date(storedList.updatedAt) : null)
let requestSeq = 0

export function rememberServiceHealth(systemdName: string, enabled: boolean) {
    const unit = systemdName.trim()
    if (!unit) return
    const next = items.value.map((item) => (
        item.systemdName === unit ? { ...item, healthcheckEnabled: enabled } : item
    ))
    items.value = next
    writeListCache(next, new Date())
}

export function cachedServiceCard(name: string): ServiceCardModel | null {
    const key = name.trim().toLowerCase()
    if (!key) return null
    const matches = items.value.filter((item) => item.serviceName.toLowerCase() === key)
    return matches.find((item) => item.listening === true) ?? matches[0] ?? null
}

export function useServiceInfo() {
    const { fetchAdmin } = useAdminApi()
    const { sessionRejected } = useAuth()
    const { showServerError, showRequestFailed } = useToast()

    async function fetchDeploys(envs: string[] = ['prod']) {
        const wanted = [...new Set(envs.map((env) => env.trim().toLowerCase()).filter(Boolean))]
        const seq = ++requestSeq
        const hasCachedList = items.value.length > 0
        if (!wanted.length) {
            items.value = []
            lastUpdateTime.value = new Date()
            isLoading.value = false
            isRefreshing.value = false
            hasLoadError.value = false
            return
        }
        if (hasCachedList) isRefreshing.value = true
        else isLoading.value = true
        hasLoadError.value = false
        try {
            const { remember } = useEnvironmentFilter()
            const responses = await Promise.all(wanted.map((env) => fetchAdmin('/deploy/search', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ filter: { env } }),
            })))
            if (seq !== requestSeq) return
            const parsed = await Promise.all(responses.map(async (response) => {
                const json = await response.json().catch(() => ({}))
                return { response, json }
            }))
            if (seq !== requestSeq) return
            const denied = parsed.find(({ response, json }) => response.status === 403 || json?.error?.reason === 'ERRCODE_ACCESS_DENIED')
            if (denied) {
                const msg = denied.json?.error?.message ?? 'Access denied'
                const reason = denied.json?.error?.reason
                showServerError(msg, reason ? `Code: ${reason}` : undefined)
                sessionRejected(denied.response, denied.json)
                return
            }
            const failed = parsed.find(({ response, json }) => !response.ok || json?.error)
            if (failed) {
                const msg = failed.json?.error?.message ?? `Error ${failed.response.status}`
                const reason = failed.json?.error?.reason
                showServerError(msg, reason ? `Code: ${reason}` : undefined)
                hasLoadError.value = true
                return
            }
            const seen = new Set<string>()
            const next: ServiceCardModel[] = []
            const discovered: string[] = []
            let index = 0
            parsed.forEach(({ json }) => {
                const payload = json?.result ?? json
                if (payload && typeof payload === 'object' && Array.isArray((payload as { envs?: unknown }).envs)) {
                    discovered.push(...((payload as { envs: string[] }).envs))
                }
                extractDeploys(payload).forEach((raw) => {
                    const card = toServiceCard(raw, index)
                    index += 1
                    if (seen.has(card.key)) return
                    seen.add(card.key)
                    next.push(card)
                    if (card.env) discovered.push(card.env)
                })
            })
            remember(discovered)
            const updatedAt = new Date()
            items.value = next
            lastUpdateTime.value = updatedAt
            writeListCache(next, updatedAt)
        } catch (e) {
            if (seq !== requestSeq) return
            hasLoadError.value = true
            showRequestFailed('Failed to load services', e)
        } finally {
            if (seq === requestSeq) {
                isLoading.value = false
                isRefreshing.value = false
            }
        }
    }

    return {
        items,
        isLoading,
        isRefreshing,
        hasLoadError,
        lastUpdateTime,
        fetchDeploys,
        refreshMs: REFRESH_MS,
    }
}
