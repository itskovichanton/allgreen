<script setup lang="ts">
import type { ComponentPublicInstance } from 'vue'
import type { ChecklistStep, ServiceChecklists } from '~/types/checklist'
import {
    accumulatedLatenessMs,
    expectedDeadline,
    formatAccumulatedLateness,
    formatActualLabel,
    formatExpectedLabel,
    lateToleranceMs,
    standZone,
    stepFallsOnDay,
    storedTone,
    toneOfStep,
    type StepTone,
} from '~/utils/checklistSchedule'
import { matchesNeedle, searchNeedle } from '~/utils/checklistSearch'
import { formatInZone, parseApiDate, ymdInZone } from '~/utils/zonedTime'

const props = defineProps<{
    services: ServiceChecklists[]
    day: string
    maxDay: string
    timeZone: string
    now: number
    isToday: boolean
    refreshing?: boolean
    tv?: boolean
}>()

const emit = defineEmits<{
    'open-service': [name: string]
    'fullscreen': []
    'exit-tv': []
    'update:day': [value: string]
    refresh: []
}>()

const query = defineModel<string>('query', { default: '' })

interface TimelineItem {
    key: string
    serviceName: string
    service: string
    step: ChecklistStep
    checklistTitle: string
    tone: StepTone
    hour: number
    minute: number
    clock: string
    expected: string
    actual: string
    sortMs: number
}

interface TimelineColumn {
    name: string
    title: string
    total: number
    happened: number
    showChecklist: boolean
    unplaced: TimelineItem[]
    bands: TimelineItem[][]
    items: TimelineItem[]
}

const HIDDEN_KEY = 'allgreen-timeline-hidden'
const SCALE_KEY = 'allgreen-timeline-scale'
const SMALL_KEY = 'allgreen-timeline-small-step'
const SORT_KEY = 'allgreen-timeline-sort'
const FOLLOW_KEY = 'allgreen-timeline-follow-slot'
type ColumnSort = 'next' | 'name' | 'alert'
const HOURS = Array.from({ length: 24 }, (_, hour) => hour)
const SCALES: { minutes: number, label: string, band: string }[] = [
    { minutes: 15, label: '15 min', band: '9rem' },
    { minutes: 30, label: '30 min', band: '6.5rem' },
    { minutes: 60, label: '1 hour', band: '4.75rem' },
    { minutes: 120, label: '2 hours', band: '3.5rem' },
    { minutes: 240, label: '4 hours', band: '2.75rem' },
]
const SMALL_STEPS: Record<number, number[]> = {
    15: [1, 5],
    30: [1, 5, 10, 15],
    60: [5, 10, 15, 30],
    120: [10, 15, 30, 60],
    240: [15, 30, 60, 120],
}
const SMALL_DEFAULT: Record<number, number> = {
    15: 5,
    30: 10,
    60: 15,
    120: 30,
    240: 60,
}
const TONE_LABELS: Record<StepTone, string> = {
    success: 'Success',
    overdue: 'Overdue',
    error: 'Error',
    waiting: 'Waiting',
}

function readHidden(): string[] {
    if (!import.meta.client) return []
    try {
        const raw = localStorage.getItem(HIDDEN_KEY)
        if (!raw) return []
        const parsed = JSON.parse(raw) as unknown
        if (!Array.isArray(parsed)) return []
        return [...new Set(parsed.map((value) => String(value)).filter(Boolean))]
    } catch {
        return []
    }
}

function readScale(): number {
    if (!import.meta.client) return 60
    try {
        const value = Number(localStorage.getItem(SCALE_KEY))
        return SCALES.some((option) => option.minutes === value) ? value : 60
    } catch {
        return 60
    }
}

function smallOptions(minutes: number): number[] {
    return SMALL_STEPS[minutes] || [5]
}

function clampSmall(minutes: number, step: number): number {
    const options = smallOptions(minutes)
    return options.includes(step) ? step : (SMALL_DEFAULT[minutes] ?? options[0])
}

function readSmall(minutes: number): number {
    if (!import.meta.client) return clampSmall(minutes, 15)
    const value = Number(localStorage.getItem(SMALL_KEY))
    return clampSmall(minutes, value)
}

function readSort(): ColumnSort {
    if (!import.meta.client) return 'name'
    const value = localStorage.getItem(SORT_KEY)
    return value === 'next' || value === 'name' || value === 'alert' ? value : 'name'
}

function store(key: string, value: string) {
    if (!import.meta.client) return
    try {
        localStorage.setItem(key, value)
    } catch {
        /* private mode */
    }
}

const hidden = ref<string[]>([])
const scale = ref<number>(60)
const smallStep = ref<number>(15)
const sort = ref<ColumnSort>('name')
const root = ref<HTMLElement | null>(null)

onMounted(() => {
    hidden.value = readHidden()
    scale.value = readScale()
    smallStep.value = readSmall(scale.value)
    sort.value = readSort()
    followSlot.value = localStorage.getItem(FOLLOW_KEY) === '1'
})
const columnsOpen = ref(false)
const problemsOpen = ref(false)
const expanded = ref<Record<string, boolean>>({})
const opened = ref<Record<string, boolean>>({})
const GAP_HOURS = 2

interface TimeSlot {
    kind: 'band' | 'gap' | 'fold'
    key: string
    from: number
    to: number
    fine: boolean
    group: number
    groupStart: boolean
}
const nowLine = ref<HTMLElement | null>(null)
const cardEls = new Map<string, HTMLElement>()
let scrolledToNow = false

watch(scale, (value) => {
    store(SCALE_KEY, String(value))
    const next = clampSmall(value, smallStep.value)
    if (next !== smallStep.value) smallStep.value = next
})
watch(smallStep, (value) => store(SMALL_KEY, String(clampSmall(scale.value, value))))
watch(sort, (value) => store(SORT_KEY, value))

const bandHeight = computed(() => SCALES.find((option) => option.minutes === scale.value)?.band || '4.75rem')
const smallStepOptions = computed(() => smallOptions(scale.value))
const followSlot = ref(false)
const manualOpen = ref<Record<number, boolean>>({})

watch(followSlot, (on) => {
    store(FOLLOW_KEY, on ? '1' : '0')
    manualOpen.value = {}
})
watch(scale, () => {
    manualOpen.value = {}
})
watch(() => props.day, () => {
    manualOpen.value = {}
})

function showHourLabel(hour: number): boolean {
    if (scale.value === 120) return hour % 2 === 0
    if (scale.value === 240) return hour % 4 === 0
    return true
}

function hourLabel(hour: number): string {
    return `${String(hour).padStart(2, '0')}:00`
}

function clockParts(instant: Date): { hour: number, minute: number, clock: string } {
    const clock = formatInZone(instant, props.timeZone, {
        hour: '2-digit',
        minute: '2-digit',
        hourCycle: 'h23',
    })
    const [hour, minute] = clock.split(':').map(Number)
    return { hour: Number.isFinite(hour) ? hour % 24 : 0, minute: Number.isFinite(minute) ? minute : 0, clock }
}

function onDay(instant: Date | null): instant is Date {
    return !!instant && ymdInZone(instant, props.timeZone) === props.day
}

const toneNow = computed(() => Math.floor(props.now / 60_000) * 60_000)

const closedDay = computed(() => props.day < ymdInZone(new Date(props.now), props.timeZone))

function itemMatches(group: ServiceChecklists, cardTitle: string, item: TimelineItem, needle: string): boolean {
    if (!needle) return true
    if (matchesNeedle(needle, group.service, group.service_name, group.description, cardTitle)) return true
    const step = item.step
    return matchesNeedle(
        needle,
        item.service,
        item.checklistTitle,
        item.expected,
        item.actual,
        item.clock,
        item.tone,
        TONE_LABELS[item.tone],
        step.name,
        step.action,
        step.result,
        step.status,
        step.kind,
        step.schedule,
        step.cron,
        step.expected_at,
        step.actual_at,
    )
}

function buildColumn(group: ServiceChecklists, needle: string): TimelineColumn {
    const zone = standZone(group)
    const cards = group.checklists || []
    const bands: TimelineItem[][] = HOURS.map(() => [])
    const unplaced: TimelineItem[] = []
    const items: TimelineItem[] = []
    let happened = 0
    const closed = closedDay.value
    cards.forEach((card, cardIndex) => {
        (card.steps || []).forEach((step, stepIndex) => {
            if (!stepFallsOnDay(step, props.day, zone || props.timeZone, props.timeZone)) return
            const placeZone = zone || props.timeZone
            const tone = closed
                ? storedTone(step)
                : toneOfStep(step, props.day, placeZone, toneNow.value, lateToleranceMs(group, step))
            const actual = parseApiDate(step.actual_at)
            const deadline = expectedDeadline(step, props.day, placeZone)
            const done = tone === 'success' || tone === 'error'
            let instant: Date | null = null
            if (done) instant = onDay(actual) ? actual : (onDay(deadline) ? deadline : null)
            else instant = onDay(deadline) ? deadline : (onDay(actual) ? actual : null)
            const parts = instant ? clockParts(instant) : null
            const item: TimelineItem = {
                key: `${group.service_name}::${cardIndex}:${card.id}::${stepIndex}:${step.name}`,
                serviceName: group.service_name,
                service: group.service || group.service_name,
                step,
                checklistTitle: card.title || card.id,
                tone,
                hour: parts ? parts.hour : -1,
                minute: parts ? parts.minute : 0,
                clock: parts ? parts.clock : '',
                expected: formatExpectedLabel(step, props.day, zone, props.timeZone),
                actual: actual ? formatActualLabel(actual, zone, props.timeZone, props.day) : '—',
                sortMs: instant ? instant.getTime() : Number.POSITIVE_INFINITY,
            }
            if (!itemMatches(group, card.title || card.id, item, needle)) return
            if (tone !== 'waiting') happened++
            items.push(item)
            if (parts) bands[parts.hour].push(item)
            else unplaced.push(item)
        })
    })
    for (const band of bands) band.sort((a, b) => a.sortMs - b.sortMs)
    return {
        name: group.service_name,
        title: group.service || group.service_name,
        total: items.length,
        happened,
        showChecklist: cards.length > 1,
        unplaced,
        bands,
        items,
    }
}

const columns = computed(() => {
    const needle = searchNeedle(query.value)
    return [...props.services]
        .sort((a, b) => (a.service || '').localeCompare(b.service || '', undefined, { sensitivity: 'base' }))
        .map((group) => buildColumn(group, needle))
        .filter((column) => !needle || column.items.length > 0)
})

function byName(a: TimelineColumn, b: TimelineColumn): number {
    return a.title.localeCompare(b.title, undefined, { sensitivity: 'base' })
        || a.name.localeCompare(b.name, undefined, { sensitivity: 'base' })
}

function nextEventAt(column: TimelineColumn): number {
    const from = props.isToday ? toneNow.value : Number.NEGATIVE_INFINITY
    let best = Number.POSITIVE_INFINITY
    for (const item of column.items) {
        if (item.sortMs >= from && item.sortMs < best) best = item.sortMs
    }
    return best
}

function stepOrigin(): number | null {
    const parts = nowParts.value
    if (!parts) return null
    const minute = parts.hour * 60 + parts.minute
    return Math.floor(minute / scale.value) * scale.value
}

function alertRank(column: TimelineColumn): [number, number] {
    const now = props.isToday ? toneNow.value : Number.POSITIVE_INFINITY
    const origin = stepOrigin()
    let inStep = Number.POSITIVE_INFINITY
    let reached = Number.NEGATIVE_INFINITY
    for (const item of column.items) {
        if (item.tone !== 'error' && item.tone !== 'overdue') continue
        if (!Number.isFinite(item.sortMs) || item.hour < 0) continue
        const minute = item.hour * 60 + item.minute
        if (origin !== null && minute >= origin && minute < origin + scale.value && item.sortMs < inStep) {
            inStep = item.sortMs
        }
        if (item.sortMs <= now && item.sortMs > reached) reached = item.sortMs
    }
    if (Number.isFinite(inStep)) return [0, inStep]
    if (reached > Number.NEGATIVE_INFINITY) return [1, -reached]
    return [2, 0]
}

const visibleColumns = computed(() => {
    const rows = columns.value.filter((column) => !hidden.value.includes(column.name))
    if (sort.value === 'name') return [...rows].sort(byName)
    if (sort.value === 'next') {
        return [...rows].sort((a, b) => nextEventAt(a) - nextEventAt(b) || byName(a, b))
    }
    return [...rows].sort((a, b) => {
        const [aRank, aTime] = alertRank(a)
        const [bRank, bTime] = alertRank(b)
        return aRank - bRank || aTime - bTime || byName(a, b)
    })
})

let beforeMove = new Map<string, { left: number, top: number }>()
let moveArmed = false

function measureColumns(): Map<string, { left: number, top: number }> {
    const map = new Map<string, { left: number, top: number }>()
    if (!root.value) return map
    for (const el of root.value.querySelectorAll<HTMLElement>('.tl-col')) {
        const name = el.dataset.service
        if (!name) continue
        const box = el.getBoundingClientRect()
        map.set(name, { left: box.left, top: box.top })
    }
    return map
}

watch(
    () => visibleColumns.value.map((column) => column.name).join('\0'),
    () => {
        if (!import.meta.client) return
        if (window.matchMedia('(prefers-reduced-motion: reduce)').matches) return
        beforeMove = measureColumns()
        moveArmed = beforeMove.size > 0
    },
)

onUpdated(() => {
    if (!moveArmed || !root.value) return
    moveArmed = false
    const previous = beforeMove
    const moving: HTMLElement[] = []
    for (const el of root.value.querySelectorAll<HTMLElement>('.tl-col')) {
        const name = el.dataset.service
        const from = name ? previous.get(name) : undefined
        if (!from) continue
        const box = el.getBoundingClientRect()
        const dx = from.left - box.left
        const dy = from.top - box.top
        if (Math.abs(dx) < 1 && Math.abs(dy) < 1) continue
        el.classList.add('tl-col--moving')
        el.style.transition = 'none'
        el.style.transform = `translate(${dx}px, ${dy}px)`
        moving.push(el)
    }
    if (!moving.length) return
    requestAnimationFrame(() => {
        requestAnimationFrame(() => {
            for (const el of moving) {
                const finish = (event: TransitionEvent) => {
                    if (event.propertyName !== 'transform') return
                    el.classList.remove('tl-col--moving')
                    el.removeEventListener('transitionend', finish)
                }
                el.addEventListener('transitionend', finish)
                el.style.transition = ''
                el.style.transform = ''
            }
        })
    })
})

function focusWindow(): { from: number, to: number } | null {
    const origin = stepOrigin()
    if (origin === null) return null
    return { from: origin, to: Math.min(origin + scale.value, 24 * 60) }
}

function hourHitsFocus(hour: number, focus: { from: number, to: number } | null): boolean {
    if (!focus) return false
    const start = hour * 60
    return start < focus.to && start + 60 > focus.from
}

const slots = computed((): TimeSlot[] => {
    const busy = new Set<number>()
    for (const column of visibleColumns.value) {
        column.bands.forEach((items, hour) => {
            if (items.length) busy.add(hour)
        })
    }
    const focus = focusWindow()
    const step = clampSmall(scale.value, smallStep.value)
    const result: TimeSlot[] = []
    const pushBand = (from: number, to: number, fine: boolean) => {
        if (to <= from) return
        result.push({ kind: 'band', key: `${fine ? 'f' : 'b'}${from}-${to}`, from, to, fine, group: 0, groupStart: false })
    }
    let hour = 0
    while (hour < 24) {
        if (focus && hourHitsFocus(hour, focus)) {
            const prefix = hour * 60
            if (prefix < focus.from) pushBand(prefix, focus.from, false)
            for (let minute = focus.from; minute < focus.to; minute += step) {
                pushBand(minute, Math.min(minute + step, focus.to), true)
            }
            const lastHourEnd = Math.min(Math.ceil(focus.to / 60) * 60, 24 * 60)
            if (focus.to < lastHourEnd) pushBand(focus.to, lastHourEnd, false)
            hour = Math.ceil(focus.to / 60)
            continue
        }
        if (busy.has(hour)) {
            pushBand(hour * 60, (hour + 1) * 60, false)
            hour++
            continue
        }
        let end = hour
        while (end < 24 && !busy.has(end) && !hourHitsFocus(end, focus)) end++
        if (end - hour >= GAP_HOURS) {
            result.push({ kind: 'gap', key: `g${hour * 60}-${end * 60}`, from: hour * 60, to: end * 60, fine: false, group: 0, groupStart: false })
        } else {
            for (let cursor = hour; cursor < end; cursor++) pushBand(cursor * 60, (cursor + 1) * 60, false)
        }
        hour = end
    }
    return foldScaleSlots(result)
})

function scaleOrigin(minute: number): number {
    return Math.floor(minute / scale.value) * scale.value
}

function currentOrigin(): number | null {
    const parts = nowParts.value
    if (!parts) return null
    return scaleOrigin(parts.hour * 60 + parts.minute)
}

function groupOpen(origin: number): boolean {
    if (Object.prototype.hasOwnProperty.call(manualOpen.value, origin)) return !!manualOpen.value[origin]
    // A past or future day has no current slot, so every scale slot starts folded.
    if (!props.isToday) return false
    if (!followSlot.value || currentOrigin() === null) return true
    return origin === currentOrigin()
}

function toggleGroup(origin: number) {
    manualOpen.value = { ...manualOpen.value, [origin]: !groupOpen(origin) }
}

function collapseAllSlots() {
    const next: Record<number, boolean> = {}
    for (let origin = 0; origin < 24 * 60; origin += scale.value) next[origin] = false
    manualOpen.value = next
}

function setFollow(next: boolean) {
    followSlot.value = next
}

function worstTone(items: TimelineItem[]): StepTone | '' {
    const rank: Record<StepTone, number> = { error: 0, overdue: 1, waiting: 2, success: 3 }
    let worst: StepTone | '' = ''
    for (const item of items) {
        if (!worst || rank[item.tone] < rank[worst]) worst = item.tone
    }
    return worst
}

function foldTone(column: TimelineColumn, slot: TimeSlot): string {
    const tone = worstTone(bandItems(column, slot))
    return tone ? `tl-fold-row--${tone}` : ''
}

function railFoldTone(slot: TimeSlot): string {
    const tone = worstTone(visibleColumns.value.flatMap((column) => bandItems(column, slot)))
    return tone ? `tl-rail-fold--${tone}` : ''
}

function rangeHasItems(from: number, to: number): boolean {
    for (const column of visibleColumns.value) {
        const first = Math.floor(from / 60)
        const last = Math.floor((Math.max(to, from + 1) - 1) / 60)
        for (let hour = first; hour <= last; hour++) {
            for (const item of column.bands[hour] || []) {
                const minute = item.hour * 60 + item.minute
                if (minute >= from && minute < to) return true
            }
        }
    }
    return false
}

function mergeQuiet(slots: TimeSlot[]): TimeSlot[] {
    const merged: TimeSlot[] = []
    for (const slot of slots) {
        const quiet = slot.kind === 'gap' || (slot.kind === 'fold' && !rangeHasItems(slot.from, slot.to))
        const prev = merged[merged.length - 1]
        const prevQuiet = !!prev && (prev.kind === 'gap' || (prev.kind === 'fold' && !rangeHasItems(prev.from, prev.to)))
        if (quiet && prevQuiet) {
            prev.to = slot.to
            prev.kind = 'gap'
            prev.fine = false
            prev.groupStart = false
            prev.key = `g${prev.from}-${prev.to}`
            continue
        }
        if (quiet && slot.kind !== 'gap') {
            merged.push({ ...slot, kind: 'gap', key: `g${slot.from}-${slot.to}`, groupStart: false })
            continue
        }
        merged.push(slot)
    }
    return merged
}

function foldScaleSlots(detailed: TimeSlot[]): TimeSlot[] {
    const pieces = detailed.flatMap((slot) => {
        const size = scale.value
        const parts: TimeSlot[] = []
        let cursor = slot.from
        while (cursor < slot.to) {
            const end = Math.min(slot.to, Math.floor(cursor / size) * size + size, 24 * 60)
            parts.push({ ...slot, key: `${slot.kind}${cursor}-${end}`, from: cursor, to: end })
            cursor = end
        }
        return parts
    })
    const folded: TimeSlot[] = []
    let index = 0
    while (index < pieces.length) {
        const origin = scaleOrigin(pieces[index].from)
        let end = index + 1
        while (end < pieces.length && scaleOrigin(pieces[end].from) === origin) end++
        const chunk = pieces.slice(index, end)
        const from = chunk[0].from
        const to = chunk[chunk.length - 1].to
        const onlyGap = chunk.every((slot) => slot.kind === 'gap')
        if (onlyGap || groupOpen(origin)) {
            chunk.forEach((slot, slotIndex) => {
                slot.group = origin
                slot.groupStart = slotIndex === 0 && !onlyGap
            })
            folded.push(...chunk)
        } else {
            folded.push({
                kind: 'fold',
                key: `fold-${from}-${to}`,
                from,
                to,
                fine: false,
                group: origin,
                groupStart: true,
            })
        }
        index = end
    }
    return mergeQuiet(folded)
}

const tvClock = computed(() => formatInZone(new Date(props.now), props.timeZone, {
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
}))

const tvDate = computed(() => {
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(props.day)
    if (!match) return ''
    const instant = new Date(Date.UTC(Number(match[1]), Number(match[2]) - 1, Number(match[3]), 12))
    return formatInZone(instant, 'UTC', { day: 'numeric', month: 'short' })
})

const sheetColumns = computed(() => props.tv
    ? `4.2rem repeat(${visibleColumns.value.length}, minmax(16rem, 1fr))`
    : `3.4rem repeat(${visibleColumns.value.length}, minmax(0, 240px))`)

const headStyle = computed(() => ({
    gridTemplateColumns: sheetColumns.value,
}))

const boardStyle = computed(() => ({
    '--band': bandHeight.value,
    gridTemplateColumns: sheetColumns.value,
    gridTemplateRows: `auto ${slots.value.map((slot) => {
        if (slot.kind === 'gap' || slot.kind === 'fold') return '2.2rem'
        if (slot.fine) return 'minmax(1.4rem, auto)'
        return 'minmax(var(--band), auto)'
    }).join(' ')}`,
}))

const nowPlacement = computed(() => {
    const parts = nowParts.value
    if (!parts) return null
    const minuteOfDay = parts.hour * 60 + parts.minute
    const index = slots.value.findIndex((slot) => minuteOfDay >= slot.from && minuteOfDay < slot.to)
    if (index < 0) return null
    const slot = slots.value[index]
    const span = slot.to - slot.from
    const top = span > 0 ? ((minuteOfDay - slot.from) / span) * 100 : 0
    return { row: index + 2, top }
})

const stats = computed(() => {
    const totals = { success: 0, overdue: 0, error: 0, waiting: 0 }
    for (const column of visibleColumns.value) {
        for (const item of column.items) totals[item.tone]++
    }
    return totals
})

const problems = computed(() => visibleColumns.value
    .flatMap((column) => column.items.filter((item) => item.tone === 'error' || item.tone === 'overdue'))
    .sort((a, b) => a.sortMs - b.sortMs
        || a.service.localeCompare(b.service, undefined, { sensitivity: 'base' })))

const nowParts = computed(() => {
    if (!props.isToday) return null
    const instant = new Date(props.now)
    if (ymdInZone(instant, props.timeZone) !== props.day) return null
    return clockParts(instant)
})

watch(() => currentOrigin(), () => {
    if (followSlot.value) manualOpen.value = {}
})

function isNowSlot(slot: TimeSlot): boolean {
    const parts = nowParts.value
    if (!parts) return false
    const minute = parts.hour * 60 + parts.minute
    return minute >= slot.from && minute < slot.to
}

function isHidden(name: string): boolean {
    return hidden.value.includes(name)
}

function setHidden(next: string[]) {
    hidden.value = [...new Set(next)]
    store(HIDDEN_KEY, JSON.stringify(hidden.value))
}

function toggleColumn(name: string, visible: boolean) {
    if (visible) setHidden(hidden.value.filter((value) => value !== name))
    else setHidden([...hidden.value, name])
}

function showAll() {
    const names = new Set(columns.value.map((column) => column.name))
    setHidden(hidden.value.filter((value) => !names.has(value)))
}

function hideAll() {
    setHidden([...hidden.value, ...columns.value.map((column) => column.name)])
}

function onColumnToggle(name: string, event: Event) {
    toggleColumn(name, (event.target as HTMLInputElement).checked)
}

function columnOpen(name: string): boolean {
    return !!opened.value[name]
}

function toggleOpened(name: string) {
    opened.value = { ...opened.value, [name]: !opened.value[name] }
}

function toggleItem(key: string) {
    expanded.value = { ...expanded.value, [key]: !expanded.value[key] }
}

function clockLabel(minute: number): string {
    const hour = Math.floor(minute / 60)
    const rest = minute % 60
    if (rest === 0) return hourLabel(hour)
    return `${String(hour).padStart(2, '0')}:${String(rest).padStart(2, '0')}`
}

function showRailLabel(slot: TimeSlot): boolean {
    if (slot.fine || slot.from % 60 !== 0) return true
    return showHourLabel(slot.from / 60)
}

function bandItems(column: TimelineColumn, slot: TimeSlot): TimelineItem[] {
    const items: TimelineItem[] = []
    const first = Math.floor(slot.from / 60)
    const last = Math.floor((slot.to - 1) / 60)
    for (let hour = first; hour <= last; hour++) {
        for (const item of column.bands[hour] || []) {
            const minute = item.hour * 60 + item.minute
            if (minute >= slot.from && minute < slot.to) items.push(item)
        }
    }
    return items
}

function gapLabel(slot: TimeSlot): string {
    return `${clockLabel(slot.from)} – ${clockLabel(slot.to)} · no steps`
}

function successShade(item: TimelineItem): number {
    const text = (item.step.action || item.step.name || '').trim().toLowerCase()
    let hash = 0
    for (let index = 0; index < text.length; index++) hash = (hash * 33 + text.charCodeAt(index)) >>> 0
    return hash % 4
}

function cardTime(item: TimelineItem): string {
    if (!item.clock) return item.expected
    return item.tone === 'waiting' ? `Due ${item.clock}` : item.clock
}

function lateLabel(item: TimelineItem): string {
    if (item.tone !== 'waiting') return ''
    const group = props.services.find((service) => service.service_name === item.serviceName)
    const late = accumulatedLatenessMs(
        item.step,
        props.day,
        standZone(group),
        toneNow.value,
        lateToleranceMs(group, item.step),
    )
    return formatAccumulatedLateness(late)
}

function happenedLabel(item: TimelineItem): string {
    if (!item.step.actual_at || item.actual === '—') return ''
    return `At ${item.actual}`
}

function showSlotTime(item: TimelineItem): boolean {
    const shown = item.clock ? cardTime(item) : item.expected
    if (!happenedLabel(item)) return !!shown && shown !== '—'
    return shown !== item.actual
}

function setCardEl(key: string, el: Element | ComponentPublicInstance | null) {
    if (el instanceof HTMLElement) cardEls.set(key, el)
    else cardEls.delete(key)
}

function scrollBehavior(): ScrollBehavior {
    if (!import.meta.client) return 'auto'
    return window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth'
}

async function openProblem(item: TimelineItem) {
    opened.value = { ...opened.value, [item.serviceName]: true }
    expanded.value = { ...expanded.value, [item.key]: true }
    await nextTick()
    const el = cardEls.get(item.key)
    if (!el) return
    el.scrollIntoView({ block: 'center', inline: 'nearest', behavior: scrollBehavior() })
    el.querySelector<HTMLButtonElement>('.tl-card')?.focus({ preventScroll: true })
}

watch(nowLine, async (el) => {
    if (!el || scrolledToNow) return
    scrolledToNow = true
    await nextTick()
    el.scrollIntoView({ block: 'nearest', behavior: scrollBehavior() })
})

watch(() => props.tv, async (on) => {
    if (!on) return
    await nextTick()
    nowLine.value?.scrollIntoView({ block: 'center', behavior: scrollBehavior() })
})
</script>

<template>
    <div ref="root" class="timeline" :class="{ 'timeline--tv': tv }">
        <div class="tl-toolbar">
            <time v-if="tv" class="tl-tv-clock">{{ tvDate }} {{ tvClock }}</time>
            <div class="tl-chrome">
                <DayPicker
                    :model-value="day"
                    :max="maxDay"
                    aria-label="Checklist day"
                    @update:model-value="emit('update:day', $event)"
                />
                <button
                    type="button"
                    class="tl-btn tl-btn--icon"
                    :class="{ 'tl-btn--busy': refreshing }"
                    :disabled="refreshing"
                    title="Refresh"
                    aria-label="Refresh"
                    @click="emit('refresh')"
                >
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M21 12a9 9 0 1 1-2.2-5.8"/><path d="M21 4v5h-5"/></svg>
                </button>
                <EnvFilter />
                <label class="tl-search">
                    <span class="tl-sr">Search checklists</span>
                    <input v-model="query" type="search" placeholder="Search..." aria-label="Search checklists">
                </label>
                <label class="tl-scale">
                    <span>Scale</span>
                    <select v-model.number="scale">
                        <option v-for="option in SCALES" :key="option.minutes" :value="option.minutes">{{ option.label }}</option>
                    </select>
                </label>
                <label class="tl-scale">
                    <span>Step in slot</span>
                    <select v-model.number="smallStep" :disabled="!isToday" aria-label="Step inside the current scale slot">
                        <option v-for="option in smallStepOptions" :key="option" :value="option">{{ option }} min</option>
                    </select>
                </label>
                <button
                    type="button"
                    class="tl-btn tl-btn--icon"
                    :class="{ 'tl-btn--on': followSlot }"
                    :aria-pressed="followSlot"
                    :disabled="!isToday"
                    title="Current slot only"
                    aria-label="Current slot only"
                    @click="setFollow(!followSlot)"
                >
                    <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8"/><path d="M12 8v5l3 2"/></svg>
                </button>
                <button
                    type="button"
                    class="tl-btn tl-btn--icon"
                    title="Collapse slots"
                    aria-label="Collapse slots"
                    @click="collapseAllSlots"
                >
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m7 11 5-5 5 5"/><path d="m7 17 5-5 5 5"/></svg>
                </button>
                <label class="tl-scale">
                    <span>Sort</span>
                    <select v-model="sort" aria-label="Column order">
                        <option value="next">Nearest event</option>
                        <option value="name">By name</option>
                        <option value="alert">Problematic</option>
                    </select>
                </label>
                <button
                    type="button"
                    class="tl-btn tl-btn--icon"
                    :class="{ 'tl-btn--on': columnsOpen }"
                    :aria-expanded="columnsOpen"
                    aria-controls="timeline-columns"
                    title="Columns"
                    aria-label="Columns"
                    @click="columnsOpen = !columnsOpen"
                >
                    <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="4" width="4" height="16" rx="1"/><rect x="10" y="4" width="4" height="16" rx="1"/><rect x="16" y="4" width="4" height="16" rx="1"/></svg>
                </button>
                <button
                    v-if="!tv"
                    type="button"
                    class="tl-btn tl-btn--icon tl-fullscreen"
                    title="Fullscreen"
                    aria-label="Fullscreen"
                    @click="emit('fullscreen')"
                >
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 9V4h5"/><path d="M20 9V4h-5"/><path d="M4 15v5h5"/><path d="M20 15v5h-5"/></svg>
                </button>
            </div>
            <button
                v-if="tv"
                type="button"
                class="tl-btn tl-btn--icon"
                title="Exit fullscreen"
                aria-label="Exit fullscreen"
                @click="emit('exit-tv')"
            >
                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 4H4v5"/><path d="M15 4h5v5"/><path d="M9 20H4v-5"/><path d="M15 20h5v-5"/></svg>
            </button>
            <ul class="tl-stats" aria-label="Day summary">
                <li class="pill pill--plain">{{ visibleColumns.length }} services</li>
                <li class="pill pill--success">{{ stats.success }} on time</li>
                <li class="pill pill--overdue">{{ stats.overdue }} overdue</li>
                <li class="pill pill--error">{{ stats.error }} errors</li>
                <li class="pill pill--waiting">{{ stats.waiting }} waiting</li>
            </ul>
        </div>

        <fieldset v-if="columnsOpen" id="timeline-columns" class="tl-columns">
            <legend>Columns</legend>
            <div class="tl-columns-actions">
                <button type="button" class="tl-btn tl-btn--icon" title="Show all" aria-label="Show all" @click="showAll">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/></svg>
                </button>
                <button type="button" class="tl-btn tl-btn--icon" title="Hide all" aria-label="Hide all" @click="hideAll">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M3 3l18 18"/><path d="M10.6 6.1A10 10 0 0 1 12 6c6 0 10 6 10 6a18 18 0 0 1-3.7 4.4"/><path d="M6.7 6.7C4 8.6 2 12 2 12s4 7 10 7a10 10 0 0 0 4.4-1"/><path d="M9.9 9.9a3 3 0 0 0 4.2 4.2"/></svg>
                </button>
            </div>
            <p v-if="!columns.length" class="tl-note">No services in this list.</p>
            <ul v-else class="tl-columns-list">
                <li v-for="column in columns" :key="column.name">
                    <label>
                        <input
                            type="checkbox"
                            :checked="!isHidden(column.name)"
                            @change="onColumnToggle(column.name, $event)"
                        >
                        <span>{{ column.title }}</span>
                    </label>
                </li>
            </ul>
        </fieldset>

        <p v-if="!services.length" class="tl-note">No checklists for this day.</p>
        <p v-else-if="!columns.length" class="tl-note">No cards match.</p>
        <p v-else-if="!visibleColumns.length" class="tl-note">Turn on a service to see its day.</p>

        <div v-else class="tl-scroll">
            <div class="tl-pin" :style="headStyle">
                <div class="tl-pin-rail"></div>
                <header v-for="column in visibleColumns" :key="column.name" class="tl-head">
                    <div class="tl-head-row">
                        <button
                            type="button"
                            class="tl-fold"
                            :aria-expanded="columnOpen(column.name)"
                            :aria-label="columnOpen(column.name) ? `Collapse ${column.title}` : `Expand ${column.title}`"
                            @click="toggleOpened(column.name)"
                        >
                            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg>
                        </button>
                        <button type="button" class="tl-head-name" :title="`Open ${column.title} by service`" @click="emit('open-service', column.name)">
                            {{ column.title }}
                        </button>
                        <span class="tl-head-count">{{ column.happened }}/{{ column.total }}</span>
                    </div>
                    <div
                        class="tl-progress"
                        role="progressbar"
                        aria-valuemin="0"
                        :aria-valuemax="column.total"
                        :aria-valuenow="column.happened"
                        :aria-label="`${column.title}: ${column.happened} of ${column.total} steps happened`"
                    >
                        <span :style="{ width: column.total ? `${(column.happened / column.total) * 100}%` : '0%' }"></span>
                    </div>
                </header>
            </div>
        <div class="tl-board" :style="boardStyle">
            <div class="tl-rail">
                <div class="tl-rail-head"></div>
                <template v-for="slot in slots" :key="slot.key">
                    <div v-if="slot.kind === 'band'" class="tl-rail-hour" :class="{ 'tl-rail-hour--fine': slot.fine }">
                        <button
                            v-if="slot.groupStart"
                            type="button"
                            class="tl-slot-toggle"
                            :aria-expanded="true"
                            :aria-label="`Collapse ${clockLabel(slot.from)}`"
                            @click="toggleGroup(slot.group)"
                        >
                            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg>
                        </button>
                        <span v-if="showRailLabel(slot)">{{ clockLabel(slot.from) }}</span>
                    </div>
                    <div v-else-if="slot.kind === 'fold'" class="tl-rail-fold" :class="railFoldTone(slot)">
                        <button
                            type="button"
                            class="tl-slot-toggle"
                            :aria-expanded="false"
                            :aria-label="`Expand ${clockLabel(slot.from)}`"
                            @click="toggleGroup(slot.group)"
                        >
                            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg>
                            <span>{{ clockLabel(slot.from) }}</span>
                        </button>
                    </div>
                    <div v-else class="tl-rail-gap"></div>
                </template>
            </div>

            <section
                v-for="(column, index) in visibleColumns"
                :key="column.name"
                class="tl-col"
                :class="{ 'tl-col--open': columnOpen(column.name) }"
                :data-service="column.name"
                :style="{ gridColumn: index + 2 }"
                :aria-label="column.title"
            >
                <div class="tl-unplaced">
                    <header class="tl-head tl-head--inline">
                        <div class="tl-head-row">
                            <button
                                type="button"
                                class="tl-fold"
                                :aria-expanded="columnOpen(column.name)"
                                :aria-label="columnOpen(column.name) ? `Collapse ${column.title}` : `Expand ${column.title}`"
                                @click="toggleOpened(column.name)"
                            >
                                <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg>
                            </button>
                            <button type="button" class="tl-head-name" :title="`Open ${column.title} by service`" @click="emit('open-service', column.name)">
                                {{ column.title }}
                            </button>
                            <span class="tl-head-count">{{ column.happened }}/{{ column.total }}</span>
                        </div>
                        <div
                            class="tl-progress"
                            role="progressbar"
                            aria-valuemin="0"
                            :aria-valuemax="column.total"
                            :aria-valuenow="column.happened"
                            :aria-label="`${column.title}: ${column.happened} of ${column.total} steps happened`"
                        >
                            <span :style="{ width: column.total ? `${(column.happened / column.total) * 100}%` : '0%' }"></span>
                        </div>
                    </header>
                    <ul v-if="column.unplaced.length" class="tl-off">
                        <li
                            v-for="item in column.unplaced"
                            :key="item.key"
                            v-memo="[item.tone, item.expected, item.actual, expanded[item.key] ? 1 : 0]"
                            :ref="(el) => setCardEl(item.key, el)"
                        >
                            <button
                                type="button"
                                class="tl-card tl-card--compact"
                                :class="[`tl-card--${item.tone}`, item.tone === 'success' ? `tl-card--shade-${successShade(item)}` : '']"
                                :aria-expanded="!!expanded[item.key]"
                                @click="toggleItem(item.key)"
                            >
                                <span class="tl-icon" :class="`tl-icon--${item.tone}`" aria-hidden="true">
                                    <svg v-if="item.tone === 'success'" viewBox="0 0 24 24"><path d="M6 12.5 10.2 16.5 18 8"/></svg>
                                    <svg v-else-if="item.tone === 'overdue'" viewBox="0 0 24 24"><path d="M12 7v6"/><path d="M12 16.5v.5"/></svg>
                                    <svg v-else-if="item.tone === 'error'" viewBox="0 0 24 24"><path d="m8 8 8 8"/><path d="m16 8-8 8"/></svg>
                                </span>
                                <span class="tl-card-copy">
                                    <span class="tl-card-action">{{ item.step.action || item.step.name }}</span>
                                    <span v-if="item.step.result" class="tl-card-result">{{ item.step.result }}</span>
                                    <span v-if="lateLabel(item)" class="tl-card-late">{{ lateLabel(item) }}</span>
                                    <span v-if="happenedLabel(item)" class="tl-card-at">{{ happenedLabel(item) }}</span>
                                    <span v-if="column.showChecklist" class="tl-card-list">{{ item.checklistTitle }}</span>
                                </span>
                                <span v-if="showSlotTime(item)" class="tl-card-time">{{ item.expected }}</span>
                            </button>
                            <dl v-if="expanded[item.key]" class="tl-detail">
                                <div><dt>Expected</dt><dd>{{ item.expected }}</dd></div>
                                <div><dt>Actual</dt><dd>{{ item.actual }}</dd></div>
                                <div><dt>Status</dt><dd><span class="pill" :class="`pill--${item.tone}`">{{ TONE_LABELS[item.tone] }}</span></dd></div>
                                <div><dt>Result</dt><dd><ChecklistResultCell :value="item.step.result" expanded /></dd></div>
                            </dl>
                        </li>
                    </ul>
                </div>

                <template v-for="slot in slots" :key="slot.key">
                    <div
                        v-if="slot.kind === 'band'"
                        class="tl-band"
                        :class="{
                            'tl-band--empty': !bandItems(column, slot).length,
                            'tl-band--now': isNowSlot(slot),
                            'tl-band--fine': slot.fine,
                        }"
                    >
                        <span class="tl-band-hour">{{ clockLabel(slot.from) }}</span>
                        <button
                            v-if="slot.groupStart"
                            type="button"
                            class="tl-slot-toggle tl-slot-toggle--band"
                            :aria-expanded="true"
                            :aria-label="`Collapse ${clockLabel(slot.from)}`"
                            @click="toggleGroup(slot.group)"
                        >
                            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg>
                        </button>
                        <div v-if="isNowSlot(slot) && nowPlacement" class="tl-now-local" :style="{ top: `${nowPlacement.top}%` }">
                            <span class="tl-now-pill"><span class="tl-sr">Now </span>{{ nowParts?.clock }}</span>
                        </div>
                        <div
                            v-for="item in bandItems(column, slot)"
                            :key="item.key"
                            v-memo="[item.tone, item.expected, item.actual, expanded[item.key] ? 1 : 0]"
                            :ref="(el) => setCardEl(item.key, el)"
                            class="tl-item"
                        >
                        <span class="tl-dot" :class="`tl-dot--${item.tone}`" aria-hidden="true"></span>
                        <button
                            type="button"
                            class="tl-card"
                            :class="[`tl-card--${item.tone}`, item.tone === 'success' ? `tl-card--shade-${successShade(item)}` : '']"
                            :aria-expanded="!!expanded[item.key]"
                            @click="toggleItem(item.key)"
                        >
                            <span class="tl-icon" :class="`tl-icon--${item.tone}`" aria-hidden="true">
                                <svg v-if="item.tone === 'success'" viewBox="0 0 24 24"><path d="M6 12.5 10.2 16.5 18 8"/></svg>
                                <svg v-else-if="item.tone === 'overdue'" viewBox="0 0 24 24"><path d="M12 7v6"/><path d="M12 16.5v.5"/></svg>
                                <svg v-else-if="item.tone === 'error'" viewBox="0 0 24 24"><path d="m8 8 8 8"/><path d="m16 8-8 8"/></svg>
                            </span>
                            <span class="tl-card-copy">
                                <span class="tl-card-action">{{ item.step.action || item.step.name }}</span>
                                <span v-if="item.step.result" class="tl-card-result">{{ item.step.result }}</span>
                                <span v-if="lateLabel(item)" class="tl-card-late">{{ lateLabel(item) }}</span>
                                <span v-if="happenedLabel(item)" class="tl-card-at">{{ happenedLabel(item) }}</span>
                                <span v-if="column.showChecklist" class="tl-card-list">{{ item.checklistTitle }}</span>
                                <span v-if="showSlotTime(item)" class="tl-card-time">{{ cardTime(item) }}</span>
                            </span>
                        </button>
                        <dl v-if="expanded[item.key]" class="tl-detail">
                            <div><dt>Expected</dt><dd>{{ item.expected }}</dd></div>
                            <div><dt>Actual</dt><dd>{{ item.actual }}</dd></div>
                            <div><dt>Status</dt><dd><span class="pill" :class="`pill--${item.tone}`">{{ TONE_LABELS[item.tone] }}</span></dd></div>
                            <div><dt>Result</dt><dd><ChecklistResultCell :value="item.step.result" expanded /></dd></div>
                        </dl>
                    </div>
                    </div>
                    <button
                        v-else-if="slot.kind === 'fold'"
                        type="button"
                        class="tl-fold-row"
                        :class="foldTone(column, slot)"
                        :aria-expanded="false"
                        @click="toggleGroup(slot.group)"
                    >
                        <span>{{ clockLabel(slot.from) }} – {{ clockLabel(slot.to) }}</span>
                        <span>{{ bandItems(column, slot).length }}</span>
                    </button>
                    <div v-else class="tl-gap" :class="{ 'tl-gap--now': isNowSlot(slot) }">
                        <div v-if="isNowSlot(slot) && nowPlacement" class="tl-now-local" :style="{ top: `${nowPlacement.top}%` }">
                            <span class="tl-now-pill"><span class="tl-sr">Now </span>{{ nowParts?.clock }}</span>
                        </div>
                        <span class="tl-gap-label">{{ gapLabel(slot) }}</span>
                    </div>
                </template>
            </section>

            <template v-for="(slot, slotIndex) in slots" :key="`skip-${slot.key}`">
                <div v-if="slot.kind === 'gap'" class="tl-skip" :style="{ gridRow: slotIndex + 2 }">
                    <span>{{ gapLabel(slot) }}</span>
                </div>
            </template>

            <div v-if="nowPlacement" class="tl-now" :style="{ gridRow: nowPlacement.row }">
                <div ref="nowLine" class="tl-now-line" :style="{ top: `${nowPlacement.top}%` }">
                    <span class="tl-now-pill">
                        <span class="tl-sr">Now </span>{{ nowParts.clock }}
                    </span>
                </div>
            </div>
        </div>
        </div>

        <section
            v-if="problems.length"
            class="tl-problems"
            :class="{ 'tl-problems--open': problemsOpen }"
            aria-labelledby="timeline-problems-title"
        >
            <h2 id="timeline-problems-title">
                <button
                    type="button"
                    class="tl-problems-toggle"
                    :aria-expanded="problemsOpen"
                    aria-controls="timeline-problems-list"
                    @click="problemsOpen = !problemsOpen"
                >
                    <svg class="tl-problems-chevron" viewBox="0 0 24 24" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg>
                    Problems ({{ problems.length }})
                </button>
            </h2>
            <div v-show="problemsOpen" id="timeline-problems-list" class="tl-problems-scroll">
                <table class="tl-problems-table">
                    <thead>
                        <tr>
                            <th scope="col">Status</th>
                            <th scope="col">Service</th>
                            <th scope="col">Step</th>
                            <th scope="col">Time</th>
                            <th scope="col">Result</th>
                            <th scope="col"><span class="tl-sr">Open</span></th>
                        </tr>
                    </thead>
                    <tbody>
                        <tr v-for="item in problems" :key="item.key">
                            <td><span class="pill" :class="`pill--${item.tone}`">{{ TONE_LABELS[item.tone] }}</span></td>
                            <td class="tl-problem-service">{{ item.service }}</td>
                            <td class="tl-problem-action">{{ item.step.action || item.step.name }}</td>
                            <td class="tl-problem-time">{{ item.clock || item.expected }}</td>
                            <td class="tl-problem-result">{{ item.step.result || '—' }}</td>
                            <td class="tl-problem-open">
                                <button type="button" class="tl-btn tl-btn--icon" title="Open" aria-label="Open" @click="openProblem(item)">
                                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M7 17 17 7"/><path d="M9 7h8v8"/></svg>
                                </button>
                            </td>
                        </tr>
                    </tbody>
                </table>
            </div>
        </section>
    </div>
</template>

<style scoped>
.timeline {
    font-weight: 400;
    display: flex;
    flex-direction: column;
    gap: 1rem;
    min-width: 0;
    flex: 1;
    min-height: 0;
}

.tl-toolbar {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.6rem 0.9rem;
}

.tl-chrome {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.6rem 0.9rem;
    min-width: 0;
}

.tl-chrome :deep(.day-trigger) {
    height: 2rem;
    padding: 0 0.65rem;
    border-radius: 10px;
    font-size: 0.8125rem;
}

.tl-chrome :deep(.day-panel) {
    left: 0;
    right: auto;
    z-index: 50;
}

.tl-tv-clock {
    font-size: 1.25rem;
    font-variant-numeric: tabular-nums;
}

.tl-search input {
    width: 12rem;
    border: 0;
    background: #f4f7f4;
    border-radius: 12px;
    padding: 0.45rem 0.7rem;
    font: inherit;
    font-size: 0.8125rem;
    color: var(--dark);
    outline: none;
}

.tl-scale {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    font-size: 0.8125rem;
    color: var(--gray);
}

.tl-scale select {
    border: 1px solid #e4e4e7;
    border-radius: 10px;
    background: #fff;
    padding: 0.3rem 0.5rem;
    font: inherit;
    color: var(--dark);
}

.tl-btn {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    border: 1px solid #e4e4e7;
    background: #fff;
    border-radius: 10px;
    padding: 0.3rem 0.7rem;
    font: inherit;
    font-size: 0.8125rem;
    color: var(--dark);
    cursor: pointer;
}

.tl-btn--icon {
    width: 2rem;
    height: 2rem;
    padding: 0;
    justify-content: center;
}

.tl-btn--busy svg {
    animation: tl-refresh-spin 0.7s linear infinite;
}

@keyframes tl-refresh-spin {
    to { transform: rotate(360deg); }
}

.tl-btn svg {
    width: 0.95rem;
    height: 0.95rem;
    flex: 0 0 auto;
    fill: none;
    stroke: currentColor;
    stroke-width: 2;
    stroke-linecap: round;
    stroke-linejoin: round;
}

.tl-btn:hover:not(:disabled),
.tl-btn--on {
    background: #f4fbf3;
    border-color: #b7dfb4;
}

.tl-btn:disabled {
    opacity: 0.45;
    cursor: default;
}

.tl-stats {
    list-style: none;
    margin: 0 0 0 auto;
    padding: 0;
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
}

.pill {
    display: inline-flex;
    align-items: center;
    border-radius: 999px;
    padding: 0.2rem 0.6rem;
    font-size: 0.75rem;
    white-space: nowrap;
}

.pill--plain {
    background: #fff;
    border: 1px solid #e7f3e6;
    color: var(--dark);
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

.tl-columns {
    margin: 0;
    background: #fff;
    border: 1px solid #e7f3e6;
    border-radius: 18px;
    padding: 0.8rem 1rem 1rem;
}

.tl-columns legend {
    padding: 0 0.3rem;
    font-size: 0.875rem;
}

.tl-columns-actions {
    display: flex;
    gap: 0.4rem;
    margin-bottom: 0.7rem;
}

.tl-columns-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: grid;
    grid-template-columns: repeat(auto-fill, minmax(12rem, 1fr));
    gap: 0.35rem 1rem;
}

.tl-columns-list label {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    font-size: 0.8125rem;
    cursor: pointer;
}

.tl-columns-list input {
    accent-color: #3cae3a;
}

.tl-note {
    margin: 0;
    color: var(--gray);
    font-size: 0.875rem;
}

.tl-scroll {
    flex: 1;
    min-height: 0;
    overflow: auto;
}

.tl-pin {
    position: sticky;
    top: 0;
    z-index: 6;
    display: grid;
    column-gap: 0.75rem;
    align-items: stretch;
    background: #fff;
    padding-bottom: 0.6rem;
}

.tl-pin-rail {
    position: sticky;
    left: 0;
    z-index: 1;
    background: #fff;
}

.tl-rail-head,
.tl-unplaced:not(:has(.tl-off)) {
    min-height: 0;
    height: 0;
}

.tl-board {
    position: relative;
    display: grid;
    column-gap: 0.75rem;
    padding-bottom: 0.5rem;
}

.tl-rail,
.tl-col {
    grid-row: 1 / -1;
    display: grid;
    grid-template-rows: subgrid;
    min-width: 0;
}

.tl-col {
    transition: transform 0.55s cubic-bezier(0.22, 1, 0.36, 1);
}

.tl-col--moving {
    z-index: 5;
}

.tl-rail {
    grid-column: 1;
    position: sticky;
    left: 0;
    z-index: 2;
    background: #fff;
}

.tl-rail-hour {
    border-top: 1px solid #f1f5f1;
    padding-top: 0.25rem;
    color: var(--gray);
    font-size: 0.75rem;
    font-variant-numeric: tabular-nums;
}

.tl-rail-hour--fine {
    background: #f4fbf4;
    color: #1f8a38;
    font-size: 0.68rem;
}

.tl-rail-hour,
.tl-rail-fold {
    display: flex;
    align-items: flex-start;
    gap: 0.05rem;
}

.tl-slot-toggle {
    display: inline-flex;
    align-items: center;
    gap: 0.05rem;
    border: 0;
    background: transparent;
    padding: 0;
    color: var(--gray);
    font: inherit;
    font-size: 0.68rem;
    cursor: pointer;
}

.tl-slot-toggle svg {
    width: 0.75rem;
    height: 0.75rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 2;
    stroke-linecap: round;
    stroke-linejoin: round;
}

.tl-slot-toggle[aria-expanded='true'] svg {
    transform: rotate(90deg);
}

.tl-slot-toggle--band {
    display: none;
}

.tl-fold-row--success {
    background: #e8f8e6;
    color: #14662a;
    border-top-color: #b7dfb4;
}

.tl-fold-row--overdue {
    background: #fff4e5;
    color: #8a5a00;
    border-top-color: #f5d7a1;
}

.tl-fold-row--error {
    background: #fde8e8;
    color: #b42318;
    border-top-color: #f6c9c5;
}

.tl-fold-row--waiting {
    background: #f4f4f5;
    color: #4b4b50;
    border-top-color: #e4e4e7;
}

.tl-fold-row--success span:last-child,
.tl-fold-row--overdue span:last-child,
.tl-fold-row--error span:last-child,
.tl-fold-row--waiting span:last-child {
    border-radius: 999px;
    min-width: 1.15rem;
    padding: 0 0.35rem;
    text-align: center;
    color: #fff;
}

.tl-fold-row--success span:last-child { background: #3cae3a; }
.tl-fold-row--overdue span:last-child { background: #f5a524; }
.tl-fold-row--error span:last-child { background: #d92d20; }
.tl-fold-row--waiting span:last-child { background: #8e8e93; }

.tl-rail-fold--success .tl-slot-toggle { color: #14662a; }
.tl-rail-fold--overdue .tl-slot-toggle { color: #8a5a00; }
.tl-rail-fold--error .tl-slot-toggle { color: #b42318; }
.tl-rail-fold--waiting .tl-slot-toggle { color: #4b4b50; }

.tl-fold-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.4rem;
    width: 100%;
    border: 0;
    border-top: 1px solid #e7f3e6;
    background: #f7faf7;
    color: var(--gray);
    font: inherit;
    font-size: 0.75rem;
    font-variant-numeric: tabular-nums;
    padding: 0.25rem 0.5rem;
    cursor: pointer;
    text-align: left;
}

.tl-rail-gap,
.tl-gap {
    border-top: 1px dashed #c5d7c5;
    background: repeating-linear-gradient(
        -45deg,
        #f7faf7,
        #f7faf7 5px,
        #e6f0e6 5px,
        #e6f0e6 6px
    );
}

.tl-gap {
    display: flex;
    align-items: center;
    justify-content: center;
    min-width: 0;
}

.tl-gap-label {
    display: none;
}

.tl-skip {
    grid-column: 1 / -1;
    z-index: 2;
    display: flex;
    align-items: center;
    justify-content: center;
    pointer-events: none;
    color: #5c665c;
    font-size: 0.75rem;
}

.tl-skip span {
    background: #f4f7f4;
    border: 1px dashed #c5d7c5;
    border-radius: 999px;
    padding: 0.12rem 0.6rem;
    font-variant-numeric: tabular-nums;
}

.tl-fold {
    display: none;
    flex: 0 0 auto;
    width: 1.6rem;
    height: 1.6rem;
    place-items: center;
    border: 0;
    border-radius: 8px;
    background: #f4f7f4;
    color: var(--gray);
    padding: 0;
    cursor: pointer;
}

.tl-fold svg {
    width: 0.9rem;
    height: 0.9rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 2;
    stroke-linecap: round;
    stroke-linejoin: round;
}

.tl-col--open .tl-fold svg {
    transform: rotate(90deg);
}

.tl-head,
.tl-band,
.tl-item {
    min-width: 0;
    max-width: 100%;
}

.tl-head {
    align-self: stretch;
    background: #fff;
    border: 1px solid #e7f3e6;
    border-radius: 18px;
    padding: 0.8rem 0.9rem;
    display: flex;
    flex-direction: column;
    gap: 0.55rem;
}

.tl-head--inline {
    display: none;
}

.tl-head-row {
    display: flex;
    align-items: baseline;
    gap: 0.5rem;
}

.tl-head-name {
    flex: 1;
    min-width: 0;
    border: 0;
    background: transparent;
    padding: 0;
    font: inherit;
    font-size: 0.95rem;
    color: var(--dark);
    text-align: left;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    cursor: pointer;
}

.tl-head-name:hover {
    color: #1f8a38;
}

.tl-head-count {
    flex: 0 0 auto;
    color: var(--gray);
    font-size: 0.8125rem;
    font-variant-numeric: tabular-nums;
}

.tl-progress {
    height: 0.4rem;
    border-radius: 999px;
    background: #eef2ee;
    overflow: hidden;
}

.tl-progress span {
    display: block;
    height: 100%;
    border-radius: inherit;
    background: #3cae3a;
    transition: width 0.3s ease;
}

.tl-off {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
}

.tl-band {
    position: relative;
    border-top: 1px solid #f1f5f1;
    padding: 0.4rem 0 0.4rem 1.6rem;
    display: flex;
    flex-direction: column;
    gap: 0.4rem;
}

.tl-band--fine {
    background: #f4fbf4;
    padding-top: 0.12rem;
    padding-bottom: 0.12rem;
}

.tl-band::before {
    content: '';
    position: absolute;
    top: 0;
    bottom: 0;
    left: 0.7rem;
    width: 2px;
    background: #e7f3e6;
}

.tl-band-hour,
.tl-now-local {
    display: none;
}

.tl-item {
    position: relative;
}

.tl-dot {
    position: absolute;
    top: 0.95rem;
    left: calc(-0.9rem - 0.275rem + 1px);
    width: 0.55rem;
    height: 0.55rem;
    border-radius: 50%;
    background: #3cae3a;
    z-index: 1;
}

.tl-dot--overdue {
    background: #f5a524;
}

.tl-dot--error {
    background: #d92d20;
}

.tl-dot--waiting {
    background: #fff;
    box-shadow: inset 0 0 0 1.5px #a1a1a6;
}

.tl-card {
    width: 100%;
    min-width: 0;
    display: flex;
    align-items: flex-start;
    gap: 0.55rem;
    border: 1px solid transparent;
    border-radius: 14px;
    padding: 0.6rem 0.7rem;
    font: inherit;
    font-weight: 400;
    text-align: left;
    color: var(--dark);
    cursor: pointer;
}

.tl-card:focus-visible {
    outline: 2px solid #3cae3a;
    outline-offset: 1px;
}

.tl-card--success {
    background: #e8f8e6;
    border-color: #cdebc9;
}

.tl-card--success.tl-card--shade-0 {
    background: #f5fbf4;
    border-color: #d8f0d5;
}

.tl-card--success.tl-card--shade-1 {
    background: #e8f8e6;
    border-color: #cdebc9;
}

.tl-card--success.tl-card--shade-2 {
    background: #d4f0d0;
    border-color: #b3e0ad;
}

.tl-card--success.tl-card--shade-3 {
    background: #c2e8bc;
    border-color: #9cd496;
}

.tl-card--overdue {
    background: #fff4e5;
    border-color: #fbe0b8;
}

.tl-card--error {
    background: #fde8e8;
    border-color: #f6c9c5;
}

.tl-card--waiting {
    background: #f4f4f5;
    border-color: #e4e4e7;
}

.tl-card--compact {
    align-items: center;
    padding: 0.35rem 0.55rem;
    border-radius: 10px;
    font-size: 0.75rem;
}

.tl-icon {
    flex: 0 0 auto;
    width: 1.15rem;
    height: 1.15rem;
    border-radius: 50%;
    display: grid;
    place-items: center;
}

.tl-card--compact .tl-icon {
    width: 0.95rem;
    height: 0.95rem;
}

.tl-icon svg {
    width: 70%;
    height: 70%;
    fill: none;
    stroke: #fff;
    stroke-width: 2.6;
    stroke-linecap: round;
    stroke-linejoin: round;
}

.tl-icon--success {
    background: #3cae3a;
}

.tl-icon--overdue {
    background: #f5a524;
}

.tl-icon--error {
    background: #d92d20;
}

.tl-icon--waiting {
    background: transparent;
    box-shadow: inset 0 0 0 1.5px #a1a1a6;
}

.tl-card-copy {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 0.1rem;
}

.tl-card-action {
    font-size: 0.875rem;
    line-height: 1.3;
    overflow-wrap: anywhere;
    display: -webkit-box;
    -webkit-line-clamp: 2;
    -webkit-box-orient: vertical;
    overflow: hidden;
}

.tl-card--compact .tl-card-action {
    display: block;
    -webkit-line-clamp: unset;
    font-size: 0.75rem;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.tl-card-result,
.tl-card-list {
    color: var(--gray);
    font-size: 0.7rem;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.tl-card-late {
    color: #8a5a00;
    font-size: 0.7rem;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.tl-card-at {
    color: #6b6b70;
    font-size: 0.65rem;
    line-height: 1.2;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.tl-card-time {
    color: #6b6b70;
    font-size: 0.75rem;
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
}

.tl-card--success .tl-card-time {
    color: #1f8a38;
}

.tl-card--overdue .tl-card-time {
    color: #b86e00;
}

.tl-card--error .tl-card-time {
    color: #b42318;
}

.tl-card--compact .tl-card-time {
    flex: 0 0 auto;
}

.tl-detail {
    margin: 0.3rem 0 0;
    padding: 0.6rem 0.7rem;
    background: #fff;
    border: 1px solid #e7f3e6;
    border-radius: 12px;
    display: flex;
    flex-direction: column;
    gap: 0.4rem;
    font-size: 0.8125rem;
}

.tl-detail > div {
    display: grid;
    grid-template-columns: 4.5rem minmax(0, 1fr);
    gap: 0.4rem;
    align-items: start;
}

.tl-detail dt {
    color: var(--gray);
    font-size: 0.7rem;
    padding-top: 0.15rem;
}

.tl-detail dd {
    margin: 0;
    min-width: 0;
    overflow-wrap: anywhere;
}

.tl-now {
    grid-column: 1 / -1;
    position: relative;
    z-index: 3;
    pointer-events: none;
}

.tl-now-line {
    position: absolute;
    left: 0;
    right: 0;
    height: 2px;
    background: #3cae3a;
    transform: translateY(-1px);
}

.tl-now-pill {
    position: sticky;
    left: 0;
    display: inline-block;
    transform: translateY(calc(-50% + 1px));
    background: #14662a;
    color: #fff;
    border-radius: 8px;
    padding: 0.12rem 0.4rem;
    font-size: 0.75rem;
    font-variant-numeric: tabular-nums;
}

.tl-sr {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip: rect(0 0 0 0);
    white-space: nowrap;
}

.tl-problems {
    background: #fff;
    border: 1px solid #e7f3e6;
    border-radius: 18px;
    padding: 1rem;
}

.tl-problems h2 {
    margin: 0;
    font-size: 0.95rem;
    font-weight: 400;
}

.tl-problems--open h2 {
    margin-bottom: 0.6rem;
}

.tl-problems-toggle {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    border: 0;
    background: transparent;
    padding: 0;
    font: inherit;
    color: inherit;
    cursor: pointer;
}

.tl-problems-chevron {
    width: 0.9rem;
    height: 0.9rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 2;
    stroke-linecap: round;
    stroke-linejoin: round;
}

.tl-problems--open .tl-problems-chevron {
    transform: rotate(90deg);
}

.tl-problems-scroll {
    overflow-x: auto;
}

.tl-problems-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.875rem;
}

.tl-problems-table th {
    text-align: left;
    font-weight: 400;
    color: var(--gray);
    font-size: 0.75rem;
    padding: 0.35rem 0.7rem 0.45rem;
    border-bottom: 1px solid #e7f3e6;
    white-space: nowrap;
}

.tl-problems-table td {
    padding: 0.55rem 0.7rem;
    border-top: 1px solid #f3f6f3;
    vertical-align: top;
}

.tl-problems-table tbody tr:first-child td {
    border-top: 0;
}

.tl-problem-service {
    color: var(--gray);
    white-space: nowrap;
}

.tl-problem-action {
    min-width: 12rem;
}

.tl-problem-time {
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
}

.tl-problem-result {
    min-width: 16rem;
    color: var(--gray);
    font-size: 0.8125rem;
    overflow-wrap: anywhere;
}

.tl-problem-open {
    width: 1%;
    white-space: nowrap;
    text-align: right;
}

.timeline--tv .tl-toolbar {
    position: sticky;
    top: 0;
    z-index: 6;
    width: 100%;
    box-sizing: border-box;
    background: #fff;
    padding: 0.35rem 0 0.55rem;
    border-bottom: 1px solid #e7f3e6;
}

.timeline--tv .tl-pin {
    top: 0;
}

.timeline--tv .tl-problems {
    order: 1;
}

.timeline--tv .tl-board {
    order: 2;
}

.timeline--tv .pill {
    padding: 0.35rem 0.85rem;
    font-size: 0.95rem;
}

.timeline--tv .tl-head-name,
.timeline--tv .tl-card-action,
.timeline--tv .tl-rail-hour--fine {
    font-size: 0.75rem;
}

.timeline--tv .tl-rail-hour,
.timeline--tv .tl-skip,
.timeline--tv .tl-problems-table,
.timeline--tv .tl-problems h2 {
    font-size: 1.05rem;
}

@media (max-width: 720px) {
    .tl-stats {
        margin-left: 0;
    }

    .tl-pin {
        display: none;
    }

    .tl-unplaced,
    .tl-unplaced:not(:has(.tl-off)) {
        height: auto;
    }

    .tl-head--inline {
        display: flex;
        position: sticky;
        top: 0;
        z-index: 4;
    }

    .tl-board {
        display: flex;
        flex-direction: column;
        gap: 1rem;
        overflow: visible;
    }

    .tl-rail,
    .tl-now,
    .tl-skip {
        display: none;
    }

    .tl-fold {
        display: grid;
    }

    .tl-col:not(.tl-col--open) .tl-band,
    .tl-col:not(.tl-col--open) .tl-gap,
    .tl-col:not(.tl-col--open) .tl-fold-row,
    .tl-col:not(.tl-col--open) .tl-off {
        display: none;
    }

    .tl-slot-toggle--band {
        display: inline-flex;
        position: absolute;
        left: 0;
        top: 0.15rem;
        z-index: 1;
    }

    .tl-gap-label {
        display: block;
        color: #5c665c;
        font-size: 0.75rem;
        font-variant-numeric: tabular-nums;
        text-align: center;
        padding: 0.35rem 0.4rem;
    }

    .tl-col {
        display: flex;
        flex-direction: column;
    }

    .tl-band {
        border-top: 0;
        padding: 0.45rem 0 0.45rem 3.6rem;
    }

    .tl-band--empty:not(.tl-band--now):not(.tl-band--fine) {
        display: none;
    }

    .tl-band--fine.tl-band--empty {
        min-height: 1.15rem;
        padding-top: 0.05rem;
        padding-bottom: 0.05rem;
    }

    .tl-band--now.tl-band--empty {
        min-height: 2.2rem;
    }

    .tl-band-hour {
        display: block;
        position: absolute;
        left: 0;
        top: 0.4rem;
        width: 2.3rem;
        color: var(--gray);
        font-size: 0.68rem;
        font-variant-numeric: tabular-nums;
        text-align: right;
    }

    .tl-band::before,
    .tl-gap::before {
        content: '';
        position: absolute;
        top: 0;
        bottom: 0;
        left: 2.6rem;
        width: 2px;
        background: #b7dfb4;
    }

    .tl-gap {
        position: relative;
        justify-content: center;
        min-height: 2.2rem;
        padding: 0.45rem 0.4rem 0.45rem 3.6rem;
    }

    .tl-gap::before {
        background: repeating-linear-gradient(
            to bottom,
            #b7dfb4 0 4px,
            transparent 4px 8px
        );
    }

    .tl-dot {
        left: calc(-1rem - 0.275rem + 1px);
    }

    .tl-now-local {
        display: block;
        position: absolute;
        left: 2.6rem;
        right: 0.3rem;
        z-index: 2;
        height: 2px;
        background: #3cae3a;
        pointer-events: none;
    }

    .tl-now-local .tl-now-pill {
        position: relative;
        left: auto;
        top: 50%;
        transform: translateY(-50%);
        margin-left: 0.45rem;
    }
}
</style>
