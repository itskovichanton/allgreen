<script setup lang="ts">
import type { ChecklistCard, ChecklistStep, ServiceChecklists } from '~/types/checklist'
import {
    accumulatedLatenessMs,
    expectedDeadline,
    formatAccumulatedLateness,
    formatExpectedLabel,
    isStepLate,
    lateToleranceMs,
    shiftIsoDay,
    standZone,
    toneOfStep,
    type StepTone,
} from '~/utils/checklistSchedule'
import { clockInZone, parseApiDate, ymdInZone } from '~/utils/zonedTime'

useHead({ title: 'Checklists' })

type ChecklistView = 'service' | 'timeline'

const TV_IDLE_MS = 60_000

const route = useRoute()
const router = useRouter()
const headerChrome = useHeaderChrome()
const tvBoard = useTvBoard()
const {
    checklists,
    isLoading,
    lastUpdateTime,
    hasLoadError,
    fetchProjects,
    fetchChecklistHistory,
} = useProjects()
const { formatTimeAgo, nowTick } = useFormatTime()
const { resolved: timeZone } = useTimezone()

function today(): string {
    return ymdInZone(new Date(), timeZone.value)
}

const VIEWS: { id: ChecklistView, label: string }[] = [
    { id: 'service', label: 'By service' },
    { id: 'timeline', label: 'Timeline' },
]

const view = computed<ChecklistView>(() => (route.query.view === 'timeline' ? 'timeline' : 'service'))

function setView(next: ChecklistView) {
    if (next === view.value) return
    const nextQuery = { ...route.query }
    if (next === 'timeline') nextQuery.view = 'timeline'
    else delete nextQuery.view
    void router.replace({ query: nextQuery })
}

function onTabKey(event: KeyboardEvent, index: number) {
    let target = -1
    if (event.key === 'ArrowRight') target = (index + 1) % VIEWS.length
    else if (event.key === 'ArrowLeft') target = (index - 1 + VIEWS.length) % VIEWS.length
    else if (event.key === 'Home') target = 0
    else if (event.key === 'End') target = VIEWS.length - 1
    if (target < 0) return
    event.preventDefault()
    setView(VIEWS[target].id)
    document.getElementById(`checklists-tab-${VIEWS[target].id}`)?.focus()
}

function openService(name: string) {
    selectedName.value = name
    setView('service')
}

const day = ref('')
const query = ref('')
const selectedName = ref('')
const historyGroups = ref<ServiceChecklists[]>([])
const historyLoading = ref(false)
const historyError = ref('')
const foldedCards = ref<Record<string, boolean>>({})

const FUTURE_DAYS = 7

const isToday = computed(() => day.value !== '' && day.value === today())
const isFuture = computed(() => day.value !== '' && day.value > today())
const maxDay = computed(() => shiftIsoDay(today(), FUTURE_DAYS))

function belongsOn(step: ChecklistStep, dataDay: string, stand: string, viewer: string): string | null {
    const deadline = expectedDeadline(step, dataDay, stand)
    if (!deadline || !viewer) return null
    return ymdInZone(deadline, viewer)
}

function cardsForBoard(group: ServiceChecklists, boardDay: string, future: boolean): ChecklistCard[] {
    const dataDay = today()
    const stand = standZone(group)
    const viewer = timeZone.value
    const cards: ChecklistCard[] = []
    for (const card of group.checklists || []) {
        const steps: ChecklistStep[] = []
        for (const step of card.steps || []) {
            const viewerDay = belongsOn(step, dataDay, stand, viewer)
            if (!viewerDay) {
                if (!future) steps.push(step)
                continue
            }
            if (future) {
                if (viewerDay !== boardDay) continue
                const deadline = expectedDeadline(step, dataDay, stand)
                steps.push({
                    ...step,
                    expected_at: deadline ? deadline.toISOString() : step.expected_at,
                    status: 'waiting',
                    actual_at: null,
                    result: '',
                })
                continue
            }
            if (viewerDay > boardDay) continue
            steps.push(step)
        }
        if (steps.length) cards.push({ ...card, steps, status: future ? 'waiting' : card.status })
    }
    return cards
}

const source = computed(() => {
    if (isFuture.value) {
        return checklists.value.flatMap((group) => {
            const checklistsForDay = cardsForBoard(group, day.value, true)
            return checklistsForDay.length ? [{ ...group, checklists: checklistsForDay }] : []
        })
    }
    if (isToday.value) {
        return checklists.value.flatMap((group) => {
            const checklistsForDay = cardsForBoard(group, day.value, false)
            return checklistsForDay.length ? [{ ...group, checklists: checklistsForDay }] : []
        })
    }
    return historyGroups.value
})

const services = computed(() => {
    const words = query.value.trim().toLowerCase().split(/\s+/).filter(Boolean)
    const rows = source.value.filter((group) => {
        const env = envFromUnit(group.service_name) || envFromUnit(group.service)
        if (!allowsEnvironment(env)) return false
        const name = (group.service || '').toLowerCase()
        const description = (group.description || '').toLowerCase()
        return words.every((word) => name.includes(word) || description.includes(word))
    })
    return [...rows].sort((a, b) => {
        const aBad = serviceHasAlert(a) ? 0 : 1
        const bBad = serviceHasAlert(b) ? 0 : 1
        if (aBad !== bBad) return aBad - bBad
        return (a.service || '').localeCompare(b.service || '', undefined, { sensitivity: 'base' })
    })
})

watch(services, (rows) => {
    if (!rows.length) {
        selectedName.value = ''
        return
    }
    if (!rows.some((row) => row.service_name === selectedName.value)) {
        selectedName.value = rows[0].service_name
    }
}, { immediate: true })

const selected = computed(() => services.value.find((row) => row.service_name === selectedName.value) || null)

const selectedCards = computed(() => {
    void nowTick.value
    const cards = [...(selected.value?.checklists || [])]
    return cards.sort((a, b) => {
        const aBad = cardHasAlert(a) ? 0 : 1
        const bBad = cardHasAlert(b) ? 0 : 1
        if (aBad !== bBad) return aBad - bBad
        return (a.title || a.id || '').localeCompare(b.title || b.id || '', undefined, { sensitivity: 'base' })
    })
})

const headerStatusText = computed(() => {
    if (isLoading.value && checklists.value.length === 0) return 'Refreshing...'
    if (lastUpdateTime.value) return formatTimeAgo(lastUpdateTime.value)
    return '—'
})

watchEffect(() => {
    headerChrome.showStatus = true
    headerChrome.isLoading = isLoading.value
    headerChrome.hasLoadError = hasLoadError.value
    headerChrome.statusText = headerStatusText.value
})

let trackedToday = ''
const wideScreen = ref(true)
let idleTimer: ReturnType<typeof setTimeout> | null = null
let fullscreenOwned = false
let removeTvListeners: (() => void) | null = null

function clearIdle() {
    if (idleTimer) clearTimeout(idleTimer)
    idleTimer = null
}

function armIdle() {
    clearIdle()
    if (!import.meta.client) return
    if (view.value !== 'timeline' || !wideScreen.value || tvBoard.active) return
    idleTimer = setTimeout(() => {
        enterTv(false)
    }, TV_IDLE_MS)
}

function onTvActivity() {
    if (tvBoard.active) return
    armIdle()
}

function enterTv(requestFullscreen: boolean) {
    if (!import.meta.client) return
    if (view.value !== 'timeline' || !wideScreen.value) return
    clearIdle()
    tvBoard.active = true
    if (route.query.view !== 'timeline' || route.query.tv !== '1') {
        void router.replace({ query: { ...route.query, view: 'timeline', tv: '1' } })
    }
    if (requestFullscreen && document.fullscreenEnabled && !document.fullscreenElement) {
        void document.documentElement.requestFullscreen().then(() => {
            fullscreenOwned = true
        }).catch(() => {
            fullscreenOwned = false
        })
    }
}

function exitTv() {
    const wasActive = tvBoard.active
    tvBoard.active = false
    fullscreenOwned = false
    if (import.meta.client && document.fullscreenElement) {
        void document.exitFullscreen().catch(() => {})
    }
    if (wasActive && route.query.tv) {
        const nextQuery = { ...route.query }
        delete nextQuery.tv
        void router.replace({ query: nextQuery })
    }
    armIdle()
}

function onFullscreenChange() {
    if (fullscreenOwned && !document.fullscreenElement && tvBoard.active) {
        fullscreenOwned = false
        exitTv()
    }
}

function onTvKey(event: KeyboardEvent) {
    if (event.key !== 'Escape' || !tvBoard.active) return
    event.preventDefault()
    exitTv()
}

onMounted(() => {
    day.value = today()
    trackedToday = day.value
    const media = window.matchMedia('(min-width: 721px)')
    wideScreen.value = media.matches
    const onWide = () => {
        wideScreen.value = media.matches
        if (!media.matches && tvBoard.active) exitTv()
        else armIdle()
    }
    media.addEventListener('change', onWide)
    window.addEventListener('pointerdown', onTvActivity)
    window.addEventListener('pointermove', onTvActivity)
    window.addEventListener('keydown', onTvActivity)
    window.addEventListener('keydown', onTvKey)
    window.addEventListener('wheel', onTvActivity, { passive: true })
    document.addEventListener('fullscreenchange', onFullscreenChange)
    removeTvListeners = () => {
        media.removeEventListener('change', onWide)
        window.removeEventListener('pointerdown', onTvActivity)
        window.removeEventListener('pointermove', onTvActivity)
        window.removeEventListener('keydown', onTvActivity)
        window.removeEventListener('keydown', onTvKey)
        window.removeEventListener('wheel', onTvActivity)
        document.removeEventListener('fullscreenchange', onFullscreenChange)
    }
    if (route.query.tv === '1' && view.value === 'timeline' && wideScreen.value) enterTv(false)
    else armIdle()
})

watch(view, (next) => {
    if (next !== 'timeline' && tvBoard.active) exitTv()
    else armIdle()
})

watch(timeZone, () => {
    const next = today()
    if (!day.value || day.value === trackedToday) day.value = next
    trackedToday = next
})

onUnmounted(() => {
    headerChrome.showStatus = false
    clearIdle()
    removeTvListeners?.()
    removeTvListeners = null
    tvBoard.active = false
    fullscreenOwned = false
})

async function loadHistory(value: string) {
    historyLoading.value = true
    historyError.value = ''
    try {
        historyGroups.value = await fetchChecklistHistory(value)
    } catch (err) {
        historyGroups.value = []
        historyError.value = err instanceof Error ? err.message : 'Could not load this day'
    } finally {
        historyLoading.value = false
    }
}

watch(day, (value) => {
    if (!value || value === today() || value > today()) {
        historyError.value = ''
        return
    }
    void loadHistory(value)
})

const refreshing = ref(false)

async function refresh() {
    if (refreshing.value) return
    refreshing.value = true
    try {
        if (isToday.value || isFuture.value) {
            await fetchProjects()
            return
        }
        historyError.value = ''
        try {
            historyGroups.value = await fetchChecklistHistory(day.value)
        } catch (err) {
            historyGroups.value = []
            historyError.value = err instanceof Error ? err.message : 'Could not load this day'
        }
    } finally {
        refreshing.value = false
    }
}

function serviceHasError(group: ServiceChecklists): boolean {
    return (group.checklists || []).some((card) =>
        card.status === 'error' || (card.steps || []).some((step) => step.status === 'error'))
}

function serviceHasAlert(group: ServiceChecklists): boolean {
    const zone = standZone(group)
    return (group.checklists || []).some((card) => cardHasAlert(card, zone))
}

function stepIsLate(step: ChecklistStep, zone = standZone(selected.value)): boolean {
    return isStepLate(step, day.value || today(), zone, nowTick.value, lateToleranceMs(selected.value, step))
}

function cardHasError(card: ChecklistCard): boolean {
    return card.status === 'error'
        || (card.steps || []).some((step) => step.status === 'error')
}

function cardHasAlert(card: ChecklistCard, zone = standZone(selected.value)): boolean {
    return cardHasError(card)
        || card.status === 'overdue'
        || (card.steps || []).some((step) => stepIsLate(step, zone))
}

function stepTone(step: ChecklistStep): StepTone {
    return toneOfStep(step, day.value || today(), standZone(selected.value), nowTick.value, lateToleranceMs(selected.value, step))
}

function foldKey(cardId: string): string {
    return `${selectedName.value}::${cardId}`
}

function isFolded(cardId: string): boolean {
    return !!foldedCards.value[foldKey(cardId)]
}

function toggleFold(cardId: string) {
    const key = foldKey(cardId)
    foldedCards.value = {
        ...foldedCards.value,
        [key]: !foldedCards.value[key],
    }
}

const openSteps = ref<Record<string, boolean>>({})

function stepKey(cardId: string, name: string): string {
    return `${selectedName.value}::${cardId}::${name}`
}

function isStepOpen(cardId: string, name: string): boolean {
    return !!openSteps.value[stepKey(cardId, name)]
}

function toggleStep(cardId: string, name: string) {
    const key = stepKey(cardId, name)
    openSteps.value = {
        ...openSteps.value,
        [key]: !openSteps.value[key],
    }
}

function expectedLabel(step: ChecklistStep): string {
    return formatExpectedLabel(step, day.value || today(), standZone(selected.value), timeZone.value)
}

function clockOf(value?: string | null): string {
    const date = parseApiDate(value)
    if (!date) return '—'
    return clockInZone(date, timeZone.value)
}

function formatRemaining(ms: number): string {
    const totalSec = Math.max(1, Math.floor(ms / 1000))
    const days = Math.floor(totalSec / 86400)
    const hours = Math.floor((totalSec % 86400) / 3600)
    const mins = Math.floor((totalSec % 3600) / 60)
    const secs = totalSec % 60
    if (days > 0) return hours > 0 ? `${days}d ${hours}h` : `${days}d`
    if (hours > 0) return mins > 0 ? `${hours}h ${mins}m` : `${hours}h`
    if (mins > 0) return `${mins}m`
    return `${secs}s`
}

function stepLabel(step: ChecklistStep): string {
    const tone = stepTone(step)
    if (tone === 'success') return 'Success'
    if (tone === 'error') return 'Error'
    if (tone === 'overdue') return 'Overdue'
    const zone = standZone(selected.value)
    const tolerance = lateToleranceMs(selected.value, step)
    const late = formatAccumulatedLateness(
        accumulatedLatenessMs(step, day.value || today(), zone, nowTick.value, tolerance),
    )
    if (late) return late
    const deadline = expectedDeadline(step, day.value || today(), zone)
    if (!deadline) return 'Waiting'
    const left = deadline.getTime() + tolerance - nowTick.value
    if (left < 0) return 'Overdue'
    return formatRemaining(left)
}
</script>

<template>
    <div class="checklists" :class="{ 'checklists--wide': view === 'timeline', 'checklists--tv': tvBoard.active }">
    <div class="page-bar">
        <div class="view-tabs" role="tablist" aria-label="Checklist views">
            <button
                v-for="(item, index) in VIEWS"
                :id="`checklists-tab-${item.id}`"
                :key="item.id"
                type="button"
                role="tab"
                class="view-tab"
                :class="{ 'view-tab--current': view === item.id }"
                :aria-selected="view === item.id"
                :aria-controls="view === item.id ? `checklists-panel-${item.id}` : undefined"
                :tabindex="view === item.id ? 0 : -1"
                @click="setView(item.id)"
                @keydown="onTabKey($event, index)"
            >
                {{ item.label }}
            </button>
        </div>
        <div class="detail-tools">
            <DayPicker v-model="day" :max="maxDay" aria-label="Checklist day" />
            <button
                type="button"
                class="refresh"
                :class="{ 'refresh--busy': refreshing || historyLoading }"
                :disabled="refreshing || historyLoading"
                :aria-busy="refreshing || historyLoading"
                aria-label="Refresh"
                @click="refresh"
            >
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M21 12a9 9 0 1 1-2.2-5.8"/><path d="M21 4v5h-5"/></svg>
                <span>Refresh</span>
            </button>
        </div>
    </div>

    <div
        v-if="view === 'timeline'"
        id="checklists-panel-timeline"
        class="timeline-panel"
        role="tabpanel"
        aria-labelledby="checklists-tab-timeline"
    >
        <p v-if="historyError" class="note">{{ historyError }}</p>
        <p v-else-if="historyLoading && !services.length" class="note">Loading this day…</p>
        <p v-else-if="!day" class="note">Loading…</p>
        <ChecklistTimeline
            v-else
            :services="services"
            :day="day"
            :time-zone="timeZone"
            :now="nowTick"
            :is-today="isToday"
            :tv="tvBoard.active"
            v-model:query="query"
            @open-service="openService"
            @fullscreen="enterTv(true)"
            @exit-tv="exitTv"
        />
        <div v-if="refreshing || historyLoading" class="refresh-cover" role="status">
            <span class="refresh-spinner" aria-hidden="true"></span>
            Refreshing…
        </div>
    </div>

    <div
        v-else
        id="checklists-panel-service"
        class="board"
        role="tabpanel"
        aria-labelledby="checklists-tab-service"
    >
        <aside class="services">
            <h2 class="services-title">Services</h2>
            <EnvFilter class="env-row" />
            <label class="search">
                <span class="search-icon" aria-hidden="true">
                    <svg viewBox="0 0 24 24"><circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/></svg>
                </span>
                <input v-model="query" type="search" placeholder="Search services..." aria-label="Search services">
            </label>
            <p v-if="!day" class="services-empty">Loading…</p>
            <p v-else-if="!source.length" class="services-empty">No checklists for this day.</p>
            <p v-else-if="!services.length" class="services-empty">No services match.</p>
            <ul v-else class="service-list">
                <li v-for="group in services" :key="group.service_name">
                    <button
                        type="button"
                        class="service"
                        :class="{ 'service--current': group.service_name === selectedName }"
                        @click="selectedName = group.service_name"
                    >
                        <span class="service-mark" aria-hidden="true">
                            <svg viewBox="0 0 24 24">
                                <path d="M12 8.4a3.6 3.6 0 1 0 0 7.2 3.6 3.6 0 0 0 0-7.2Z"/>
                                <path d="M19.4 13.1a7.6 7.6 0 0 0 .1-1.1 7.6 7.6 0 0 0-.1-1.1l2-1.6-1.9-3.3-2.4 1a7.8 7.8 0 0 0-1.9-1.1l-.4-2.6h-3.8l-.4 2.6a7.8 7.8 0 0 0-1.9 1.1l-2.4-1-1.9 3.3 2 1.6a7.6 7.6 0 0 0-.1 1.1 7.6 7.6 0 0 0 .1 1.1l-2 1.6 1.9 3.3 2.4-1a7.8 7.8 0 0 0 1.9 1.1l.4 2.6h3.8l.4-2.6a7.8 7.8 0 0 0 1.9-1.1l2.4 1 1.9-3.3-2-1.6Z"/>
                            </svg>
                        </span>
                        <span class="service-copy">
                            <span class="service-name">{{ group.service }}</span>
                            <span v-if="group.description" class="service-desc">{{ group.description }}</span>
                        </span>
                        <span
                            class="dot"
                            :class="{
                                'dot--error': serviceHasError(group),
                                'dot--overdue': !serviceHasError(group) && serviceHasAlert(group),
                            }"
                            :aria-label="serviceHasError(group) ? 'Error' : (serviceHasAlert(group) ? 'Overdue' : 'On time')"
                        ></span>
                    </button>
                </li>
            </ul>
        </aside>

        <section class="detail">
            <p v-if="historyError" class="note">{{ historyError }}</p>
            <p v-else-if="historyLoading && !selected" class="note">Loading this day…</p>
            <p v-else-if="!selected" class="note">Moments show up here after a service registers them.</p>

            <template v-if="selected">
                <header class="service-head">
                    <span class="service-logo" aria-hidden="true">
                        <svg viewBox="0 0 24 24">
                            <path d="M12 8.4a3.6 3.6 0 1 0 0 7.2 3.6 3.6 0 0 0 0-7.2Z"/>
                            <path d="M19.4 13.1a7.6 7.6 0 0 0 .1-1.1 7.6 7.6 0 0 0-.1-1.1l2-1.6-1.9-3.3-2.4 1a7.8 7.8 0 0 0-1.9-1.1l-.4-2.6h-3.8l-.4 2.6a7.8 7.8 0 0 0-1.9 1.1l-2.4-1-1.9 3.3 2 1.6a7.6 7.6 0 0 0-.1 1.1 7.6 7.6 0 0 0 .1 1.1l-2 1.6 1.9 3.3 2.4-1a7.8 7.8 0 0 0 1.9 1.1l.4 2.6h3.8l.4-2.6a7.8 7.8 0 0 0 1.9-1.1l2.4 1 1.9-3.3-2-1.6Z"/>
                        </svg>
                    </span>
                    <div class="service-head-copy">
                        <h1>{{ selected.service }}</h1>
                        <p v-if="selected.description" class="service-blurb">{{ selected.description }}</p>
                    </div>
                </header>

                <TransitionGroup name="card-list" tag="div" class="card-list" move-class="card-list-move">
                    <article
                        v-for="card in selectedCards"
                        :key="card.id"
                        class="card"
                        :class="{ 'card--folded': isFolded(card.id) }"
                    >
                        <button
                            type="button"
                            class="card-head"
                            :aria-expanded="!isFolded(card.id)"
                            @click="toggleFold(card.id)"
                        >
                            <MetaIcon :name="isFolded(card.id) ? 'chevron-right' : 'chevron-down'" />
                            <span class="card-title">{{ card.title || card.id }}</span>
                            <span class="card-count">{{ (card.steps || []).length }}</span>
                            <span
                                class="card-dot"
                                :class="{
                                    'card-dot--error': cardHasError(card),
                                    'card-dot--overdue': !cardHasError(card) && cardHasAlert(card),
                                }"
                                :aria-label="cardHasError(card) ? 'Error' : (cardHasAlert(card) ? 'Overdue' : 'On time')"
                            ></span>
                        </button>
                        <div v-show="!isFolded(card.id)" class="card-body">
                            <div class="table-wrap">
                                <table>
                                    <colgroup>
                                        <col class="col-actual">
                                        <col class="col-expected">
                                        <col class="col-action">
                                        <col class="col-result">
                                        <col class="col-status">
                                    </colgroup>
                                    <thead>
                                        <tr>
                                            <th>Actual</th>
                                            <th>Expected</th>
                                            <th>Action</th>
                                            <th>Result</th>
                                            <th>Status</th>
                                        </tr>
                                    </thead>
                                    <tbody>
                                        <template v-for="step in card.steps" :key="step.name">
                                            <tr
                                                class="step"
                                                :class="{ 'step--open': isStepOpen(card.id, step.name) }"
                                                :aria-expanded="isStepOpen(card.id, step.name)"
                                                @click="toggleStep(card.id, step.name)"
                                            >
                                                <td class="time">{{ clockOf(step.actual_at) }}</td>
                                                <td class="time">{{ expectedLabel(step) }}</td>
                                                <td class="action">{{ step.action || step.name }}</td>
                                                <td class="result">
                                                    <ChecklistResultCell :value="step.result" />
                                                </td>
                                                <td class="status">
                                                    <span class="pill" :class="`pill--${stepTone(step)}`">{{ stepLabel(step) }}</span>
                                                </td>
                                            </tr>
                                            <tr v-if="isStepOpen(card.id, step.name)" class="step-more" @click.stop>
                                                <td colspan="5">
                                                    <div class="step-more-grid">
                                                        <div>
                                                            <span class="step-more-label">Action</span>
                                                            <p>{{ step.action || step.name }}</p>
                                                        </div>
                                                        <div v-if="step.result">
                                                            <span class="step-more-label">Result</span>
                                                            <ChecklistResultCell :value="step.result" expanded />
                                                        </div>
                                                    </div>
                                                </td>
                                            </tr>
                                        </template>
                                        <tr v-if="!card.steps.length">
                                            <td colspan="5" class="empty-row">No steps.</td>
                                        </tr>
                                    </tbody>
                                </table>
                            </div>
                        </div>
                    </article>
                </TransitionGroup>
            </template>
        </section>
        <div v-if="refreshing || historyLoading" class="refresh-cover" role="status">
            <span class="refresh-spinner" aria-hidden="true"></span>
            Refreshing…
        </div>
    </div>
    </div>
</template>

<style scoped>
.page-bar {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.75rem;
    max-width: 1120px;
    margin: 0 auto;
    padding: 0.75rem 1.5rem 0.25rem;
}

.checklists--wide .page-bar {
    max-width: none;
}

.view-tabs {
    display: inline-flex;
    gap: 0.25rem;
    padding: 0.2rem;
    background: #fff;
    border: 1px solid #e7f3e6;
    border-radius: 14px;
}

.view-tab {
    border: 1px solid transparent;
    background: transparent;
    border-radius: 10px;
    padding: 0.4rem 0.85rem;
    font: inherit;
    font-size: 0.875rem;
    font-weight: 400;
    color: var(--gray);
    cursor: pointer;
}

.view-tab:hover {
    background: #f4fbf3;
}

.view-tab--current {
    background: #e8f8e6;
    color: #1f8a38;
}

.view-tab:focus-visible {
    outline: 2px solid #3cae3a;
    outline-offset: 1px;
}

.timeline-panel {
    position: relative;
    padding: 0.5rem 1.5rem 2rem;
    min-width: 0;
}

.checklists--tv .page-bar {
    display: none;
}

.checklists--tv .timeline-panel {
    padding: 0.75rem 1.25rem 1.25rem;
}

.board {
    position: relative;
    display: grid;
    grid-template-columns: 260px minmax(0, 1fr);
    gap: 1.25rem;
    max-width: 1120px;
    margin: 0 auto;
    padding: 0.5rem 1.5rem 2rem;
}

.services {
    background: #fff;
    border: 1px solid #e7f3e6;
    border-radius: 18px;
    padding: 1rem;
    align-self: start;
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
    display: flex;
    align-items: center;
    gap: 0.4rem;
    background: #f4f7f4;
    border-radius: 12px;
    padding: 0.45rem 0.7rem;
    margin-bottom: 0.75rem;
}

.search-icon svg,
.refresh svg {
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

.services-empty,
.note,
.empty-row {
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
}

.service {
    width: 100%;
    display: flex;
    align-items: flex-start;
    gap: 0.55rem;
    border: 0;
    background: transparent;
    border-radius: 12px;
    padding: 0.55rem 0.65rem;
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
    width: 1.35rem;
    height: 1.35rem;
    margin-top: 0.1rem;
    border-radius: 6px;
    background: #e8f8e6;
    display: grid;
    place-items: center;
}

.service-mark svg,
.service-logo svg {
    width: 0.85rem;
    height: 0.85rem;
    fill: none;
    stroke: #3cae3a;
    stroke-width: 1.7;
    stroke-linecap: round;
    stroke-linejoin: round;
}

.service-copy {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
}

.service-name {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.service-desc {
    color: var(--gray);
    font-size: 0.7rem;
    line-height: 1.25;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.dot {
    flex: 0 0 auto;
    width: 0.55rem;
    height: 0.55rem;
    margin-top: 0.4rem;
    border-radius: 50%;
    background: #3cae3a;
}

.dot--overdue {
    background: #f5a524;
}

.dot--error {
    background: #d92d20;
}

.detail-tools {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex: 0 0 auto;
    margin-left: auto;
}

.detail-tools--alone {
    justify-content: flex-end;
    margin: 0 0 1rem;
    width: 100%;
}

.refresh {
    border: 1px solid #e4e4e7;
    background: #fff;
    border-radius: 12px;
    font: inherit;
}

.refresh {
    height: 2.25rem;
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    padding: 0 0.7rem;
    cursor: pointer;
    color: var(--dark);
    font-size: 0.8125rem;
}

.refresh--busy svg {
    animation: refresh-spin 0.7s linear infinite;
}

.refresh-cover {
    position: absolute;
    inset: 0.5rem 1.5rem 2rem;
    z-index: 8;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 0.55rem;
    border-radius: 18px;
    background: rgba(255, 255, 255, 0.72);
    color: #1f8a38;
    font-size: 0.875rem;
}

.refresh-spinner {
    width: 1.1rem;
    height: 1.1rem;
    border: 2px solid #cdebc9;
    border-top-color: #3cae3a;
    border-radius: 50%;
    animation: refresh-spin 0.7s linear infinite;
}

@keyframes refresh-spin {
    to { transform: rotate(360deg); }
}

@media (prefers-reduced-motion: reduce) {
    .refresh--busy svg,
    .refresh-spinner {
        animation: none;
    }
}

.refresh:hover:not(:disabled) {
    background: #f4fbf3;
    border-color: #b7dfb4;
}

.refresh:disabled {
    opacity: 0.5;
    cursor: default;
}

.service-head {
    display: flex;
    align-items: center;
    gap: 0.8rem;
    margin-bottom: 1rem;
}

.service-head-copy {
    min-width: 0;
    flex: 1;
}

.service-head h1 {
    margin: 0;
    font-size: 1.45rem;
    font-weight: 400;
}

.service-logo {
    width: 2.6rem;
    height: 2.6rem;
    border-radius: 14px;
    background: #e8f8e6;
    display: grid;
    place-items: center;
}

.service-logo svg {
    width: 1.25rem;
    height: 1.25rem;
}

.service-blurb {
    margin: 0.2rem 0 0;
    color: var(--gray);
    font-size: 0.875rem;
    font-weight: 300;
}

.card-list {
    position: relative;
    display: flex;
    flex-direction: column;
    gap: 1rem;
}

.card-list-move {
    transition: transform 0.6s cubic-bezier(0.34, 1.56, 0.64, 1);
    will-change: transform;
}

.card-list-enter-active,
.card-list-leave-active {
    transition: all 0.5s cubic-bezier(0.4, 0, 0.2, 1);
}

.card-list-enter-from,
.card-list-leave-to {
    opacity: 0;
    transform: translateY(-8px);
}

.card-list-leave-active {
    position: absolute;
    width: 100%;
}

.card {
    background: #fff;
    border: 1px solid #e7f3e6;
    border-radius: 18px;
    overflow: hidden;
}

.card-head {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    width: 100%;
    margin: 0;
    padding: 0.85rem 1rem;
    border: 0;
    border-bottom: 1px solid #e7f3e6;
    background: #f4faf3;
    color: var(--dark);
    font: inherit;
    text-align: left;
    cursor: pointer;
}

.card--folded .card-head {
    border-bottom: 0;
}

.card-head:hover {
    background: #eef7ec;
}

.card-head :deep(.meta-icon) {
    flex: 0 0 auto;
    color: var(--gray);
}

.card-title {
    flex: 1;
    min-width: 0;
    margin: 0;
    color: var(--dark);
    font-size: 0.95rem;
    font-weight: 400;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.card-count {
    flex: 0 0 auto;
    color: var(--gray);
    font-size: 0.8rem;
    font-weight: 300;
}

.card-dot {
    flex: 0 0 auto;
    width: 0.55rem;
    height: 0.55rem;
    border-radius: 50%;
    background: #3cae3a;
}

.card-dot--overdue {
    background: #f5a524;
}

.card-dot--error {
    background: #d92d20;
}

.card-body {
    padding: 0.35rem 1rem 0.45rem;
}

.pill {
    display: inline-flex;
    align-items: center;
    border-radius: 999px;
    padding: 0.2rem 0.6rem;
    font-size: 0.75rem;
}

.pill--success {
    background: #e8f8e6;
    color: #1f8a38;
}

.pill--waiting {
    background: #f4f4f5;
    color: #6b6b70;
}

.pill--overdue {
    background: #fff4e5;
    color: #b86e00;
}

.pill--error {
    background: #fde8e8;
    color: #b42318;
}

.table-wrap {
    overflow-x: auto;
}

table {
    width: 100%;
    table-layout: fixed;
    border-collapse: collapse;
    font-size: 0.875rem;
}

.col-actual {
    width: 6.5rem;
}

.col-expected {
    width: 10rem;
}

.col-action {
    width: auto;
}

.col-result {
    width: 9.5rem;
}

.col-status {
    width: 5.75rem;
}

th {
    text-align: left;
    font-weight: 300;
    color: var(--gray);
    font-size: 0.75rem;
    padding: 0.45rem 0.6rem;
    border-bottom: 1px solid #eef2ee;
}

td {
    padding: 0.7rem 0.6rem;
    border-bottom: 1px solid #f3f6f3;
    vertical-align: middle;
}

.time {
    white-space: nowrap;
    font-variant-numeric: tabular-nums;
}

.step {
    cursor: pointer;
}

.step:hover td {
    background: #f7fbf6;
}

.step--open td {
    background: #f3faf2;
    border-bottom-color: transparent;
}

.action,
.result {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.step-more td {
    background: #f3faf2;
    padding-top: 0;
}

.step-more-grid {
    display: grid;
    grid-template-columns: minmax(0, 2fr) minmax(12rem, 1fr);
    gap: 1rem 1.5rem;
    padding: 0.15rem 0.15rem 0.7rem;
}

.step-more-grid p {
    margin: 0.2rem 0 0;
    line-height: 1.5;
    white-space: normal;
}

.step-more-label {
    color: var(--gray);
    font-size: 0.7rem;
    letter-spacing: 0.02em;
}

@media (max-width: 800px) {
    .step-more-grid {
        grid-template-columns: 1fr;
    }
}

.status .pill {
    max-width: 100%;
}

@media (max-width: 800px) {
    .board {
        grid-template-columns: 1fr;
    }

    .service-head {
        flex-direction: column;
        align-items: flex-start;
    }

    .detail-tools {
        margin-left: 0;
        width: 100%;
    }
}
</style>
