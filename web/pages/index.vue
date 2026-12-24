<script setup lang="ts">
/**
 * Service — project monitoring with change and error tracking.
 */

import type { Project, ProjectId } from '~/types/project'
import type { ServiceHistory, ServiceHistorySnapshotFormat } from '~/types/healthHistory'
import { cardCheck, isDutyMuted, type MuteCheck } from '~/utils/dutyMute'
import { ymdInZone } from '~/utils/zonedTime'

useHead({ title: 'Health' })

const { isAuthenticated } = useAuth()
const headerChrome = useHeaderChrome()

const {
    projects,
    mutedChecks,
    isLoading,
    lastUpdateTime,
    hasLoadError,
    updatedIds,
    sortedProjects,
    getHistory,
    fetchProjects,
    fetchServiceHistory,
    fetchServiceHistorySnapshot,
    voiceAlertsEnabled,
    soundAlertsEnabled,
    errorsOnlyEnabled,
    browserNotificationsEnabled,
    setBrowserNotificationsEnabled,
} = useProjects()

const { formatTimeAgo, formatDateTime, startTickInterval } = useFormatTime()
const {
    pullDistance,
    PULL_THRESHOLD,
    setupListeners: setupPullListeners,
} = usePullToRefresh(fetchProjects)

const route = useRoute()
const router = useRouter()

const selectedProjectId = ref<ProjectId | null>(null)
const dutyByIp = ref<Record<string, string>>({})
const dutyByService = ref<Record<string, string>>({})

/** Search string (user input) */
const searchQuery = ref('')
/** Debounced search string — filter applies after typing stops */
const debouncedSearchQuery = ref('')
const searchDropdownOpen = ref(false)
const searchRowRef = ref<HTMLElement | null>(null)

const SEARCH_HISTORY_KEY = 'project-search-history'
const SEARCH_HISTORY_MAX = 10
const searchHistory = ref<string[]>([])
function loadSearchHistory() {
    if (import.meta.client) {
        try {
            const raw = localStorage.getItem(SEARCH_HISTORY_KEY)
            searchHistory.value = raw ? JSON.parse(raw) : []
        } catch {
            searchHistory.value = []
        }
    }
}
function saveSearchHistory() {
    if (import.meta.client) {
        try {
            localStorage.setItem(SEARCH_HISTORY_KEY, JSON.stringify(searchHistory.value))
        } catch {}
    }
}
function addToSearchHistory(query: string) {
    const q = query.trim()
    if (!q) return
    searchHistory.value = [q, ...searchHistory.value.filter((s) => s !== q)].slice(0, SEARCH_HISTORY_MAX)
    saveSearchHistory()
}

let searchDebounceTimer: ReturnType<typeof setTimeout> | null = null
watch(searchQuery, (v) => {
    if (searchDebounceTimer) clearTimeout(searchDebounceTimer)
    searchDebounceTimer = setTimeout(() => {
        debouncedSearchQuery.value = v
    }, 300)
})

function onSearchFocus() {
    searchDropdownOpen.value = searchHistory.value.length > 0
}
function onSearchBlur() {
    if (searchQuery.value.trim()) addToSearchHistory(searchQuery.value)
    setTimeout(() => { searchDropdownOpen.value = false }, 150)
}
function onSearchKeydown(e: KeyboardEvent) {
    if (e.key === 'Escape') {
        searchDropdownOpen.value = false
        e.preventDefault()
    }
    if (e.key === 'Enter') {
        if (searchQuery.value.trim()) addToSearchHistory(searchQuery.value)
        searchDropdownOpen.value = false
    }
}
function selectSearchHistoryItem(item: string) {
    searchQuery.value = item
    searchDropdownOpen.value = false
}

const FLAG_SRC: Record<string, string> = {
    az: '/flags/az.svg',
    kg: '/flags/kg.webp',
    kz: '/flags/kz.png',
    ru: '/flags/ru.png',
}

const selectedCategories = ref<string[]>([])

const categories = computed(() => {
    const map = new Map<string, string>()
    for (const item of sortedProjects.value) {
        const code = (item.category || '').trim().toLowerCase()
        if (!code || map.has(code)) continue
        map.set(code, code.toUpperCase())
    }
    return [...map.entries()]
        .map(([code, name]) => ({ code, name, src: FLAG_SRC[code] ?? '' }))
        .sort((a, b) => a.name.localeCompare(b.name))
})

function toggleCategory(code: string) {
    const next = new Set(selectedCategories.value)
    if (next.has(code)) next.delete(code)
    else next.add(code)
    selectedCategories.value = [...next]
}

/** Project list: every query word must appear in project.name or project.message (order and case ignored) */
const filteredProjects = computed(() => {
    const source = errorsOnlyEnabled.value
        ? sortedProjects.value.filter((p) => p.hasError || p.hasWarning)
        : sortedProjects.value
    const chosen = new Set(selectedCategories.value)
    const q = debouncedSearchQuery.value.trim().toLowerCase()
    const words = q ? q.split(/\s+/).filter(Boolean) : []
    const nameLower = (p: { name: string; message?: string; service?: string }) => p.name.toLowerCase()
    const messageLower = (p: { name: string; message?: string; service?: string }) => (p.message ?? '').toLowerCase()
    const serviceLower = (p: { name: string; message?: string; service?: string }) => (p.service ?? '').toLowerCase()
    return source.filter((p) => {
        const category = (p.category || '').trim().toLowerCase()
        if (chosen.size > 0 && !chosen.has(category)) return false
        if (!allowsEnvironment(p.env)) return false
        return words.every((word) => nameLower(p).includes(word) || messageLower(p).includes(word) || serviceLower(p).includes(word))
    })
})

type HealthTone = 'error' | 'warning' | 'ok'

const TONE_WORD: Record<HealthTone, string> = {
    error: 'error',
    warning: 'warning',
    ok: 'ok',
}

function cardTone(project: Project): HealthTone {
    if (project.hasError) return 'error'
    if (project.hasWarning) return 'warning'
    return 'ok'
}

function toneRank(tone: HealthTone): number {
    if (tone === 'error') return 0
    if (tone === 'warning') return 1
    return 2
}

function dutyFor(project: Project): string {
    const service = project.service?.trim().toLowerCase()
    if (service && dutyByService.value[service]) return dutyByService.value[service]
    if (project.machine_ip && dutyByIp.value[project.machine_ip]) return dutyByIp.value[project.machine_ip]
    return ''
}

function rowKey(project: Project): string {
    const service = (project.service || '').trim()
    if (!service) return 'machines'
    const category = (project.category || '').trim().toLowerCase()
    return `svc:${service.toLowerCase()}::${category}`
}

const serviceRows = computed(() => {
    const groups = new Map<string, {
        key: string
        title: string
        category: string
        serviceName: string
        kind: 'service' | 'machines'
        cards: Project[]
    }>()
    for (const project of filteredProjects.value) {
        const key = rowKey(project)
        let group = groups.get(key)
        if (!group) {
            const serviceName = (project.service || '').trim()
            group = {
                key,
                title: serviceName || 'Machines',
                category: serviceName ? (project.category || '').trim().toLowerCase() : '',
                serviceName,
                kind: serviceName ? 'service' : 'machines',
                cards: [],
            }
            groups.set(key, group)
        }
        group.cards.push(project)
    }
    return [...groups.values()]
        .map((group) => {
            const cards = [...group.cards].sort((a, b) => {
                const byTone = toneRank(cardTone(a)) - toneRank(cardTone(b))
                if (byTone) return byTone
                return (a.name || '').localeCompare(b.name || '', undefined, { sensitivity: 'base' })
            })
            const present = new Set(cards.map(cardTone))
            const tones = (['error', 'warning', 'ok'] as HealthTone[]).filter((tone) => present.has(tone))
            const duty = [...new Set(cards.map(dutyFor).filter(Boolean))].join(', ')
            return { ...group, cards, tones, duty, flag: FLAG_SRC[group.category] ?? '' }
        })
        .sort((a, b) => {
            if (a.kind !== b.kind) return a.kind === 'machines' ? 1 : -1
            const rank = (tones: HealthTone[]) => (tones.includes('error') ? 0 : tones.includes('warning') ? 1 : 2)
            const byTone = rank(a.tones) - rank(b.tones)
            if (byTone) return byTone
            return a.title.localeCompare(b.title, undefined, { sensitivity: 'base' })
        })
})

function queryService(): string {
    const value = route.query.service
    return typeof value === 'string' ? value : ''
}

const selectedKey = ref(queryService())

function selectService(key: string) {
    selectedKey.value = key
    if (queryService() === key) return
    const nextQuery = { ...route.query }
    if (key) nextQuery.service = key
    else delete nextQuery.service
    void router.replace({ query: nextQuery })
}

watch(serviceRows, (rows) => {
    if (!rows.length) {
        if (sortedProjects.value.length > 0 && selectedKey.value) selectService('')
        return
    }
    if (rows.some((row) => row.key === selectedKey.value)) return
    const fromRoute = queryService()
    if (fromRoute && rows.some((row) => row.key === fromRoute)) {
        selectedKey.value = fromRoute
        return
    }
    selectService(rows[0].key)
}, { immediate: true })

watch(() => route.query.service, (value) => {
    const key = typeof value === 'string' ? value : ''
    if (key === selectedKey.value) return
    if (!key || serviceRows.value.some((row) => row.key === key)) selectedKey.value = key
})

const selectedRow = computed(() => serviceRows.value.find((row) => row.key === selectedKey.value) || null)

const railEmpty = computed(() => {
    if (isLoading.value && sortedProjects.value.length === 0) return 'Loading…'
    if (sortedProjects.value.length === 0) return 'No health checks yet.'
    if (errorsOnlyEnabled.value) return 'No problems right now.'
    return 'No services match.'
})

function toneLabel(tones: HealthTone[]): string {
    return tones.map((tone) => TONE_WORD[tone]).join(', ')
}

const foldSignal = ref<{ n: number; open: boolean } | null>(null)

function setCardsOpen(open: boolean) {
    foldSignal.value = { n: Date.now(), open }
}

function openSelectedService() {
    const name = selectedRow.value?.serviceName
    if (!name) return
    void navigateTo(`/service-info/${encodeURIComponent(name)}`)
}

type HealthView = 'problems' | 'history'

const HEALTH_VIEW_KEY = 'health-view'
const HEALTH_VIEWS: { id: HealthView, label: string }[] = [
    { id: 'history', label: 'History' },
    { id: 'problems', label: 'Problems' },
]

const healthView = ref<HealthView>(route.query.view === 'history' ? 'history' : 'problems')

function setHealthView(next: HealthView) {
    healthView.value = next
    if (import.meta.client) {
        try {
            localStorage.setItem(HEALTH_VIEW_KEY, next)
        } catch {}
    }
    const inQuery = route.query.view === 'history'
    if ((next === 'history') === inQuery) return
    const nextQuery = { ...route.query }
    if (next === 'history') nextQuery.view = 'history'
    else delete nextQuery.view
    void router.replace({ query: nextQuery })
}

function onViewKey(event: KeyboardEvent, index: number) {
    let target = -1
    if (event.key === 'ArrowRight') target = (index + 1) % HEALTH_VIEWS.length
    else if (event.key === 'ArrowLeft') target = (index - 1 + HEALTH_VIEWS.length) % HEALTH_VIEWS.length
    if (target < 0) return
    event.preventDefault()
    setHealthView(HEALTH_VIEWS[target].id)
    document.getElementById(`health-view-${HEALTH_VIEWS[target].id}`)?.focus()
}

watch(() => route.query.view, (value) => {
    const next: HealthView = value === 'history' ? 'history' : 'problems'
    if (next === healthView.value) return
    healthView.value = next
    if (import.meta.client) {
        try {
            localStorage.setItem(HEALTH_VIEW_KEY, next)
        } catch {}
    }
})

const { resolved: timeZone } = useTimezone()

function todayDay(): string {
    return ymdInZone(new Date(), timeZone.value)
}

const historyDay = ref('')
const historyMaxDay = ref('')
const serviceHistory = ref<ServiceHistory | null>(null)
const historyLoading = ref(false)
const historyError = ref('')
let historySeq = 0

const historyTarget = computed(() => {
    const row = selectedRow.value
    if (!row) return null
    return {
        key: row.key,
        kind: row.kind,
        service: row.kind === 'machines' ? '' : row.serviceName,
        category: row.kind === 'machines' ? '' : row.category,
    }
})

async function loadServiceHistory(silent: boolean) {
    const target = historyTarget.value
    if (healthView.value !== 'history' || !target || !historyDay.value) return
    const seq = ++historySeq
    const keepVisible = Boolean(serviceHistory.value)
    if (!keepVisible) {
        historyLoading.value = true
        if (!silent) historyError.value = ''
    }
    try {
        const result = await fetchServiceHistory({
            kind: target.kind,
            service: target.service,
            category: target.category,
            day: historyDay.value,
            tz: timeZone.value,
        })
        if (seq !== historySeq) return
        serviceHistory.value = result
        historyError.value = ''
    } catch (err) {
        if (seq !== historySeq) return
        if (!silent || !serviceHistory.value) {
            historyError.value = err instanceof Error && err.message ? err.message : 'Could not load the history for this day'
        }
    } finally {
        if (seq === historySeq) historyLoading.value = false
    }
}

watch(timeZone, () => {
    if (!import.meta.client) return
    historyMaxDay.value = todayDay()
    if (historyDay.value > historyMaxDay.value) historyDay.value = historyMaxDay.value
})

watch(
    () => [healthView.value, historyTarget.value?.key, historyDay.value, timeZone.value] as const,
    () => void loadServiceHistory(false),
)

watch(lastUpdateTime, () => {
    if (healthView.value !== 'history' || !historyDay.value) return
    historyMaxDay.value = todayDay()
    if (historyDay.value === historyMaxDay.value) void loadServiceHistory(true)
})

const headerStatusText = computed(() => {
    if (isLoading.value) return 'Refreshing...'
    if (lastUpdateTime.value) return `${formatTimeAgo(lastUpdateTime.value)}`
    return '—'
})

watchEffect(() => {
    headerChrome.showStatus = true
    headerChrome.isLoading = isLoading.value
    headerChrome.hasLoadError = hasLoadError.value
    headerChrome.statusText = headerStatusText.value
})

function onBrowserNotificationsToggle(event: Event) {
    const want = (event.target as HTMLInputElement).checked
    void setBrowserNotificationsEnabled(want)
}

const { fetchAdmin } = useAdminApi()
const { can } = useAccess()
const { token } = useAuth()
const { fetchWithFailover } = useApiBaseUrl()
const { showServerError, push: pushToast } = useToast()

const checking = ref(false)
const limitsChecking = ref(false)

async function runChecks() {
    if (checking.value) return
    checking.value = true
    try {
        const response = await fetchWithFailover('/healthcheck/run', {
            method: 'POST',
            headers: {
                ...(token.value ? { Authorization: `Bearer ${token.value}` } : {}),
            },
        })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) {
            showServerError(json?.error?.message, json?.error?.reason ?? `Error ${response.status}`)
            return
        }
        pushToast({
            title: json?.result?.running
                ? 'A check is already running. The next one starts as soon as it finishes.'
                : 'Check started. Cards update as each service answers.',
            variant: 'info',
        })
    } catch (err) {
        showServerError(err instanceof Error ? err.message : 'Could not start the check')
    } finally {
        checking.value = false
    }
}

const SNAPSHOT_FORMATS: { id: ServiceHistorySnapshotFormat, label: string }[] = [
    { id: 'pdf', label: 'PDF' },
    { id: 'html', label: 'HTML' },
]

const snapshotBusy = ref<ServiceHistorySnapshotFormat | ''>('')

/** History view saves the chosen day; Problems view saves today. */
const snapshotDay = computed(() => {
    if (!historyDay.value) return ''
    return healthView.value === 'history' ? historyDay.value : historyMaxDay.value
})

const snapshotReady = computed(() => Boolean(historyTarget.value && snapshotDay.value))

const snapshotHint = computed(() => {
    if (!historyTarget.value) return 'Select a service to save its journal'
    if (!snapshotDay.value) return 'Pick a day to save its journal'
    return `Save the journal of ${selectedRow.value?.title ?? 'this service'} for ${snapshotDay.value}`
})

async function downloadSnapshot(format: ServiceHistorySnapshotFormat) {
    const target = historyTarget.value
    if (!target || snapshotBusy.value) return
    if (healthView.value !== 'history') historyMaxDay.value = todayDay()
    const day = snapshotDay.value
    if (!day) return
    snapshotBusy.value = format
    try {
        const { blob, filename } = await fetchServiceHistorySnapshot({
            kind: target.kind,
            service: target.service,
            category: target.category,
            day,
            tz: timeZone.value,
        }, format)
        const url = URL.createObjectURL(blob)
        const link = document.createElement('a')
        link.href = url
        link.download = filename
        document.body.appendChild(link)
        link.click()
        link.remove()
        setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch (err) {
        showServerError(err instanceof Error ? err.message : '', 'Could not save the snapshot')
    } finally {
        snapshotBusy.value = ''
    }
}

const limitsService = ref('')
const limitsCardTitle = ref('')
const limitsCheck = ref<MuteCheck | null>(null)
const limitsTracked = ref(true)
const limitsTracking = ref(false)
const limitsLoading = ref(false)
const limitsSaving = ref(false)
const limitsError = ref('')
const limitsNote = ref('')
const serviceResponseSec = ref(6)
const outboundSec = ref(10)
const portSec = ref(10)
const lateMin = ref(10)

function isMachineCard(project: { id: ProjectId; name?: string; service?: string; machine_ip?: string }) {
    const name = project.name ?? ''
    if (name.startsWith('🖥')) return true
    return !project.service && Boolean(project.machine_ip)
}

function onSelectProject(projectId: ProjectId) {
    const project = projects.value.find((item) => item.id === projectId)
    if (!project) return
    if (isMachineCard(project) && project.machine_ip) {
        void navigateTo(`/machines/${encodeURIComponent(project.machine_ip)}`)
        return
    }
    if (project.service) {
        void openLimits(project)
        return
    }
    openHistory(projectId)
}

function openServicePage() {
    const name = limitsService.value
    if (!name) return
    closeLimits()
    void navigateTo(`/service-info/${encodeURIComponent(name)}`)
}

function replaceServiceMutes(service: string, rows: MuteCheck[]) {
    const key = service.trim().toLowerCase()
    mutedChecks.value = [
        ...mutedChecks.value.filter((row) => (row.service || '').trim().toLowerCase() !== key),
        ...rows,
    ]
}

async function openLimits(project: Project) {
    const service = project.service || ''
    limitsService.value = service
    limitsCardTitle.value = (project.name || '').replace(/^(?:🖥|⚙)\uFE0F?\s*/u, '')
    limitsCheck.value = cardCheck(project)
    limitsTracked.value = !isDutyMuted(limitsCheck.value, mutedChecks.value)
    limitsError.value = ''
    limitsNote.value = ''
    limitsLoading.value = true
    try {
        const response = await fetchAdmin(`/settings/service/${encodeURIComponent(service)}`)
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) {
            limitsError.value = json?.error?.message || 'Could not load limits for this service'
            return
        }
        const limits = json?.result?.limits ?? {}
        serviceResponseSec.value = Number(limits.server_response_max_time_sec ?? 6)
        outboundSec.value = Number(limits.external_urls_response_max_time_sec ?? 10)
        portSec.value = Number(limits.port_max_latency_seconds ?? 10)
        lateMin.value = Number(limits.checklist_late_tolerance_min ?? 10)
        const muted = Array.isArray(json?.result?.muted_checks) ? json.result.muted_checks : []
        replaceServiceMutes(service, muted)
        limitsTracked.value = !isDutyMuted(limitsCheck.value, muted)
    } catch (err) {
        limitsError.value = err instanceof Error ? err.message : 'Could not load limits for this service'
    } finally {
        limitsLoading.value = false
    }
}

async function onTrackToggle(event: Event) {
    const check = limitsCheck.value
    const service = limitsService.value
    if (!check || !service) return
    const want = (event.target as HTMLInputElement).checked
    const previous = limitsTracked.value
    limitsTracked.value = want
    limitsTracking.value = true
    limitsError.value = ''
    try {
        const response = await fetchAdmin(`/settings/service/${encodeURIComponent(service)}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                track_check: {
                    unit: check.unit,
                    category: check.category,
                    checker: check.checker,
                    tracked: want,
                },
            }),
        })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) {
            limitsTracked.value = previous
            limitsError.value = json?.error?.message || 'Could not save this check'
            return
        }
        const muted = Array.isArray(json?.result?.muted_checks) ? json.result.muted_checks : []
        replaceServiceMutes(service, muted)
        limitsTracked.value = !isDutyMuted(check, muted)
    } catch (err) {
        limitsTracked.value = previous
        limitsError.value = err instanceof Error ? err.message : 'Could not save this check'
    } finally {
        limitsTracking.value = false
    }
}

function closeLimits() {
    limitsService.value = ''
    limitsCheck.value = null
    limitsCardTitle.value = ''
    limitsChecking.value = false
    limitsTracking.value = false
}

async function updateHealth() {
    const service = limitsService.value
    if (!service || limitsChecking.value) return
    limitsChecking.value = true
    limitsError.value = ''
    limitsNote.value = ''
    try {
        const response = await fetchWithFailover(`/healthcheck/run/${encodeURIComponent(service)}`, {
            method: 'POST',
            headers: {
                ...(token.value ? { Authorization: `Bearer ${token.value}` } : {}),
            },
        })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) {
            limitsError.value = json?.error?.message || 'Could not check this service'
            return
        }
        const result = json?.result ?? {}
        if (result.running) {
            limitsNote.value = 'A check of this service is already running.'
            return
        }
        if (!result.checked) {
            limitsNote.value = 'No running copy of this service to check.'
            return
        }
        limitsNote.value = 'Health check finished. The card shows the new result.'
        await fetchProjects()
    } catch (err) {
        limitsError.value = err instanceof Error ? err.message : 'Could not check this service'
    } finally {
        limitsChecking.value = false
    }
}

async function saveLimits(reset: boolean) {
    if (!limitsService.value) return
    limitsSaving.value = true
    limitsError.value = ''
    limitsNote.value = ''
    try {
        const machineIps = [...new Set(projects.value.flatMap((item) => (
            item.service === limitsService.value && item.machine_ip ? [item.machine_ip] : []
        )))]
        const response = await fetchAdmin(`/settings/service/${encodeURIComponent(limitsService.value)}`, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(reset
                ? { reset: true, machine_ips: machineIps }
                : {
                    server_response_max_time_sec: Number(serviceResponseSec.value),
                    external_urls_response_max_time_sec: Number(outboundSec.value),
                    port_max_latency_seconds: Number(portSec.value),
                    checklist_late_tolerance_min: Number(lateMin.value),
                    machine_ips: machineIps,
                }),
        })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) {
            limitsError.value = json?.error?.message || 'Could not save limits'
            return
        }
        const limits = json?.result?.limits ?? {}
        serviceResponseSec.value = Number(limits.server_response_max_time_sec ?? serviceResponseSec.value)
        outboundSec.value = Number(limits.external_urls_response_max_time_sec ?? outboundSec.value)
        portSec.value = Number(limits.port_max_latency_seconds ?? portSec.value)
        lateMin.value = Number(limits.checklist_late_tolerance_min ?? lateMin.value)
        limitsNote.value = reset
            ? 'This service uses the defaults again. The card updates on the next check.'
            : 'Saved. The card updates on the next check.'
        await fetchProjects()
    } catch (err) {
        limitsError.value = err instanceof Error ? err.message : 'Could not save limits'
    } finally {
        limitsSaving.value = false
    }
}

function openHistory(projectId: ProjectId) {
    selectedProjectId.value = projectId
}

function closeHistory() {
    selectedProjectId.value = null
}

const selectedProjectName = computed(() => {
    if (selectedProjectId.value === null) return ''
    return projects.value.find((p) => p.id === selectedProjectId.value)?.name ?? ''
})

const selectedProjectHistory = computed(() => {
    if (selectedProjectId.value === null) return []
    return getHistory(selectedProjectId.value)
})

watch(limitsService, (service) => {
    const handler = (e: KeyboardEvent) => {
        if (e.key === 'Escape') closeLimits()
    }
    if (service) window.addEventListener('keydown', handler)
    return () => window.removeEventListener('keydown', handler)
})

watch(selectedProjectId, (id) => {
    const handler = (e: KeyboardEvent) => {
        if (e.key === 'Escape') closeHistory()
    }
    if (id !== null) {
        window.addEventListener('keydown', handler)
    }
    return () => window.removeEventListener('keydown', handler)
})

async function loadDutyRoster() {
    try {
        const [machines, services] = await Promise.all([
            fetchAdmin('/machine/duty/roster'),
            fetchAdmin('/service/duty/roster'),
        ])
        const machineJson = await machines.json().catch(() => ({}))
        const serviceJson = await services.json().catch(() => ({}))
        const machineRows = machineJson?.result
        const nextMachines: Record<string, string> = {}
        if (Array.isArray(machineRows)) {
            for (const row of machineRows) {
                const ip = typeof row?.ip === 'string' ? row.ip : ''
                const name = typeof row?.name === 'string' ? row.name.trim() : ''
                const primary = row?.role !== 'backup'
                if (ip && name && (primary || !nextMachines[ip])) nextMachines[ip] = name
            }
        }
        const serviceRows = serviceJson?.result
        const nextServices: Record<string, string> = {}
        if (Array.isArray(serviceRows)) {
            for (const row of serviceRows) {
                const name = typeof row?.name === 'string' ? row.name.trim() : ''
                const keys = [row?.service, row?.deploy_name]
                const primary = row?.role !== 'backup'
                if (!name) continue
                for (const key of keys) {
                    if (typeof key !== 'string' || !key.trim()) continue
                    const slot = key.trim().toLowerCase()
                    if (primary || !nextServices[slot]) nextServices[slot] = name
                }
            }
        }
        dutyByIp.value = nextMachines
        dutyByService.value = nextServices
    } catch {
        dutyByIp.value = {}
        dutyByService.value = {}
    }
}

onMounted(() => {
    loadSearchHistory()
    historyMaxDay.value = todayDay()
    historyDay.value = historyMaxDay.value
    if (route.query.view === 'history') {
        healthView.value = 'history'
        try {
            localStorage.setItem(HEALTH_VIEW_KEY, 'history')
        } catch {}
        return
    }
    let saved: string | null = null
    try {
        saved = localStorage.getItem(HEALTH_VIEW_KEY)
    } catch {}
    if (saved === 'history') setHealthView('history')
})

let tickIntervalId: ReturnType<typeof setInterval> | undefined
let dutyTimer: ReturnType<typeof setInterval> | undefined
let cleanupPull: (() => void) | undefined

watch(
    isAuthenticated,
    (authenticated) => {
        if (!authenticated) {
            if (tickIntervalId !== undefined) {
                clearInterval(tickIntervalId)
                tickIntervalId = undefined
            }
            if (dutyTimer !== undefined) {
                clearInterval(dutyTimer)
                dutyTimer = undefined
            }
            dutyByIp.value = {}
            dutyByService.value = {}
            if (cleanupPull) {
                cleanupPull()
                cleanupPull = undefined
            }
            return
        }
        tickIntervalId = startTickInterval()
        cleanupPull = setupPullListeners()
        void loadDutyRoster()
        dutyTimer = setInterval(() => void loadDutyRoster(), 30000)
    },
    { immediate: true }
)

onUnmounted(() => {
    headerChrome.showStatus = false
    if (tickIntervalId !== undefined) clearInterval(tickIntervalId)
    if (cleanupPull) cleanupPull()
})
</script>

<template>
                <main class="main">
            <div class="control-panel">
                <div class="control-row">
                <div class="view-switch">
                    <span id="health-view-label" class="view-switch-label">View</span>
                    <div class="view-tabs" role="tablist" aria-labelledby="health-view-label">
                        <button
                            v-for="(item, index) in HEALTH_VIEWS"
                            :id="`health-view-${item.id}`"
                            :key="item.id"
                            type="button"
                            role="tab"
                            class="view-tab"
                            :class="{ 'view-tab--current': healthView === item.id }"
                            :aria-selected="healthView === item.id"
                            :tabindex="healthView === item.id ? 0 : -1"
                            @click="setHealthView(item.id)"
                            @keydown="onViewKey($event, index)"
                        >
                            {{ item.label }}
                        </button>
                    </div>
                </div>
                <button
                    type="button"
                    class="check-now"
                    :class="{ 'check-now--busy': checking }"
                    aria-label="Check all active services now"
                    @click="runChecks"
                >
                    <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" aria-hidden="true">
                        <path d="M21 12a9 9 0 0 0-9-9 9.75 9.75 0 0 0-6.74 2.74L3 8"/>
                        <path d="M3 3v5h5"/>
                        <path d="M3 12a9 9 0 0 0 9 9 9.75 9.75 0 0 0 6.74-2.74L21 16"/>
                        <path d="M16 16h5v5"/>
                    </svg>
                    <span class="check-hint">Check all active services now</span>
                </button>
                <div class="view-switch">
                    <span id="health-snapshot-label" class="view-switch-label" :title="snapshotHint">Snapshot</span>
                    <div class="view-tabs" role="group" aria-labelledby="health-snapshot-label">
                        <button
                            v-for="item in SNAPSHOT_FORMATS"
                            :key="item.id"
                            type="button"
                            class="view-tab"
                            :disabled="!snapshotReady || snapshotBusy !== ''"
                            :title="snapshotHint"
                            :aria-label="`Download ${item.label} snapshot`"
                            @click="downloadSnapshot(item.id)"
                        >
                            {{ snapshotBusy === item.id ? 'Saving…' : item.label }}
                        </button>
                    </div>
                </div>
                <label class="voice-toggle">
                    <input
                        v-model="soundAlertsEnabled"
                        type="checkbox"
                        class="voice-toggle-input"
                    />
                    <span class="voice-toggle-switch" aria-hidden="true"></span>
                    <span class="voice-toggle-label">Sound</span>
                </label>
                <label class="voice-toggle">
                    <input
                        v-model="voiceAlertsEnabled"
                        type="checkbox"
                        class="voice-toggle-input"
                    />
                    <span class="voice-toggle-switch" aria-hidden="true"></span>
                    <span class="voice-toggle-label">Voice</span>
                </label>
                <label class="voice-toggle">
                    <input
                        :checked="browserNotificationsEnabled"
                        type="checkbox"
                        class="voice-toggle-input"
                        @change="onBrowserNotificationsToggle"
                    />
                    <span class="voice-toggle-switch" aria-hidden="true"></span>
                    <span class="voice-toggle-label">Notifications</span>
                </label>
                <label class="voice-toggle">
                    <input
                        v-model="errorsOnlyEnabled"
                        type="checkbox"
                        class="voice-toggle-input"
                    />
                    <span class="voice-toggle-switch" aria-hidden="true"></span>
                    <span class="voice-toggle-label">Problems only</span>
                </label>
                </div>
            </div>
            <PullIndicator :pull-distance="pullDistance" :pull-threshold="PULL_THRESHOLD" />
            <div class="board">
                <aside class="services">
                    <h2 class="services-title">Services</h2>
                    <EnvFilter class="env-row" />
                    <div ref="searchRowRef" class="search">
                        <span class="search-icon" aria-hidden="true">
                            <svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
                        </span>
                        <input
                            v-model="searchQuery"
                            type="search"
                            placeholder="Search services..."
                            autocomplete="off"
                            aria-label="Search services"
                            @focus="onSearchFocus"
                            @blur="onSearchBlur"
                            @keydown="onSearchKeydown"
                        />
                        <div v-if="searchDropdownOpen && searchHistory.length" class="search-dropdown">
                            <button
                                v-for="item in searchHistory"
                                :key="item"
                                type="button"
                                class="search-dropdown-item"
                                @mousedown.prevent="selectSearchHistoryItem(item)"
                            >
                                {{ item }}
                            </button>
                        </div>
                    </div>
                    <div v-if="categories.length" class="categories" role="group" aria-label="Categories">
                        <button
                            v-for="category in categories"
                            :key="category.code"
                            type="button"
                            class="category-btn"
                            :class="{ 'category-btn--on': selectedCategories.includes(category.code) }"
                            :aria-pressed="selectedCategories.includes(category.code)"
                            :title="category.name"
                            @click="toggleCategory(category.code)"
                        >
                            <img v-if="category.src" :src="category.src" :alt="category.name" />
                            <span v-else class="category-code">{{ category.code }}</span>
                        </button>
                    </div>
                    <p v-if="!serviceRows.length" class="services-empty">{{ railEmpty }}</p>
                    <ul v-else class="service-list">
                        <li v-for="row in serviceRows" :key="row.key">
                            <button
                                type="button"
                                class="service"
                                :class="{ 'service--current': row.key === selectedKey }"
                                @click="selectService(row.key)"
                            >
                                <span class="service-mark" aria-hidden="true">
                                    <MetaIcon :name="row.kind === 'machines' ? 'monitor' : 'gear'" />
                                </span>
                                <span class="service-copy">
                                    <span class="service-name">{{ row.title }}</span>
                                </span>
                                <span class="service-count">{{ row.cards.length }}</span>
                                <span class="service-dots" :aria-label="toneLabel(row.tones)">
                                    <span
                                        v-for="tone in row.tones"
                                        :key="tone"
                                        class="dot"
                                        :class="`dot--${tone}`"
                                    ></span>
                                </span>
                            </button>
                        </li>
                    </ul>
                </aside>

                <section class="detail">
                    <p v-if="!selectedRow" class="note">{{ railEmpty }}</p>
                    <template v-else>
                        <header class="service-head">
                            <div class="service-head-copy">
                                <h1>
                                    <img v-if="selectedRow.flag" class="service-flag" :src="selectedRow.flag" alt="" />
                                    {{ selectedRow.title }}
                                    <span v-if="selectedRow.duty" class="head-duty">
                                        <MetaIcon name="duty" />
                                        {{ selectedRow.duty }}
                                    </span>
                                </h1>
                                <p class="service-meta">{{ selectedRow.cards.length }} {{ selectedRow.cards.length === 1 ? 'check' : 'checks' }}</p>
                            </div>
                            <button
                                v-if="selectedRow.kind === 'service'"
                                type="button"
                                class="head-btn"
                                @click="openSelectedService"
                            >
                                Open service
                            </button>
                            <DayPicker
                                v-if="healthView === 'history' && historyDay"
                                v-model="historyDay"
                                :max="historyMaxDay"
                                aria-label="History day"
                            />
                            <button
                                type="button"
                                class="head-icon"
                                title="Expand all cards"
                                aria-label="Expand all cards"
                                @click="setCardsOpen(true)"
                            >
                                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m7 7 5 5 5-5"/><path d="m7 13 5 5 5-5"/></svg>
                            </button>
                            <button
                                type="button"
                                class="head-icon"
                                title="Collapse all cards"
                                aria-label="Collapse all cards"
                                @click="setCardsOpen(false)"
                            >
                                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m7 11 5-5 5 5"/><path d="m7 17 5-5 5 5"/></svg>
                            </button>
                        </header>
                        <HealthHistory
                            v-if="healthView === 'history'"
                            :history="serviceHistory"
                            :loading="historyLoading"
                            :error="historyError"
                            :time-zone="timeZone"
                            :day="historyDay"
                            :fold-signal="foldSignal"
                        />
                        <ProjectList
                            v-else
                            :projects="selectedRow.cards"
                            :updated-ids="updatedIds"
                            :muted-checks="mutedChecks"
                            :fold-signal="foldSignal"
                            @select="onSelectProject"
                        />
                    </template>
                </section>
            </div>
            </main>

            <Teleport to="body">
                <HistoryModal
                    v-if="selectedProjectId !== null"
                    :project-id="selectedProjectId"
                    :project-name="selectedProjectName"
                    :history="selectedProjectHistory"
                    :format-date-time="formatDateTime"
                    @close="closeHistory"
                />
            </Teleport>
            <Teleport to="body">
                <div v-if="limitsService" class="limits-overlay" @click.self="closeLimits">
                    <form class="limits-modal" @submit.prevent="saveLimits(false)">
                        <div class="limits-header">
                            <h2 class="limits-title">Limits for {{ limitsService }}</h2>
                            <button type="button" class="limits-close" aria-label="Close" @click="closeLimits">
                                <MetaIcon name="x" />
                            </button>
                        </div>
                        <div class="limits-body">
                            <div v-if="limitsCheck" class="limits-track">
                                <div class="limits-track-copy">
                                    <p class="limits-track-title">{{ limitsCardTitle }}</p>
                                    <p class="limits-note">When this is off, the duty officer is not notified about this check. Other checks on the service are unchanged.</p>
                                </div>
                                <label class="voice-toggle limits-track-toggle">
                                    <input
                                        type="checkbox"
                                        class="voice-toggle-input"
                                        :checked="limitsTracked"
                                        :disabled="limitsLoading || limitsTracking || !can('user_cu')"
                                        aria-label="Notify duty about this check"
                                        @change="onTrackToggle"
                                    >
                                    <span class="voice-toggle-switch" aria-hidden="true"></span>
                                    <span class="voice-toggle-label">Notify duty</span>
                                </label>
                            </div>
                            <p class="limits-note">These replace the defaults for this service only. A red card turns back when the next check is inside the new limit.</p>
                            <p v-if="limitsLoading" class="limits-note">Loading…</p>
                            <label>
                                The service responds slowly after (seconds)
                                <input v-model.number="serviceResponseSec" type="number" min="0.1" max="600" step="0.1" :disabled="limitsLoading || !can('user_cu')" required>
                            </label>
                            <label>
                                Calls to other systems are slow after (seconds)
                                <input v-model.number="outboundSec" type="number" min="0.1" max="600" step="0.1" :disabled="limitsLoading || !can('user_cu')" required>
                            </label>
                            <label>
                                A port answers slowly after (seconds)
                                <input v-model.number="portSec" type="number" min="0.1" max="600" step="0.1" :disabled="limitsLoading || !can('user_cu')" required>
                            </label>
                            <label>
                                A checklist step is late after (minutes)
                                <input v-model.number="lateMin" type="number" min="0" max="1440" step="1" :disabled="limitsLoading || !can('user_cu')" required>
                            </label>
                            <p v-if="limitsError" class="limits-note">{{ limitsError }}</p>
                            <p v-if="limitsNote" class="limits-note">{{ limitsNote }}</p>
                            <div class="limits-actions">
                                <button type="button" class="limits-btn limits-btn--open" @click="openServicePage">
                                    <MetaIcon name="chevron-right" />
                                    Open service
                                </button>
                                <button
                                    type="button"
                                    class="limits-btn"
                                    :disabled="limitsChecking || limitsLoading"
                                    @click="updateHealth"
                                >
                                    <MetaIcon name="activity" />
                                    {{ limitsChecking ? 'Updating…' : 'Update Health' }}
                                </button>
                                <button type="submit" class="limits-btn limits-btn--save" :disabled="limitsSaving || limitsLoading || !can('user_cu')">
                                    <MetaIcon name="check" />
                                    {{ limitsSaving ? 'Saving…' : 'Save' }}
                                </button>
                                <button type="button" class="limits-btn" :disabled="limitsSaving || limitsLoading || !can('user_cu')" @click="saveLimits(true)">
                                    <MetaIcon name="restart" />
                                    Use defaults
                                </button>
                            </div>
                        </div>
                    </form>
                </div>
            </Teleport>
</template>

<style scoped>
.main {
    max-width: 1120px;
    margin: 0 auto;
    padding: 0.75rem 1.5rem 2rem;
}

.control-panel {
    margin-bottom: 0.75rem;
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: 0.5rem;
}

.control-row {
    display: flex;
    justify-content: flex-end;
    align-items: center;
    flex-wrap: wrap;
    gap: 1rem;
}

.view-switch {
    display: inline-flex;
    align-items: center;
    gap: 0.5rem;
}

.view-switch-label {
    font-size: 0.8125rem;
    color: var(--gray);
    user-select: none;
}

.view-tabs {
    display: inline-flex;
    gap: 0.2rem;
    padding: 0.15rem;
    background: #fff;
    border: 1px solid #e7f3e6;
    border-radius: 10px;
}

.view-tab {
    border: 1px solid transparent;
    background: transparent;
    border-radius: 8px;
    padding: 0.2rem 0.6rem;
    font: inherit;
    font-size: 0.8125rem;
    font-weight: 400;
    color: var(--gray);
    cursor: pointer;
}

.view-tab:hover:not(:disabled) {
    background: #f4fbf3;
}

.view-tab:disabled {
    opacity: 0.5;
    cursor: default;
}

.view-tab--current {
    background: #e8f8e6;
    color: #1f8a38;
}

.view-tab:focus-visible {
    outline: 2px solid #3cae3a;
    outline-offset: 1px;
}

.check-now {
    position: relative;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 1.75rem;
    height: 1.75rem;
    padding: 0;
    color: #7dbe7b;
    background: #f3faf2;
    border: 1px solid #d7eed5;
    border-radius: 8px;
    cursor: pointer;
}

.check-now svg {
    width: 1rem;
    height: 1rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.8;
    stroke-linecap: round;
    stroke-linejoin: round;
}

.check-now--busy {
    opacity: 0.55;
    cursor: default;
}

.check-hint {
    position: absolute;
    top: calc(100% + 0.4rem);
    right: 0;
    z-index: 2;
    padding: 0.3rem 0.5rem;
    border-radius: 6px;
    background: #fff;
    border: 1px solid #e8e8ea;
    box-shadow: 0 4px 16px rgba(0, 0, 0, 0.06);
    font-size: 0.75rem;
    font-weight: 300;
    line-height: 1.3;
    color: var(--dark);
    white-space: nowrap;
    opacity: 0;
    pointer-events: none;
    transition: opacity 0.15s;
}

.check-now:hover .check-hint,
.check-now:focus-visible .check-hint {
    opacity: 1;
}

.voice-toggle {
    display: inline-flex;
    align-items: center;
    gap: 0.5rem;
    font-size: 0.8125rem;
    color: var(--gray);
    cursor: pointer;
}

.voice-toggle-input {
    position: absolute;
    opacity: 0;
    pointer-events: none;
}

.voice-toggle-switch {
    width: 32px;
    height: 18px;
    border-radius: 999px;
    background: #d4d4d8;
    position: relative;
    transition: background 0.2s;
}

.voice-toggle-switch::before {
    content: '';
    position: absolute;
    top: 2px;
    left: 2px;
    width: 14px;
    height: 14px;
    border-radius: 50%;
    background: #fff;
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.25);
    transition: transform 0.2s;
}

.voice-toggle-input:checked + .voice-toggle-switch {
    background: #fabb0066;
}

.voice-toggle-input:checked + .voice-toggle-switch::before {
    transform: translateX(14px);
}

.voice-toggle-label {
    user-select: none;
}

.board {
    display: grid;
    grid-template-columns: 260px minmax(0, 1fr);
    gap: 1.25rem;
    align-items: start;
}

.services {
    position: sticky;
    top: 1rem;
    display: flex;
    flex-direction: column;
    max-height: calc(100vh - 2rem);
    overflow: hidden;
    background: #fff;
    border: 1px solid #e7f3e6;
    border-radius: 18px;
    padding: 1rem;
}

.services-title {
    margin: 0 0 0.75rem;
    font-size: 0.95rem;
    font-weight: 400;
}

.env-row {
    margin-bottom: 0.75rem;
}

.search {
    position: relative;
    display: flex;
    align-items: center;
    gap: 0.4rem;
    background: #f4f7f4;
    border-radius: 12px;
    padding: 0.45rem 0.7rem;
    margin-bottom: 0.75rem;
}

.search-icon {
    display: flex;
    color: var(--gray);
}

.search-icon svg {
    width: 1rem;
    height: 1rem;
    fill: none;
    stroke: #6b6b70;
    stroke-width: 1.8;
    stroke-linecap: round;
    stroke-linejoin: round;
}

.search input {
    width: 100%;
    border: 0;
    background: transparent;
    font: inherit;
    font-size: 0.8125rem;
    outline: none;
}

.categories {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.35rem;
    margin-bottom: 0.75rem;
}

.category-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 2rem;
    height: 1.7rem;
    padding: 0;
    border: 1px solid rgba(0, 0, 0, 0.14);
    border-radius: 8px;
    background: #fff;
    box-shadow: 0 1px 0 rgba(0, 0, 0, 0.12);
    cursor: pointer;
}

.category-btn img {
    width: 1.15rem;
    height: 0.8rem;
    object-fit: cover;
    border-radius: 2px;
    pointer-events: none;
}

.category-code {
    font-size: 0.6rem;
    font-weight: 400;
    letter-spacing: 0.03em;
    text-transform: uppercase;
    color: var(--dark);
}

.category-btn--on {
    background: rgba(0, 0, 0, 0.06);
    box-shadow: inset 0 2px 4px rgba(0, 0, 0, 0.2);
    border-color: rgba(0, 0, 0, 0.22);
}

.search-dropdown {
    position: absolute;
    top: calc(100% + 0.25rem);
    left: 0;
    right: 0;
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.08);
    border-radius: 10px;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.12);
    max-height: 240px;
    overflow-y: auto;
    z-index: 100;
}

.search-dropdown-item {
    display: block;
    width: 100%;
    padding: 0.45rem 0.75rem;
    font-size: 0.8125rem;
    font-weight: 300;
    color: var(--dark);
    background: none;
    border: none;
    text-align: left;
    cursor: pointer;
}

.search-dropdown-item:hover {
    background: rgba(0, 0, 0, 0.04);
}

.services-empty,
.note {
    margin: 0;
    color: var(--gray);
    font-size: 0.875rem;
}

.service-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    min-height: 0;
    overflow: auto;
}

.service {
    width: 100%;
    display: flex;
    align-items: flex-start;
    gap: 0.45rem;
    border: 0;
    background: transparent;
    border-radius: 12px;
    padding: 0.5rem 0.55rem;
    font: inherit;
    font-size: 0.875rem;
    text-align: left;
    cursor: pointer;
}

.service--current {
    background: #e8f8e6;
}

.service-mark {
    flex: 0 0 auto;
    margin-top: 0.1rem;
    width: 1.35rem;
    height: 1.35rem;
    border-radius: 6px;
    background: #e8f8e6;
    display: grid;
    place-items: center;
    color: #3cae3a;
}

.service-mark :deep(svg) {
    width: 0.85rem;
    height: 0.85rem;
}

.service-copy {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
}

.service-name {
    display: block;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.service-flag {
    display: inline-block;
    width: 1rem;
    height: 0.7rem;
    margin-right: 0.35rem;
    object-fit: cover;
    border-radius: 2px;
    vertical-align: -1px;
}

.service-count {
    flex: 0 0 auto;
    margin-top: 0.2rem;
    color: var(--gray);
    font-size: 0.75rem;
}

.service-dots {
    display: inline-flex;
    align-items: center;
    gap: 0.28rem;
    flex: 0 0 auto;
    margin-top: 0.28rem;
}

.dot {
    width: 0.55rem;
    height: 0.55rem;
    border-radius: 50%;
    background: #c7c7cc;
}

.dot--error {
    background: #d92d20;
}

.dot--warning {
    background: #f5a524;
}

.dot--ok {
    background: #3cae3a;
}

.service-head {
    display: flex;
    align-items: center;
    gap: 0.55rem;
    margin-bottom: 1rem;
}

.service-head-copy {
    min-width: 0;
    flex: 1;
}

.service-head h1 {
    display: flex;
    align-items: center;
    gap: 0.75rem;
    margin: 0;
    font-size: 1.25rem;
    font-weight: 400;
}

.head-duty {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    color: #c4840a;
    font-size: 0.95rem;
    font-weight: 400;
}

.head-duty :deep(svg) {
    width: 14px;
    height: 14px;
    flex: 0 0 14px;
}

.service-meta {
    margin: 0.15rem 0 0;
    color: var(--gray);
    font-size: 0.8125rem;
}

.head-btn,
.head-icon {
    flex: 0 0 auto;
    border: 1px solid #e4e4e7;
    background: #fff;
    color: var(--dark);
    border-radius: 12px;
    cursor: pointer;
    font: inherit;
}

.head-btn {
    height: 2.25rem;
    padding: 0 0.75rem;
    font-size: 0.8125rem;
}

.head-icon {
    width: 2.25rem;
    height: 2.25rem;
    display: grid;
    place-items: center;
    padding: 0;
}

.head-icon svg {
    width: 1.05rem;
    height: 1.05rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.8;
    stroke-linecap: round;
    stroke-linejoin: round;
}

.head-btn:hover,
.head-icon:hover {
    background: #f4fbf3;
    border-color: #b7dfb4;
}

@media (max-width: 800px) {
    .main {
        padding: 1rem;
    }

    .board {
        grid-template-columns: 1fr;
    }

    .services {
        position: static;
        max-height: none;
    }
}

.limits-overlay {
    position: fixed;
    inset: 0;
    background: rgba(0, 0, 0, 0.4);
    display: flex;
    align-items: center;
    justify-content: center;
    z-index: 1000;
    padding: 2rem;
}

.limits-modal {
    font-family: 'Sora', -apple-system, BlinkMacSystemFont, sans-serif;
    background: #fff;
    border-radius: 16px;
    max-width: 680px;
    width: 100%;
    max-height: 80vh;
    overflow: hidden;
    display: flex;
    flex-direction: column;
    box-shadow: 0 24px 64px rgba(0, 0, 0, 0.5);
}

.limits-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 1.25rem 1.5rem 0;
}

.limits-title {
    font-size: 1rem;
    font-weight: 300;
    color: var(--dark);
    margin: 0;
}

.limits-close {
    background: rgba(0, 0, 0, 0.06);
    border: none;
    color: var(--gray);
    width: 36px;
    height: 36px;
    border-radius: 10px;
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: center;
    transition: all 0.2s;
}

.limits-close:hover {
    background: rgba(0, 0, 0, 0.1);
    color: var(--dark);
}

.limits-body {
    padding: 1rem 1.5rem 1.5rem;
    overflow-y: auto;
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
}

.limits-body label {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
    font-size: 0.8125rem;
    font-weight: 300;
    color: var(--gray);
}

.limits-body input {
    padding: 0.55rem 0.7rem;
    border: 1px solid #e8e8ea;
    border-radius: 10px;
    font: inherit;
    font-weight: 300;
    color: var(--dark);
}

.limits-note {
    margin: 0;
    font-size: 0.8125rem;
    font-weight: 200;
    color: var(--gray);
    line-height: 1.45;
}

.limits-track {
    display: flex;
    align-items: flex-start;
    justify-content: space-between;
    flex-wrap: wrap;
    gap: 1rem;
    padding-bottom: 0.85rem;
    border-bottom: 1px solid #e8e8ea;
}

.limits-track-copy {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
    min-width: 0;
}

.limits-track-title {
    margin: 0;
    font-size: 0.95rem;
    font-weight: 400;
    color: var(--dark);
    line-height: 1.35;
}

.limits-track-toggle {
    flex: 0 0 auto;
    margin-top: 0.15rem;
}

.limits-actions {
    display: flex;
    flex-wrap: nowrap;
    justify-content: flex-end;
    gap: 0.45rem;
    margin-top: 0.25rem;
}

.limits-btn--open {
    margin-right: auto;
}

.limits-btn {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0.4rem 0.75rem;
    font-family: inherit;
    font-size: 0.8125rem;
    font-weight: 300;
    color: var(--dark);
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.16);
    border-radius: 8px;
    cursor: pointer;
}

.limits-btn:disabled {
    opacity: 0.55;
    cursor: default;
}

.limits-btn--save {
    color: #fff;
    background: #3cae3a;
    border-color: #3cae3a;
}
</style>
