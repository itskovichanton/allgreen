import type { DeployInfo, DeployService, DutyRole } from '~/types/deploy'
import { cachedServiceCard, extractDeploys, isPortListening, machineAddress, matchesMachine, rememberServiceHealth, type ServiceCardModel } from '~/composables/useServiceInfo'

export type ServiceAction = 'restart' | 'stop' | 'start'

const ACTION_FAILED_TITLE: Record<ServiceAction, string> = {
    restart: 'Failed to restart service',
    stop: 'Failed to stop service',
    start: 'Failed to start service',
}

export type ServiceDetail = {
    serviceName: string
    title: string
    displayName: string
    description: string
    group: string
    category: string
    categoryCode: string
    env: string
    serviceType: string
    author: string
    createdAt: string
    repoUrl: string
    sentryUrl: string
    adminUrl: string
    systemdName: string
    machine: string
    machineName: string
    longread: string
    tags: string
    port: string
    portStatus: string
    listening: boolean | null
    pid: string
    lastStart: string
    runStatus: string
    runActive: string
    runLoad: string
    team: TeamMemberCard[]
    teamLoaded: boolean
    serviceId: number | null
    healthcheckEnabled: boolean
    duty: ServiceDutyInfo | null
    /** When the card was last pulled from the service's allgreen/info.yml. Empty — never. */
    infoSyncedAt: string
}

export type { DutyRole }

export type ServiceDutyOfficer = {
    userId: number
    role: DutyRole
    since: string
    assignedBy: string
}

export type ServiceDutyInfo = {
    /** The primary officer; null when only backups are on duty. */
    userId: number | null
    since: string
    assignedBy: string
    officers: ServiceDutyOfficer[]
}

export type ServiceFile = {
    name: string
    size: number
    title: string
}

export type ServiceLink = {
    title: string
    url: string
}

/** Someone to ask about the service. Not an Allgreen account. */
export type ServiceContact = {
    name: string
    description: string
    telegram: string
}

/** A chat where the service is discussed. */
export type ServiceWorkgroup = {
    title: string
    telegram: string
}

export type InfoSyncMode = 'soft' | 'hard'

export type TeamMemberCard = {
    userId: number | null
    hasAvatar: boolean
    name: string
    role: string
    serviceRole: string
    email: string
    additionalContact: string
    telegramUsername: string
    onDuty: boolean
    dutyRole: DutyRole | ''
    canTakeDuty: boolean
}

function dutyRole(value: unknown): DutyRole | '' {
    return value === 'primary' || value === 'backup' ? value : ''
}

function text(value: unknown): string {
    if (typeof value === 'string') return value.trim()
    if (typeof value === 'number' && Number.isFinite(value)) return String(value)
    return ''
}

export function isPlaceholderRepo(url: string): boolean {
    return url.trim().toLowerCase().startsWith('deploy://')
}

function asId(value: unknown): number | null {
    if (typeof value === 'number' && Number.isInteger(value) && value > 0) return value
    if (typeof value === 'string' && /^\d+$/.test(value.trim())) {
        const id = Number(value.trim())
        return Number.isSafeInteger(id) && id > 0 ? id : null
    }
    return null
}

function parseTeam(value: unknown): TeamMemberCard[] {
    if (!Array.isArray(value)) return []
    const members: TeamMemberCard[] = []
    for (const item of value) {
        if (!item || typeof item !== 'object') continue
        const record = item as Record<string, unknown>
        const account = record.account && typeof record.account === 'object'
            ? record.account as Record<string, unknown>
            : {}
        const member: TeamMemberCard = {
            userId: typeof account.id === 'number' && Number.isFinite(account.id) ? account.id : null,
            hasAvatar: record.has_avatar === true,
            name: text(account.name),
            role: text(account.role),
            serviceRole: text(record.service_role),
            email: text(record.email) || text(account.email),
            additionalContact: text(record.additional_contact) || text(account.additional_contact),
            telegramUsername: text(record.telegram_username) || text(account.telegram_username),
            onDuty: record.on_duty === true,
            dutyRole: record.on_duty === true ? (dutyRole(record.duty_role) || 'primary') : '',
            canTakeDuty: record.can_take_duty === true,
        }
        if (member.name || member.role || member.serviceRole || member.email || member.additionalContact || member.telegramUsername) {
            members.push(member)
        }
    }
    return members
}

function parseDuty(value: unknown): ServiceDutyInfo | null {
    if (!value || typeof value !== 'object') return null
    const record = value as Record<string, unknown>
    const userId = typeof record.user_id === 'number' && Number.isFinite(record.user_id) ? record.user_id : null
    const officers: ServiceDutyOfficer[] = []
    for (const item of Array.isArray(record.officers) ? record.officers : []) {
        if (!item || typeof item !== 'object') continue
        const row = item as Record<string, unknown>
        const id = asId(row.user_id)
        const role = dutyRole(row.role)
        if (id == null || !role) continue
        officers.push({ userId: id, role, since: text(row.since), assignedBy: text(row.assigned_by) })
    }
    if (!officers.length && userId != null) {
        officers.push({ userId, role: 'primary', since: text(record.since), assignedBy: text(record.assigned_by) })
    }
    if (userId == null && !officers.length) return null
    return {
        userId,
        since: text(record.since),
        assignedBy: text(record.assigned_by),
        officers,
    }
}

function parseLinks(value: unknown): ServiceLink[] {
    if (!Array.isArray(value)) return []
    const links: ServiceLink[] = []
    for (const item of value) {
        if (!item || typeof item !== 'object') continue
        const record = item as Record<string, unknown>
        const title = text(record.title)
        const url = text(record.url)
        if (!title || !/^https?:\/\//i.test(url)) continue
        links.push({ title, url })
    }
    return links
}

function parseFiles(value: unknown): ServiceFile[] {
    if (!Array.isArray(value)) return []
    const files: ServiceFile[] = []
    for (const item of value) {
        if (!item || typeof item !== 'object') continue
        const name = text((item as Record<string, unknown>).name)
        if (!name || name.startsWith('/') || name.split('/').some((part) => !part || part === '.' || part === '..')) continue
        const sizeRaw = (item as Record<string, unknown>).size
        const size = typeof sizeRaw === 'number' && Number.isFinite(sizeRaw) ? sizeRaw : 0
        files.push({ name, size, title: text((item as Record<string, unknown>).title) })
    }
    return files
}

function parseContacts(value: unknown): ServiceContact[] {
    if (!Array.isArray(value)) return []
    const contacts: ServiceContact[] = []
    for (const item of value) {
        if (!item || typeof item !== 'object') continue
        const record = item as Record<string, unknown>
        const name = text(record.name)
        if (!name) continue
        contacts.push({ name, description: text(record.description), telegram: text(record.telegram) })
    }
    return contacts
}

function parseWorkgroups(value: unknown): ServiceWorkgroup[] {
    if (!Array.isArray(value)) return []
    const workgroups: ServiceWorkgroup[] = []
    for (const item of value) {
        if (!item || typeof item !== 'object') continue
        const record = item as Record<string, unknown>
        const title = text(record.title)
        if (!title) continue
        workgroups.push({ title, telegram: text(record.telegram) })
    }
    return workgroups
}

function asService(value: unknown): DeployService | null {
    if (!value || typeof value !== 'object') return null
    return value as DeployService
}

function pickService(data: unknown, name: string): DeployService | null {
    if (Array.isArray(data)) {
        const services = data.map(asService).filter((item): item is DeployService => Boolean(item))
        return services.find((item) => text(item.name).toLowerCase() === name.toLowerCase()) ?? services[0] ?? null
    }
    if (!data || typeof data !== 'object') return null
    const record = data as Record<string, unknown>
    if (Array.isArray(record.services)) return pickService(record.services, name)
    if ('name' in record || 'longread' in record || 'title' in record) return asService(data)
    return null
}

function buildDetail(name: string, deploy: DeployInfo | null, service: DeployService | null): ServiceDetail {
    const merged = service ?? deploy?.service ?? null
    const title = text(merged?.title) || text(deploy?.name) || name
    const serviceName = text(deploy?.name) || text(merged?.name) || name
    const portStatus = text(deploy?.port_status)
    const address = machineAddress(deploy?.machine)
    return {
        serviceName,
        title,
        displayName: serviceName && serviceName !== title ? serviceName : '',
        description: text(merged?.description),
        group: text(merged?.group?.name),
        category: text(merged?.category?.name),
        categoryCode: text(merged?.category?.strid).toLowerCase(),
        env: text(deploy?.env),
        serviceType: text(deploy?.service_type),
        author: text(deploy?.author),
        createdAt: text(merged?.created_at),
        repoUrl: text(merged?.repo_url),
        sentryUrl: '',
        adminUrl: text(deploy?.internal_url) || text(deploy?.url),
        systemdName: text(deploy?.systemd_name),
        machine: address.ip || address.name,
        machineName: address.name,
        longread: text(merged?.longread),
        tags: Array.isArray(merged?.tags) ? merged.tags.map((tag) => text(tag)).filter(Boolean).join(', ') : '',
        port: text(deploy?.port),
        portStatus,
        listening: isPortListening(portStatus),
        pid: text(deploy?.pid),
        lastStart: text(deploy?.last_start),
        runStatus: text(deploy?.status),
        runActive: text(deploy?.active),
        runLoad: text(deploy?.load),
        team: parseTeam(service?.team ?? deploy?.service?.team ?? deploy?.team),
        teamLoaded: true,
        serviceId: asId(merged?.id) ?? asId(deploy?.service?.id) ?? asId(service?.id),
        healthcheckEnabled: deploy ? deploy.healthcheck_enabled !== false : true,
        duty: parseDuty(service?.duty ?? merged?.duty),
        infoSyncedAt: text(merged?.info_synced_at),
    }
}

const detailByName = new Map<string, ServiceDetail>()

function detailKey(name: string, machine = '') {
    return `${name.trim().toLowerCase()}\n${machine.trim().toLowerCase()}`
}

function detailFromCard(card: ServiceCardModel): ServiceDetail {
    return {
        serviceName: card.serviceName,
        title: card.title,
        displayName: card.name,
        description: card.description,
        group: card.group,
        category: card.category,
        categoryCode: card.categoryCode,
        env: card.env,
        serviceType: card.serviceType,
        author: card.author,
        createdAt: '',
        repoUrl: '',
        sentryUrl: '',
        adminUrl: card.url,
        systemdName: card.systemdName,
        machine: card.machine,
        machineName: card.machineName || '',
        longread: '',
        tags: '',
        port: card.port,
        portStatus: card.portStatus,
        listening: card.listening,
        pid: '',
        lastStart: '',
        runStatus: '',
        runActive: '',
        runLoad: '',
        team: [],
        teamLoaded: false,
        serviceId: null,
        healthcheckEnabled: card.healthcheckEnabled !== false,
        duty: null,
        infoSyncedAt: '',
    }
}

function cachedDetail(name: string, machine = ''): ServiceDetail | null {
    const key = name.trim().toLowerCase()
    if (!key) return null
    return detailByName.get(detailKey(name, machine)) ?? null
}

function pickDeploy(matched: DeployInfo[], machine: string): DeployInfo | null {
    const host = machine.trim().toLowerCase()
    const pool = host
        ? matched.filter((item) => {
            const address = machineAddress(item.machine)
            return matchesMachine(address.ip, address.name, host)
        })
        : matched
    return pool.find((item) => isPortListening(text(item.port_status)) === true) ?? pool[0] ?? null
}

export function useServiceDetail(serviceName: Ref<string>, machine: Ref<string>) {
    const { fetchAdmin } = useAdminApi()
    const { sessionRejected } = useAuth()
    const { showServerError, showRequestFailed } = useToast()

    const detail = ref<ServiceDetail | null>(null)
    const files = ref<ServiceFile[]>([])
    const links = ref<ServiceLink[]>([])
    const contacts = ref<ServiceContact[]>([])
    const workgroups = ref<ServiceWorkgroup[]>([])
    const downloading = ref<string | null>(null)
    const syncing = ref<InfoSyncMode | null>(null)
    const isLoading = ref(false)
    const isRefreshing = ref(false)
    const hasLoadError = ref(false)
    const notFound = ref(false)
    const pendingAction = ref<ServiceAction | null>(null)

    let requestSeq = 0

    async function readJson(response: Response): Promise<Record<string, unknown>> {
        const json = await response.json().catch(() => ({}))
        if (response.status === 403 || json?.error?.reason === 'ERRCODE_ACCESS_DENIED') {
            showServerError(json?.error?.message, json?.error?.reason ?? 'Access denied')
            sessionRejected(response, json)
            throw new Error('access-denied')
        }
        if (!response.ok || json?.error) {
            const msg = (json?.error?.message || json?.error?.reason || `Error ${response.status}`) as string
            showServerError(json?.error?.message, json?.error?.reason ?? `Error ${response.status}`)
            const handled = new Error(msg)
            handled.name = 'HandledApiError'
            throw handled
        }
        return json
    }

    function sameDeploy(current: ServiceDetail | null, name: string, host: string) {
        if (!current) return false
        if (current.serviceName.trim().toLowerCase() !== name.toLowerCase()) return false
        if (!host) return true
        return matchesMachine(current.machine, current.machineName, host)
    }

    function primeFromCache(name: string, host: string) {
        const known = cachedDetail(name, host) ?? (() => {
            const card = cachedServiceCard(name, host)
            return card ? detailFromCard(card) : null
        })()
        if (known) {
            if (!sameDeploy(detail.value, name, host)) detail.value = known
            notFound.value = false
            return
        }
        if (detail.value && !sameDeploy(detail.value, name, host)) detail.value = null
    }

    async function load() {
        const name = serviceName.value.trim()
        const host = machine.value.trim()
        const seq = ++requestSeq
        if (!name) {
            detail.value = null
            files.value = []
            links.value = []
            contacts.value = []
            workgroups.value = []
            notFound.value = true
            isLoading.value = false
            isRefreshing.value = false
            return
        }
        primeFromCache(name, host)
        if (!sameDeploy(detail.value, name, host)) {
            files.value = []
            links.value = []
            contacts.value = []
            workgroups.value = []
        }
        const silent = Boolean(detail.value)
        isRefreshing.value = silent
        if (!silent) {
            isLoading.value = true
            hasLoadError.value = false
            notFound.value = false
        }
        const deployFilter: Record<string, unknown> = { name }
        if (/^\d{1,3}(?:\.\d{1,3}){3}$/.test(host)) deployFilter.machine = { ip: host }
        const deployTask = fetchAdmin('/deploy/search', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ filter: deployFilter }),
        })
        const serviceTask = fetchAdmin('/service/search', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name, short: false }),
        })
        const filesTask = fetchAdmin(`/service/files?${new URLSearchParams({ service: name })}`)
        const linksTask = fetchAdmin(`/service/links?${new URLSearchParams({ service: name })}`)
        void filesTask.catch(() => {})
        void linksTask.catch(() => {})

        const remember = (next: ServiceDetail) => {
            detail.value = next
            const keys = new Set<string>()
            if (host) keys.add(host)
            if (next.machine) keys.add(next.machine)
            if (next.machineName) keys.add(next.machineName)
            if (!keys.size) keys.add('')
            for (const key of keys) detailByName.set(detailKey(name, key), next)
            notFound.value = false
            hasLoadError.value = false
            isLoading.value = false
            isRefreshing.value = true
        }

        try {
            let service: DeployService | null = null
            try {
                const serviceResponse = await serviceTask
                if (seq !== requestSeq) return
                const serviceJson = await readJson(serviceResponse)
                service = pickService(serviceJson?.result ?? serviceJson, name)
                contacts.value = parseContacts(service?.contacts)
                workgroups.value = parseWorkgroups(service?.workgroups)
                if (service) {
                    const next = buildDetail(name, null, service)
                    const prev = detail.value
                    if (sameDeploy(prev, name, host)) {
                        next.env = prev.env || next.env
                        next.serviceType = prev.serviceType || next.serviceType
                        next.author = prev.author || next.author
                        next.adminUrl = prev.adminUrl || next.adminUrl
                        next.systemdName = prev.systemdName
                        next.machine = prev.machine
                        next.machineName = prev.machineName
                        next.port = prev.port
                        next.portStatus = prev.portStatus
                        next.listening = prev.listening
                        next.pid = prev.pid
                        next.lastStart = prev.lastStart
                        next.runStatus = prev.runStatus
                        next.runActive = prev.runActive
                        next.runLoad = prev.runLoad
                        next.healthcheckEnabled = prev.healthcheckEnabled
                    }
                    if (host && !matchesMachine(next.machine, next.machineName, host)) {
                        if (/^\d{1,3}(?:\.\d{1,3}){3}$/.test(host)) next.machine = host
                        else next.machineName = host
                    }
                    remember(next)
                }
            } catch (e) {
                if (e instanceof Error && e.message === 'access-denied') throw e
            }
            if (seq !== requestSeq) return

            const deployResponse = await deployTask
            if (seq !== requestSeq) return
            const deployJson = await readJson(deployResponse)
            if (seq !== requestSeq) return
            const matched = extractDeploys(deployJson?.result ?? deployJson).filter((item) => {
                const itemName = text(item.name) || text(item.service?.name)
                return itemName.toLowerCase() === name.toLowerCase()
            })
            const deploy = pickDeploy(matched, host)
            if (deploy) {
                remember(buildDetail(name, deploy, service))
            } else if (!service && !detail.value) {
                detail.value = null
                files.value = []
                links.value = []
                contacts.value = []
                workgroups.value = []
                notFound.value = true
                detailByName.delete(detailKey(name, host))
                return
            } else if (service && !sameDeploy(detail.value, name, host)) {
                const next = buildDetail(name, null, service)
                if (host && /^\d{1,3}(?:\.\d{1,3}){3}$/.test(host)) next.machine = host
                else if (host) next.machineName = host
                remember(next)
            }

            try {
                const filesResponse = await filesTask
                if (seq !== requestSeq) return
                const filesJson = await readJson(filesResponse)
                if (seq !== requestSeq) return
                files.value = parseFiles(filesJson?.result ?? filesJson)
            } catch (e) {
                if (e instanceof Error && e.message === 'access-denied') throw e
            }

            try {
                const linksResponse = await linksTask
                if (seq !== requestSeq) return
                const linksJson = await readJson(linksResponse)
                if (seq !== requestSeq) return
                links.value = parseLinks(linksJson?.result ?? linksJson)
            } catch (e) {
                if (e instanceof Error && e.message === 'access-denied') throw e
            }
        } catch (e) {
            if (seq !== requestSeq) return
            if (e instanceof Error && e.message === 'access-denied') return
            if (detail.value) return
            hasLoadError.value = true
            if (!(e instanceof Error) || e.name !== 'HandledApiError') {
                showRequestFailed('Failed to load service', e)
            }
        } finally {
            if (seq === requestSeq) {
                isLoading.value = false
                isRefreshing.value = false
            }
        }
    }

    async function runAction(action: ServiceAction) {
        if (pendingAction.value) return
        const current = detail.value
        const deployName = current?.systemdName.trim() ?? ''
        const machine = current?.machine.trim() ?? ''
        if (!deployName || !machine) {
            showServerError('Missing OS unit or machine')
            return
        }
        pendingAction.value = action
        try {
            const params = new URLSearchParams({ deploy_name: deployName, machine })
            const response = await fetchAdmin(`/deploy/${action}?${params}`)
            await readJson(response)
            await load()
        } catch (e) {
            if (e instanceof Error && (e.message === 'access-denied' || e.name === 'HandledApiError')) return
            showRequestFailed(ACTION_FAILED_TITLE[action], e)
        } finally {
            pendingAction.value = null
        }
    }

    async function downloadFile(name: string) {
        const service = serviceName.value.trim()
        const fileName = name.trim()
        if (!service || !fileName || downloading.value) return
        downloading.value = fileName
        try {
            const response = await fetchAdmin(`/service/files/download?${new URLSearchParams({ service, name: fileName })}`)
            if (!response.ok) {
                await readJson(response)
                return
            }
            const blob = await response.blob()
            const url = URL.createObjectURL(blob)
            const link = document.createElement('a')
            link.href = url
            link.download = fileName.split('/').pop() || fileName
            document.body.appendChild(link)
            link.click()
            link.remove()
            URL.revokeObjectURL(url)
        } catch (e) {
            if (e instanceof Error && (e.message === 'access-denied' || e.name === 'HandledApiError')) return
            showRequestFailed('Failed to download file', e)
        } finally {
            downloading.value = null
        }
    }

    async function ensureCatalog(): Promise<number | null> {
        const current = detail.value
        if (current?.serviceId) return current.serviceId
        const name = serviceName.value.trim()
        if (!name) return null
        const title = current?.title.trim() || name
        const repo = current?.repoUrl.trim() || `deploy://${name}`
        const response = await fetchAdmin('/service/update', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                name,
                title,
                description: current?.description || '',
                repo_url: repo,
                longread: current?.longread || '',
                tags: (current?.tags || '').split(',').map((tag) => tag.trim()).filter(Boolean),
            }),
        })
        await readJson(response)
        await load()
        return detail.value?.serviceId ?? null
    }

    async function saveInfo(input: { title: string; description: string; repoUrl: string; longread: string; tags: string }) {
        const name = serviceName.value.trim()
        if (!name) return
        const tags = input.tags.split(',').map((tag) => tag.trim()).filter(Boolean)
        const response = await fetchAdmin('/service/update', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                name,
                title: input.title,
                description: input.description,
                repo_url: input.repoUrl,
                longread: input.longread,
                tags,
            }),
        })
        await readJson(response)
        await load()
    }

    async function saveLinks(items: ServiceLink[]) {
        const name = serviceName.value.trim()
        if (!name) return
        const links = items.map((item) => ({
            title: item.title.trim(),
            url: item.url.trim(),
        })).filter((item) => item.title || item.url)
        const incomplete = links.find((item) => !item.title || !item.url)
        if (incomplete) {
            showServerError('Each link needs a title and a URL')
            const handled = new Error('Each link needs a title and a URL')
            handled.name = 'HandledApiError'
            throw handled
        }
        const response = await fetchAdmin('/service/links', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name, links }),
        })
        await readJson(response)
        await load()
    }

    function rejectDraft(message: string): never {
        showServerError(message)
        const handled = new Error(message)
        handled.name = 'HandledApiError'
        throw handled
    }

    async function saveContacts(items: ServiceContact[]) {
        const name = serviceName.value.trim()
        if (!name) return
        const rows = items.map((item) => ({
            name: item.name.trim(),
            description: item.description.trim(),
            telegram: item.telegram.trim().replace(/^@+/, ''),
        })).filter((item) => item.name || item.description || item.telegram)
        if (rows.some((item) => !item.name)) rejectDraft('Each contact needs a name')
        const response = await fetchAdmin('/service/contacts', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name, contacts: rows }),
        })
        const json = await readJson(response)
        contacts.value = parseContacts(json?.result ?? json)
    }

    async function saveWorkgroups(items: ServiceWorkgroup[]) {
        const name = serviceName.value.trim()
        if (!name) return
        const rows = items.map((item) => ({
            title: item.title.trim(),
            telegram: item.telegram.trim(),
        })).filter((item) => item.title || item.telegram)
        if (rows.some((item) => !item.title)) rejectDraft('Each workgroup needs a title')
        const response = await fetchAdmin('/service/workgroups', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name, workgroups: rows }),
        })
        const json = await readJson(response)
        workgroups.value = parseWorkgroups(json?.result ?? json)
    }

    /** serviceapi pulls allgreen/info.yml and the files from the deploy, then the card is reloaded. */
    async function syncInfo(mode: InfoSyncMode): Promise<Record<string, unknown> | null> {
        const name = serviceName.value.trim()
        if (!name || syncing.value) return null
        syncing.value = mode
        try {
            const response = await fetchAdmin('/service/info-sync', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ service: name, mode }),
            }, 600_000)
            const json = await readJson(response)
            await load()
            const result = json?.result ?? json
            return result && typeof result === 'object' ? result as Record<string, unknown> : {}
        } catch (e) {
            if (e instanceof Error && (e.message === 'access-denied' || e.name === 'HandledApiError')) return null
            showRequestFailed('Failed to sync service info', e)
            return null
        } finally {
            syncing.value = null
        }
    }

    async function setHealthcheck(enabled: boolean) {
        const current = detail.value
        const unit = current?.systemdName.trim() ?? ''
        if (!current || !unit) {
            showServerError('Missing OS unit')
            return
        }
        const machineIp = /^\d{1,3}(?:\.\d{1,3}){3}$/.test(current.machine) ? current.machine : ''
        const response = await fetchAdmin('/service/healthcheck', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                service: unit,
                enabled,
                machine_ips: machineIp ? [machineIp] : [],
            }),
        })
        await readJson(response)
        const next = { ...current, healthcheckEnabled: enabled }
        detail.value = next
        detailByName.set(detailKey(current.serviceName, current.machine), next)
        rememberServiceHealth(unit, enabled, current.machine)
    }

    return { detail, files, links, contacts, workgroups, downloading, syncing, isLoading, isRefreshing, hasLoadError, notFound, pendingAction, load, runAction, downloadFile, saveInfo, saveLinks, saveContacts, saveWorkgroups, syncInfo, setHealthcheck, ensureCatalog }
}
