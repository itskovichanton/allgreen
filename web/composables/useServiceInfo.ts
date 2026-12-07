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
    /** Host address. Same service name on another host is a different row. */
    machine: string
    /** Catalog name of that host. The service page accepts this or the address. */
    machineName: string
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

export function machineAddress(machine: DeployInfo['machine']): { ip: string; name: string } {
    if (!machine) return { ip: '', name: '' }
    if (typeof machine === 'string') {
        const value = machine.trim()
        if (!value) return { ip: '', name: '' }
        return /^\d{1,3}(?:\.\d{1,3}){3}$/.test(value) ? { ip: value, name: '' } : { ip: '', name: value }
    }
    return { ip: asText(machine.ip), name: asText(machine.name) }
}

function machineText(machine: DeployInfo['machine']): string {
    const address = machineAddress(machine)
    return address.ip || address.name
}

export function matchesMachine(ip: string, name: string, host: string): boolean {
    const wanted = host.trim().toLowerCase()
    if (!wanted) return true
    return ip.trim().toLowerCase() === wanted || name.trim().toLowerCase() === wanted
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
    const address = machineAddress(raw.machine)
    const machine = address.ip || address.name
    const machineName = address.name
    if (machine) texts.push(machine)
    if (machineName && machineName !== machine) texts.push(machineName)

    const systemdName = asText(raw.systemd_name)
    const port = asText(raw.port)
    const identity = [systemdName || name, machine, port].filter(Boolean).join('@')
    return {
        key: identity || String(index),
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
        port,
        portStatus,
        listening: isPortListening(portStatus),
        url,
        systemdName,
        machine,
        machineName,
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

const LIST_CACHE_KEY = 'allgreen-service-info-list-v3'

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

export function rememberServiceHealth(systemdName: string, enabled: boolean, machine = '') {
    const unit = systemdName.trim()
    const host = machine.trim().toLowerCase()
    if (!unit) return
    const next = items.value.map((item) => (
        item.systemdName === unit && matchesMachine(item.machine, item.machineName || '', host)
            ? { ...item, healthcheckEnabled: enabled }
            : item
    ))
    items.value = next
    writeListCache(next, new Date())
}

export function cachedServiceCard(name: string, machine = ''): ServiceCardModel | null {
    const key = name.trim().toLowerCase()
    const host = machine.trim().toLowerCase()
    if (!key) return null
    const matches = items.value.filter((item) => item.serviceName.toLowerCase() === key)
    const onHost = host
        ? matches.filter((item) => matchesMachine(item.machine, item.machineName || '', host))
        : matches
    if (host) return onHost[0] ?? null
    return onHost.find((item) => item.listening === true) ?? onHost[0] ?? null
}

function compareText(left: string, right: string) {
    return left.localeCompare(right, 'en', { sensitivity: 'base', numeric: true })
}

/** Catalog identity only. Reachability must not move a row between refreshes. */
export function compareServiceCards(left: ServiceCardModel, right: ServiceCardModel) {
    return compareText(left.title, right.title)
        || compareText(left.serviceName, right.serviceName)
        || compareText(left.env, right.env)
        || compareText(left.machineName || '', right.machineName || '')
        || compareText(left.machine, right.machine)
        || compareText(left.port, right.port)
        || compareText(left.systemdName, right.systemdName)
        || compareText(left.key, right.key)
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
                showServerError(denied.json?.error?.message, denied.json?.error?.reason ?? 'Access denied')
                sessionRejected(denied.response, denied.json)
                return
            }
            const failed = parsed.find(({ response, json }) => !response.ok || json?.error)
            if (failed) {
                showServerError(failed.json?.error?.message, failed.json?.error?.reason ?? `Error ${failed.response.status}`)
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
            next.sort(compareServiceCards)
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
