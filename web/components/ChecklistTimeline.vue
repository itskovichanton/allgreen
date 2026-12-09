<script setup lang="ts">
import type { ComponentPublicInstance } from 'vue'
import type { ChecklistStep, ServiceChecklists } from '~/types/checklist'
import {
    expectedDeadline,
    formatClockLabel,
    formatExpectedLabel,
    standZone,
    toneOfStep,
    type StepTone,
} from '~/utils/checklistSchedule'
import { formatInZone, parseApiDate, ymdInZone } from '~/utils/zonedTime'

const props = defineProps<{
    services: ServiceChecklists[]
    day: string
    timeZone: string
    now: number
    isToday: boolean
}>()

const emit = defineEmits<{
    'open-service': [name: string]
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
const HOURS = Array.from({ length: 24 }, (_, hour) => hour)
const SCALES: { minutes: number, label: string, band: string }[] = [
    { minutes: 15, label: '15 min', band: '9rem' },
    { minutes: 30, label: '30 min', band: '6.5rem' },
    { minutes: 60, label: '1 hour', band: '4.75rem' },
    { minutes: 120, label: '2 hours', band: '3.5rem' },
    { minutes: 240, label: '4 hours', band: '2.75rem' },
]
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

onMounted(() => {
    hidden.value = readHidden()
    scale.value = readScale()
})
const columnsOpen = ref(false)
const expanded = ref<Record<string, boolean>>({})
const nowLine = ref<HTMLElement | null>(null)
const cardEls = new Map<string, HTMLElement>()
let scrolledToNow = false

watch(scale, (value) => store(SCALE_KEY, String(value)))

const bandHeight = computed(() => SCALES.find((option) => option.minutes === scale.value)?.band || '4.75rem')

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

function buildColumn(group: ServiceChecklists): TimelineColumn {
    const zone = standZone(group)
    const cards = group.checklists || []
    const bands: TimelineItem[][] = HOURS.map(() => [])
    const unplaced: TimelineItem[] = []
    const items: TimelineItem[] = []
    let happened = 0
    cards.forEach((card, cardIndex) => {
        (card.steps || []).forEach((step, stepIndex) => {
            const tone = toneOfStep(step, props.day, zone, props.now)
            const actual = parseApiDate(step.actual_at)
            const deadline = expectedDeadline(step, props.day, zone)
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
                actual: actual ? formatClockLabel(actual, props.timeZone, props.day) : '—',
                sortMs: instant ? instant.getTime() : Number.POSITIVE_INFINITY,
            }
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

const columns = computed(() => [...props.services]
    .sort((a, b) => (a.service || '').localeCompare(b.service || '', undefined, { sensitivity: 'base' }))
    .map(buildColumn))

const visibleColumns = computed(() => columns.value.filter((column) => !hidden.value.includes(column.name)))

const boardStyle = computed(() => ({
    '--band': bandHeight.value,
    gridTemplateColumns: `3.4rem repeat(${visibleColumns.value.length}, minmax(0, 240px))`,
}))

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

function toggleItem(key: string) {
    expanded.value = { ...expanded.value, [key]: !expanded.value[key] }
}

function cardTime(item: TimelineItem): string {
    if (!item.clock) return item.expected
    return item.tone === 'waiting' ? `Due ${item.clock}` : item.clock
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
</script>

<template>
    <div class="timeline">
        <div class="tl-toolbar">
            <EnvFilter />
            <label class="tl-search">
                <span class="tl-sr">Search services</span>
                <input v-model="query" type="search" placeholder="Search services..." aria-label="Search services">
            </label>
            <label class="tl-scale">
                <span>Scale</span>
                <select v-model.number="scale">
                    <option v-for="option in SCALES" :key="option.minutes" :value="option.minutes">{{ option.label }}</option>
                </select>
            </label>
            <button
                type="button"
                class="tl-btn"
                :class="{ 'tl-btn--on': columnsOpen }"
                :aria-expanded="columnsOpen"
                aria-controls="timeline-columns"
                @click="columnsOpen = !columnsOpen"
            >
                Columns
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
                <button type="button" class="tl-btn" @click="showAll">Show all</button>
                <button type="button" class="tl-btn" @click="hideAll">Hide all</button>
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
        <p v-else-if="!visibleColumns.length" class="tl-note">Turn on a service to see its day.</p>

        <div v-else class="tl-board" :style="boardStyle">
            <div class="tl-rail" aria-hidden="true">
                <div class="tl-rail-head"></div>
                <div v-for="hour in HOURS" :key="hour" class="tl-rail-hour">
                    <span v-if="showHourLabel(hour)">{{ hourLabel(hour) }}</span>
                </div>
            </div>

            <section
                v-for="(column, index) in visibleColumns"
                :key="column.name"
                class="tl-col"
                :style="{ gridColumn: index + 2 }"
                :aria-label="column.title"
            >
                <header class="tl-head">
                    <div class="tl-head-row">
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
                    <ul v-if="column.unplaced.length" class="tl-off">
                        <li v-for="item in column.unplaced" :key="item.key" :ref="(el) => setCardEl(item.key, el)">
                            <button
                                type="button"
                                class="tl-card tl-card--compact"
                                :class="`tl-card--${item.tone}`"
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
                                    <span v-if="column.showChecklist" class="tl-card-list">{{ item.checklistTitle }}</span>
                                </span>
                                <span class="tl-card-time">{{ item.expected }}</span>
                            </button>
                            <dl v-if="expanded[item.key]" class="tl-detail">
                                <div><dt>Expected</dt><dd>{{ item.expected }}</dd></div>
                                <div><dt>Actual</dt><dd>{{ item.actual }}</dd></div>
                                <div><dt>Status</dt><dd><span class="pill" :class="`pill--${item.tone}`">{{ TONE_LABELS[item.tone] }}</span></dd></div>
                                <div><dt>Result</dt><dd><ChecklistResultCell :value="item.step.result" expanded /></dd></div>
                            </dl>
                        </li>
                    </ul>
                </header>

                <div
                    v-for="hour in HOURS"
                    :key="hour"
                    class="tl-band"
                    :class="{ 'tl-band--empty': !column.bands[hour].length }"
                >
                    <div
                        v-for="item in column.bands[hour]"
                        :key="item.key"
                        :ref="(el) => setCardEl(item.key, el)"
                        class="tl-item"
                    >
                        <span class="tl-dot" :class="`tl-dot--${item.tone}`" aria-hidden="true"></span>
                        <button
                            type="button"
                            class="tl-card"
                            :class="`tl-card--${item.tone}`"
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
                                <span v-if="column.showChecklist" class="tl-card-list">{{ item.checklistTitle }}</span>
                                <span class="tl-card-time">{{ cardTime(item) }}</span>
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
            </section>

            <div v-if="nowParts" class="tl-now" :style="{ gridRow: nowParts.hour + 2 }">
                <div ref="nowLine" class="tl-now-line" :style="{ top: `${(nowParts.minute / 60) * 100}%` }">
                    <span class="tl-now-pill">
                        <span class="tl-sr">Now </span>{{ nowParts.clock }}
                    </span>
                </div>
            </div>
        </div>

        <section v-if="problems.length" class="tl-problems" aria-labelledby="timeline-problems-title">
            <h2 id="timeline-problems-title">Problems ({{ problems.length }})</h2>
            <ul>
                <li v-for="item in problems" :key="item.key" class="tl-problem">
                    <span class="pill" :class="`pill--${item.tone}`">{{ TONE_LABELS[item.tone] }}</span>
                    <span class="tl-problem-service">{{ item.service }}</span>
                    <span class="tl-problem-action">{{ item.step.action || item.step.name }}</span>
                    <span class="tl-problem-time">{{ item.clock || item.expected }}</span>
                    <span v-if="item.step.result" class="tl-problem-result">{{ item.step.result }}</span>
                    <button type="button" class="tl-btn" @click="openProblem(item)">Open</button>
                </li>
            </ul>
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
}

.tl-toolbar {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.6rem 0.9rem;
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
    border: 1px solid #e4e4e7;
    background: #fff;
    border-radius: 10px;
    padding: 0.3rem 0.7rem;
    font: inherit;
    font-size: 0.8125rem;
    color: var(--dark);
    cursor: pointer;
}

.tl-btn:hover,
.tl-btn--on {
    background: #f4fbf3;
    border-color: #b7dfb4;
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

.tl-board {
    position: relative;
    display: grid;
    grid-template-rows: auto repeat(24, minmax(var(--band), auto));
    column-gap: 0.75rem;
    overflow-x: auto;
    padding-bottom: 0.5rem;
}

.tl-rail,
.tl-col {
    grid-row: 1 / -1;
    display: grid;
    grid-template-rows: subgrid;
    min-width: 0;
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

.tl-head,
.tl-band,
.tl-item {
    min-width: 0;
    max-width: 100%;
}

.tl-head {
    position: sticky;
    top: 0;
    z-index: 4;
    align-self: stretch;
    margin-bottom: 0.6rem;
    background: #fff;
    border: 1px solid #e7f3e6;
    border-radius: 18px;
    padding: 0.8rem 0.9rem;
    display: flex;
    flex-direction: column;
    gap: 0.55rem;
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

.tl-band::before {
    content: '';
    position: absolute;
    top: 0;
    bottom: 0;
    left: 0.7rem;
    width: 2px;
    background: #e7f3e6;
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

.tl-card-list {
    color: var(--gray);
    font-size: 0.7rem;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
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
    max-width: 1120px;
}

.tl-problems h2 {
    margin: 0 0 0.6rem;
    font-size: 0.95rem;
    font-weight: 400;
}

.tl-problems ul {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
}

.tl-problem {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.35rem 0.7rem;
    padding: 0.55rem 0;
    border-top: 1px solid #f3f6f3;
    font-size: 0.875rem;
}

.tl-problem:first-child {
    border-top: 0;
}

.tl-problem-service {
    color: var(--gray);
}

.tl-problem-action {
    flex: 1;
    min-width: 8rem;
}

.tl-problem-time {
    font-variant-numeric: tabular-nums;
    white-space: nowrap;
}

.tl-problem-result {
    flex-basis: 100%;
    order: 10;
    color: var(--gray);
    font-size: 0.8125rem;
    overflow-wrap: anywhere;
}

@media (max-width: 720px) {
    .tl-stats {
        margin-left: 0;
    }

    .tl-board {
        display: flex;
        flex-direction: column;
        gap: 1rem;
        overflow: visible;
    }

    .tl-rail,
    .tl-now {
        display: none;
    }

    .tl-col {
        display: flex;
        flex-direction: column;
    }

    .tl-band {
        border-top: 0;
        padding-top: 0;
    }

    .tl-band--empty {
        display: none;
    }
}
</style>
