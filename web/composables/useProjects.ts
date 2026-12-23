import type { Project, ProjectId, ChangeHistoryEntry } from '~/types/project'
import type { ServiceChecklists } from '~/types/checklist'
import type { ServiceHistory, ServiceHistoryQuery, ServiceHistorySnapshotFormat } from '~/types/healthHistory'
import type { MuteCheck } from '~/utils/dutyMute'
import { expandHealthcheckItems } from '~/utils/expandHealthcheck'

/** File name from a Content-Disposition header; prefers RFC 5987 `filename*`. */
function filenameFromDisposition(header: string | null): string {
    if (!header) return ''
    const extended = /filename\*\s*=\s*(?:[\w-]+'[^']*')?([^;]+)/i.exec(header)
    if (extended) {
        try {
            const name = decodeURIComponent(extended[1].trim().replace(/^"|"$/g, ''))
            if (name) return name
        } catch {}
    }
    const plain = /filename\s*=\s*("([^"]*)"|[^;]+)/i.exec(header)
    return (plain?.[2] ?? plain?.[1] ?? '').trim()
}

function detectBrowserName(): string {
    if (typeof navigator === 'undefined') return 'unknown'
    const ua = navigator.userAgent || ''
    if (/Edg\//.test(ua)) return 'edge'
    if (/OPR\//.test(ua)) return 'opera'
    if (/Chrome\//.test(ua)) return 'chrome'
    if (/Firefox\//.test(ua)) return 'firefox'
    if (/Safari\//.test(ua)) return 'safari'
    return 'unknown'
}

function clientUserAgentTag(): string {
    return `allgreen-web-${detectBrowserName()}`
}

function describeProjectChange(prev: Project | undefined, next: Project): string {
    const message = next.message?.trim()
    if (!prev) {
        return message ? `${next.name}: ${message}` : `${next.name}: added to list`
    }
    if (next.hasError && !prev.hasError) {
        return message ? `${next.name}: ${message}` : `${next.name}: error`
    }
    if (next.hasWarning && !prev.hasWarning) {
        return message ? `${next.name}: ${message}` : `${next.name}: warning`
    }
    if (!next.hasError && prev.hasError) return `${next.name}: error cleared`
    if (!next.hasWarning && prev.hasWarning) return `${next.name}: warning cleared`
    if (prev.message !== next.message) {
        return message ? `${next.name}: ${message}` : `${next.name}: message changed`
    }
    if (prev.name !== next.name) return `${prev.name}: renamed to ${next.name}`
    if (prev.category !== next.category) return `${next.name}: ${next.category}`
    return `${next.name}: data changed`
}

const projects = ref<Project[]>([])
const mutedChecks = ref<MuteCheck[]>([])
const checklists = ref<ServiceChecklists[]>([])
const isLoading = ref(false)
const lastUpdateTime = ref<Date | null>(null)
const hasLoadError = ref(false)
const updatedIds = ref<Set<ProjectId>>(new Set())
const changeHistory = ref<Map<ProjectId, ChangeHistoryEntry[]>>(new Map())
const voiceAlertsEnabled = ref(true)
const soundAlertsEnabled = ref(true)
const errorsOnlyEnabled = ref(false)

let loadedErrorsOnly = false
let fetchSeq = 0
let prefsReady = false
let pollIntervalId: ReturnType<typeof setInterval> | null = null
let removeVisibilityListener: (() => void) | null = null
let fetchProjectsImpl: (() => Promise<void>) | null = null
let watchGeneration = 0
let watchStarting = false
const checklistOverdue = new Set<string>()
let checklistOverdueReady = false

function checklistOverdueKeys(groups: ServiceChecklists[]): string[] {
    const keys: string[] = []
    for (const group of groups) {
        for (const card of group.checklists || []) {
            for (const step of card.steps || []) {
                if (step.status === 'overdue') keys.push(`${group.service_name}:${card.id}:${step.name}`)
            }
        }
    }
    return keys
}

function noteChecklistOverdue(groups: ServiceChecklists[], sound: boolean, alreadyPlayed: boolean) {
    const next = checklistOverdueKeys(groups)
    const fresh = checklistOverdueReady && next.some((key) => !checklistOverdue.has(key))
    checklistOverdue.clear()
    for (const key of next) checklistOverdue.add(key)
    checklistOverdueReady = true
    if (!fresh || !sound || alreadyPlayed) return
    const audio = new Audio('/sound/notification.mp3')
    void audio.play().catch(() => {})
}

const sortedProjects = computed(() => {
    return [...projects.value].sort((a, b) => {
        const rank = (p: Project) => (p.hasError ? 0 : p.hasWarning ? 1 : 2)
        if (rank(a) !== rank(b)) return rank(a) - rank(b)
        const aChanged = updatedIds.value.has(a.id)
        const bChanged = updatedIds.value.has(b.id)
        if (aChanged !== bChanged) return aChanged ? -1 : 1
        return 0
    })
})

function getHistory(projectId: ProjectId): ChangeHistoryEntry[] {
    return changeHistory.value.get(projectId) ?? []
}

function hasChanged(prev: Project | undefined, next: Project): boolean {
    if (!prev) return true
    return (
        prev.name !== next.name ||
        prev.category !== next.category ||
        prev.message !== next.message ||
        prev.hasError !== next.hasError ||
        prev.hasWarning !== next.hasWarning ||
        (prev.env || '') !== (next.env || '')
    )
}

function resetProjectsState() {
    projects.value = []
    mutedChecks.value = []
    checklists.value = []
    checklistOverdue.clear()
    checklistOverdueReady = false
    updatedIds.value = new Set()
    changeHistory.value = new Map()
    lastUpdateTime.value = null
    hasLoadError.value = false
    isLoading.value = false
    fetchSeq++
}

export function useProjects() {
    const { fetchWithFailover } = useApiBaseUrl()
    const { token, sessionRejected } = useAuth()
    const { showServerError, showRequestFailed } = useToast()
    const {
        notifyServiceHealthChange,
        browserNotificationsEnabled,
        setBrowserNotificationsEnabled,
    } = useBrowserNotifications()

    if (import.meta.client && !prefsReady) {
        prefsReady = true
        const VOICE_KEY = 'voice-alerts-enabled'
        const SOUND_KEY = 'sound-alerts-enabled'
        const ERRORS_ONLY_KEY = 'errors-only-enabled'
        try {
            const rawVoice = localStorage.getItem(VOICE_KEY)
            if (rawVoice !== null) voiceAlertsEnabled.value = rawVoice === '1'
            const rawSound = localStorage.getItem(SOUND_KEY)
            if (rawSound !== null) soundAlertsEnabled.value = rawSound === '1'
            const rawErrorsOnly = localStorage.getItem(ERRORS_ONLY_KEY)
            if (rawErrorsOnly !== null) errorsOnlyEnabled.value = rawErrorsOnly === '1'
        } catch {}
        loadedErrorsOnly = errorsOnlyEnabled.value
        watch(voiceAlertsEnabled, (v) => {
            try {
                localStorage.setItem(VOICE_KEY, v ? '1' : '0')
            } catch {}
        })
        watch(soundAlertsEnabled, (v) => {
            try {
                localStorage.setItem(SOUND_KEY, v ? '1' : '0')
            } catch {}
        })
        watch(errorsOnlyEnabled, (v) => {
            try {
                localStorage.setItem(ERRORS_ONLY_KEY, v ? '1' : '0')
            } catch {}
            void fetchProjects()
        })
    }

    function speakAttention(title: string) {
        if (!voiceAlertsEnabled.value) return
        if (typeof window === 'undefined' || typeof window.speechSynthesis === 'undefined') return
        const phrase = `Attention! ${title.replace(/^(?:🖥|⚙)\uFE0F?\s*/u, '')}`
        const utterance = new SpeechSynthesisUtterance(phrase)
        utterance.lang = 'en-US'
        const voices = window.speechSynthesis.getVoices()
        const femaleRu =
            voices.find((v) => v.lang.startsWith('en') && /female|woman/i.test(v.name)) ??
            voices.find((v) => v.lang.startsWith('en'))
        if (femaleRu) utterance.voice = femaleRu
        window.speechSynthesis.speak(utterance)
    }

    if (!fetchProjectsImpl) {
        fetchProjectsImpl = async function fetchProjects() {
            const seq = ++fetchSeq
            const errorsOnly = errorsOnlyEnabled.value
            const isFirstLoad = projects.value.length === 0
            if (isFirstLoad) isLoading.value = true
            const wasInError = hasLoadError.value
            hasLoadError.value = false
            try {
                const headers: HeadersInit = {
                    ...(token.value ? { Authorization: `Bearer ${token.value}` } : {}),
                    'X-User-Agent': clientUserAgentTag(),
                }
                const response = await fetchWithFailover(
                    `/checklistapp/get_items?errors_only=${errorsOnly ? 'true' : 'false'}`,
                    { cache: 'no-store', headers },
                )
                const json = await response.json().catch(() => ({}))
                if (seq !== fetchSeq) return

                if (response.status === 403 || json?.error?.reason === 'ERRCODE_ACCESS_DENIED') {
                    showServerError(json?.error?.message, json?.error?.reason ?? 'Access denied')
                    sessionRejected(response, json)
                    if (isFirstLoad) isLoading.value = false
                    return
                }
                if (!response.ok) {
                    showServerError(json?.error?.message, json?.error?.reason ?? `Error ${response.status}`)
                    hasLoadError.value = true
                    const audio = new Audio('/sound/error.wav')
                    await audio.play().catch(() => {})
                    if (isFirstLoad) isLoading.value = false
                    return
                }
                const payload = json?.result
                noteServerNow(payload?.now)
                const rawItems = Array.isArray(payload) ? payload : (payload?.items || [])
                const data: Project[] = expandHealthcheckItems(rawItems)
                mutedChecks.value = Array.isArray(payload?.muted_checks) ? payload.muted_checks : []
                const groups: ServiceChecklists[] = Array.isArray(payload) ? [] : (payload?.checklists || [])
                const { remember } = useEnvironmentFilter()
                remember([
                    ...(Array.isArray(payload?.envs) ? payload.envs : []),
                    ...groups.map((group) => envFromUnit(group.service_name)),
                    ...data.map((item) => item.env),
                ])
                const filterChanged = loadedErrorsOnly !== errorsOnly
                loadedErrorsOnly = errorsOnly
                const oldProjects = projects.value

                lastUpdateTime.value = new Date()
                checklists.value = groups
                if (wasInError) {
                    const audio = new Audio('/sound/recover.mp3')
                    await audio.play().catch(() => {})
                }
                if (isFirstLoad || filterChanged) {
                    projects.value = data
                    noteChecklistOverdue(groups, false, true)
                } else {
                    const oldMap = new Map(oldProjects.map((p) => [p.id, p]))
                    const result: Project[] = []
                    const changed = new Set<ProjectId>()

                    for (const next of data) {
                        const prev = oldMap.get(next.id)
                        if (prev && !hasChanged(prev, next)) {
                            result.push(prev)
                        } else {
                            result.push(next)
                            if (prev) changed.add(next.id)
                        }
                    }

                    const sameAsBefore =
                        result.length === oldProjects.length &&
                        result.every((p, i) => p === oldProjects[i])

                    if (sameAsBefore) {
                        noteChecklistOverdue(groups, soundAlertsEnabled.value, false)
                    } else {
                        const notices: string[] = []
                        const newErrorProjects: Project[] = []
                        for (const id of changed) {
                            const prev = oldMap.get(id)
                            const next = result.find((p) => p.id === id)
                            if (!prev || !next) continue
                            notices.push(describeProjectChange(prev, next))
                            if (next.hasError && !prev.hasError) newErrorProjects.push(next)
                        }
                        for (const next of result) {
                            if (oldMap.has(next.id)) continue
                            notices.push(describeProjectChange(undefined, next))
                            if (next.hasError) newErrorProjects.push(next)
                        }
                        for (const prev of oldProjects) {
                            if (!result.some((p) => p.id === prev.id)) {
                                notices.push(`${prev.name}: removed from list`)
                            }
                        }
                        if (notices.length > 0) void notifyServiceHealthChange(notices)

                        const hasNewErrors = newErrorProjects.length > 0
                        let playedSound = false
                        if (hasNewErrors || oldMap.size !== data.length) {
                            if (soundAlertsEnabled.value) {
                                const audio = new Audio('/sound/notification.mp3')
                                await audio.play().catch(() => {})
                                playedSound = true
                            }
                            if (hasNewErrors) {
                                for (const p of newErrorProjects) {
                                    setTimeout(() => speakAttention(p.name), 2000)
                                }
                            }
                        }
                        noteChecklistOverdue(groups, soundAlertsEnabled.value, playedSound)

                        const prevMap = new Map(changeHistory.value)
                        for (const id of changed) {
                            const prev = oldMap.get(id)
                            const next = result.find((p) => p.id === id)
                            if (prev && next) {
                                const history = prevMap.get(id) ?? []
                                history.push({
                                    prev: { ...prev },
                                    next: { ...next },
                                    timestamp: new Date(),
                                })
                                prevMap.set(id, history)
                            }
                        }
                        projects.value = result
                        if (changed.size > 0) {
                            updatedIds.value = new Set([...updatedIds.value, ...changed])
                            changeHistory.value = prevMap
                        }
                    }
                }
            } catch (error) {
                console.error('Failed to load projects:', error)
                showRequestFailed('Failed to load projects', error)
                hasLoadError.value = true
                const audio = new Audio('/sound/error.wav')
                await audio.play().catch(() => {})
            } finally {
                if (isFirstLoad && seq === fetchSeq) isLoading.value = false
            }
        }
    }

    async function fetchProjects() {
        if (fetchProjectsImpl) await fetchProjectsImpl()
    }

    async function fetchChecklistHistory(day: string): Promise<ServiceChecklists[]> {
        const headers: HeadersInit = {
            ...(token.value ? { Authorization: `Bearer ${token.value}` } : {}),
            'X-User-Agent': clientUserAgentTag(),
        }
        const response = await fetchWithFailover(
            `/checklistapp/history?day=${encodeURIComponent(day)}`,
            { cache: 'no-store', headers },
        )
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) {
            throw new Error(json?.error?.message || `Error ${response.status}`)
        }
        return Array.isArray(json?.result) ? json.result : []
    }

    function serviceHistoryParams(query: ServiceHistoryQuery): URLSearchParams {
        const machines = query.kind === 'machines'
        return new URLSearchParams({
            service: machines ? '' : query.service,
            category: machines ? '' : query.category,
            day: query.day,
            tz: query.tz,
            kind: query.kind,
        })
    }

    async function fetchServiceHistory(query: ServiceHistoryQuery): Promise<ServiceHistory> {
        const headers: HeadersInit = {
            ...(token.value ? { Authorization: `Bearer ${token.value}` } : {}),
            'X-User-Agent': clientUserAgentTag(),
        }
        const params = serviceHistoryParams(query)
        const response = await fetchWithFailover(
            `/checklistapp/service-history?${params.toString()}`,
            { cache: 'no-store', headers },
        )
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) {
            throw new Error(json?.error?.message || `Error ${response.status}`)
        }
        const result = json?.result ?? {}
        return {
            ...result,
            segments: Array.isArray(result.segments) ? result.segments : [],
            problems: Array.isArray(result.problems) ? result.problems : [],
            actions: Array.isArray(result.actions) ? result.actions : [],
        } as ServiceHistory
    }

    /** Downloadable journal of one day (PDF or HTML file, not a JSON envelope). */
    async function fetchServiceHistorySnapshot(
        query: ServiceHistoryQuery,
        format: ServiceHistorySnapshotFormat,
    ): Promise<{ blob: Blob; filename: string }> {
        const headers: HeadersInit = {
            ...(token.value ? { Authorization: `Bearer ${token.value}` } : {}),
            'X-User-Agent': clientUserAgentTag(),
        }
        const params = serviceHistoryParams(query)
        params.set('format', format)
        const response = await fetchWithFailover(
            `/checklistapp/service-history-snapshot?${params.toString()}`,
            { cache: 'no-store', headers },
        )
        const contentType = response.headers.get('Content-Type') || ''
        if (!response.ok || contentType.includes('application/json')) {
            const json = await response.json().catch(() => ({}))
            throw new Error(json?.error?.message || `Error ${response.status}`)
        }
        const blob = await response.blob()
        const fromHeader = filenameFromDisposition(response.headers.get('Content-Disposition'))
        const target = query.kind === 'machines' ? 'machines' : [query.service, query.category].filter(Boolean).join('-')
        const fallback = `health-${(target || 'service').replace(/[^\w.-]+/g, '_')}-${query.day}.${format}`
        return { blob, filename: fromHeader || fallback }
    }

    function startProjectsWatch() {
        if (!import.meta.client || pollIntervalId !== null || watchStarting) return
        watchStarting = true
        const generation = ++watchGeneration
        void fetchProjects()
        void (async () => {
            let refreshMs = 10_000
            try {
                const response = await fetchWithFailover('/healthcheck/settings')
                const json = await response.json().catch(() => ({}))
                const seconds = Number(json?.result?.page_refresh_sec)
                if (response.ok && Number.isFinite(seconds) && seconds >= 5) refreshMs = seconds * 1000
            } catch {
                refreshMs = 10_000
            }
            if (generation !== watchGeneration) {
                watchStarting = false
                return
            }
            pollIntervalId = setInterval(() => {
                void fetchProjects()
            }, refreshMs)
            watchStarting = false
        })()
        if (!removeVisibilityListener) {
            const onVisibility = () => {
                if (document.visibilityState === 'visible') void fetchProjects()
            }
            document.addEventListener('visibilitychange', onVisibility)
            removeVisibilityListener = () => document.removeEventListener('visibilitychange', onVisibility)
        }
    }

    function stopProjectsWatch() {
        watchGeneration++
        watchStarting = false
        if (pollIntervalId !== null) {
            clearInterval(pollIntervalId)
            pollIntervalId = null
        }
        removeVisibilityListener?.()
        removeVisibilityListener = null
        resetProjectsState()
    }

    return {
        projects,
        mutedChecks,
        checklists,
        isLoading,
        lastUpdateTime,
        hasLoadError,
        updatedIds,
        changeHistory,
        sortedProjects,
        voiceAlertsEnabled,
        soundAlertsEnabled,
        errorsOnlyEnabled,
        browserNotificationsEnabled,
        setBrowserNotificationsEnabled,
        getHistory,
        fetchProjects,
        fetchChecklistHistory,
        fetchServiceHistory,
        fetchServiceHistorySnapshot,
        startProjectsWatch,
        stopProjectsWatch,
    }
}
