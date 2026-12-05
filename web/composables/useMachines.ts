export type MachineVolume = {
    total: number | null
    used: number | null
    available: number | null
}

export type MachineLoad = {
    '1min': number | null
    '5min': number | null
    '15min': number | null
}

export type MachineCpu = {
    model: string
    cores: number | null
    state: string
    temperature_c: string
    uptime_seconds: number | null
    processes: number | null
    load: MachineLoad
}

export type MachineProcess = {
    command: string
    user: string
    pid: number | null
    cpu_percent: number | null
    mem_percent: number | null
}

export type MachinePerson = {
    id: number | null
    username: string
    name: string
    email: string
    telegram_username: string
    role: string
    has_avatar: boolean
}

export type MachineCard = {
    ip: string
    name: string
    description: string
    env: string
    category: string
    agent_port: number | null
    agent_username: string
    agent_password_set: boolean
    healthcheck_enabled: boolean
    reachable: boolean
    connection_error: string
    hostname: string
    ram: MachineVolume | null
    disk: MachineVolume | null
    cpu: MachineCpu | null
    processes: MachineProcess[]
    team: MachinePerson[]
}

function asText(value: unknown): string {
    if (typeof value === 'string') return value.trim()
    if (typeof value === 'number' && Number.isFinite(value)) return String(value)
    return ''
}

function asNum(value: unknown): number | null {
    if (typeof value === 'number' && Number.isFinite(value)) return value
    if (typeof value === 'string' && value.trim() && Number.isFinite(Number(value))) return Number(value)
    return null
}

function volume(raw: unknown): MachineVolume | null {
    if (!raw || typeof raw !== 'object') return null
    const row = raw as Record<string, unknown>
    const total = asNum(row.total)
    const used = asNum(row.used)
    if (total == null && used == null) return null
    return { total, used, available: asNum(row.available) }
}

function person(raw: unknown): MachinePerson {
    const row = raw && typeof raw === 'object' ? raw as Record<string, unknown> : {}
    return {
        id: asNum(row.id),
        username: asText(row.username),
        name: asText(row.name),
        email: asText(row.email),
        telegram_username: asText(row.telegram_username),
        role: asText(row.role),
        has_avatar: row.has_avatar === true,
    }
}

export function toMachineCard(raw: unknown): MachineCard | null {
    if (!raw || typeof raw !== 'object') return null
    const row = raw as Record<string, unknown>
    const ip = asText(row.ip)
    if (!ip) return null
    const cpuRaw = row.cpu && typeof row.cpu === 'object' ? row.cpu as Record<string, unknown> : null
    const loadRaw = cpuRaw?.load && typeof cpuRaw.load === 'object' ? cpuRaw.load as Record<string, unknown> : {}
    const processes = Array.isArray(row.processes) ? row.processes : []
    const team = Array.isArray(row.team) ? row.team : []
    return {
        ip,
        name: asText(row.name),
        description: asText(row.description),
        env: asText(row.env),
        category: asText(row.category),
        agent_port: asNum(row.agent_port),
        agent_username: asText(row.agent_username),
        agent_password_set: row.agent_password_set === true,
        healthcheck_enabled: row.healthcheck_enabled !== false,
        reachable: row.reachable === true,
        connection_error: asText(row.connection_error),
        hostname: asText(row.hostname),
        ram: volume(row.ram),
        disk: volume(row.disk),
        cpu: cpuRaw ? {
            model: asText(cpuRaw.model),
            cores: asNum(cpuRaw.cores),
            state: asText(cpuRaw.state),
            temperature_c: asText(cpuRaw.temperature_c),
            uptime_seconds: asNum(cpuRaw.uptime_seconds),
            processes: asNum(cpuRaw.processes),
            load: {
                '1min': asNum(loadRaw['1min']),
                '5min': asNum(loadRaw['5min']),
                '15min': asNum(loadRaw['15min']),
            },
        } : null,
        processes: processes.map((item) => {
            const proc = item && typeof item === 'object' ? item as Record<string, unknown> : {}
            return {
                command: asText(proc.command),
                user: asText(proc.user),
                pid: asNum(proc.pid),
                cpu_percent: asNum(proc.cpu_percent),
                mem_percent: asNum(proc.mem_percent),
            }
        }).filter((item) => item.command),
        team: team.map(person),
    }
}

export function usedPercent(volume: MachineVolume | null): number | null {
    if (!volume || volume.total == null || volume.total <= 0 || volume.used == null) return null
    return Math.max(0, Math.min(100, (volume.used / volume.total) * 100))
}

export function formatKb(kb: number | null): string {
    if (kb == null || !Number.isFinite(kb)) return '—'
    const gb = kb / 1024 / 1024
    if (gb >= 1) return `${gb.toFixed(gb >= 10 ? 0 : 1)} GB`
    return `${Math.max(0, Math.round(kb / 1024))} MB`
}

export function formatUptime(seconds: number | null): string {
    if (seconds == null || !Number.isFinite(seconds) || seconds < 0) return '—'
    const days = Math.floor(seconds / 86400)
    const hours = Math.floor((seconds % 86400) / 3600)
    const minutes = Math.floor((seconds % 3600) / 60)
    if (days > 0) return `${days}d ${hours}h`
    if (hours > 0) return `${hours}h ${minutes}m`
    return `${minutes}m`
}

export function formatLoad(load: MachineLoad | undefined): string {
    if (!load) return '—'
    const parts = [load['1min'], load['5min'], load['15min']].map((value) => (
        value == null ? '—' : value.toFixed(2)
    ))
    return parts.join('  ')
}

const MACHINES_CACHE_KEY = 'allgreen-machines-list'

function readMachinesCache(): MachineCard[] {
    if (!import.meta.client) return []
    try {
        const raw = sessionStorage.getItem(MACHINES_CACHE_KEY)
        if (!raw) return []
        const parsed = JSON.parse(raw) as unknown
        if (!Array.isArray(parsed)) return []
        return parsed.map(toMachineCard).filter((item): item is MachineCard => !!item)
    } catch {
        return []
    }
}

function writeMachinesCache(items: MachineCard[]) {
    if (!import.meta.client) return
    try {
        sessionStorage.setItem(MACHINES_CACHE_KEY, JSON.stringify(items))
    } catch {
        /* quota or private mode — the list stays in memory */
    }
}

const machines = ref<MachineCard[]>(readMachinesCache())

function storeMachines(next: MachineCard[]) {
    machines.value = next
    writeMachinesCache(next)
}

/** Keep the last server picture, replacing one row when its address changes. */
export function rememberMachine(card: MachineCard, previousIp = card.ip) {
    const list = machines.value.slice()
    const index = list.findIndex((item) => item.ip === previousIp || item.ip === card.ip)
    if (index >= 0) list[index] = card
    else list.push(card)
    storeMachines(list)
}

export function useMachines() {
    const { fetchAdmin } = useAdminApi()
    const { sessionRejected } = useAuth()
    const { showServerError, showRequestFailed } = useToast()

    async function readPayload(response: Response): Promise<unknown> {
        const json = await response.json().catch(() => ({}))
        if (response.status === 403 || json?.error?.reason === 'ERRCODE_ACCESS_DENIED') {
            const msg = json?.error?.message ?? 'Access denied'
            const reason = json?.error?.reason
            showServerError(msg, reason ? `Code: ${reason}` : undefined)
            sessionRejected(response, json)
            throw new Error(msg)
        }
        if (!response.ok || json?.error) {
            const msg = json?.error?.message ?? `Error ${response.status}`
            const reason = json?.error?.reason
            showServerError(msg, reason ? `Code: ${reason}` : undefined)
            throw new Error(msg)
        }
        return json?.result ?? json
    }

    async function loadMachines(ip?: string): Promise<MachineCard[]> {
        const response = await fetchAdmin('/machine/overview', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(ip ? { ip } : {}),
        })
        const payload = await readPayload(response)
        const rows = (Array.isArray(payload) ? payload : [])
            .map(toMachineCard)
            .filter((item): item is MachineCard => !!item)
        if (ip) {
            if (rows[0]) rememberMachine(rows[0], ip)
        } else {
            storeMachines(rows)
        }
        return rows
    }

    async function reboot(ip: string): Promise<string> {
        const response = await fetchAdmin('/machine/reboot', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ ip }),
        })
        const payload = await readPayload(response)
        if (payload && typeof payload === 'object') {
            const note = asText((payload as Record<string, unknown>).note)
            if (note) return note
        }
        return 'Reboot requested. The machine will drop off until it comes back.'
    }

    async function saveMachine(body: {
        original_ip: string
        ip: string
        name: string
        description: string
        env: string
        category: string
        agent_port: string
        agent_username: string
        agent_password: string
        clear_agent_password?: boolean
        healthcheck_enabled?: boolean
    }): Promise<void> {
        const response = await fetchAdmin('/machine/save', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
        })
        await readPayload(response)
    }

    return { machines, loadMachines, reboot, saveMachine, showRequestFailed }
}
