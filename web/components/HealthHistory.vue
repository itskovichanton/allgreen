<script setup lang="ts">
/**
 * One calendar day of health for a service or the Machines row: summary, status bar, problem journal.
 */

import type { HealthProblem, HealthSegmentStatus, ServiceHistory } from '~/types/healthHistory'
import { formatInZone, parseApiDate, wallTimeInZone, ymdInZone } from '~/utils/zonedTime'

const props = defineProps<{
    history: ServiceHistory | null
    loading: boolean
    error: string
    timeZone: string
    day: string
    /** Set by Expand all / Collapse all. Each new value applies `open`. */
    foldSignal?: { n: number; open: boolean } | null
}>()

const STATUS_LABEL: Record<HealthSegmentStatus, string> = {
    ok: 'Ok',
    warning: 'Warning',
    error: 'Error',
    unknown: 'No data',
}

const LEGEND: HealthSegmentStatus[] = ['ok', 'warning', 'error', 'unknown']

function formatDuration(totalSeconds: number): string {
    const seconds = Math.max(0, Math.round(Number(totalSeconds) || 0))
    if (seconds === 0) return '0m'
    if (seconds < 60) return `${seconds}s`
    const minutes = Math.round(seconds / 60)
    const hours = Math.floor(minutes / 60)
    const rest = minutes % 60
    return hours > 0 ? `${hours}h ${rest}m` : `${rest}m`
}

function hhmm(date: Date): string {
    return formatInZone(date, props.timeZone, { hour: '2-digit', minute: '2-digit', hourCycle: 'h23' })
}

function dayMonth(date: Date): string {
    return formatInZone(date, props.timeZone, { day: '2-digit', month: '2-digit' }).replace('/', '.')
}

/** Clock in the UI timezone, with DD.MM when the instant is outside the selected day. */
function clockOnDay(date: Date): string {
    const clock = hhmm(date)
    return ymdInZone(date, props.timeZone) === props.day ? clock : `${dayMonth(date)} ${clock}`
}

const windowStart = computed(() => parseApiDate(props.history?.window_start))
const windowEnd = computed(() => parseApiDate(props.history?.window_end))
const observedEnd = computed(() => parseApiDate(props.history?.observed_end))
const windowMs = computed(() => {
    if (!windowStart.value || !windowEnd.value) return 0
    return Math.max(0, windowEnd.value.getTime() - windowStart.value.getTime())
})

function percentAt(date: Date): number {
    if (!windowStart.value || !windowMs.value) return 0
    const pct = ((date.getTime() - windowStart.value.getTime()) / windowMs.value) * 100
    return Math.min(100, Math.max(0, pct))
}

const segments = computed(() => {
    const rows = props.history?.segments ?? []
    return rows.flatMap((segment) => {
        const start = parseApiDate(segment.start)
        const end = parseApiDate(segment.end)
        if (!start || !end || end <= start) return []
        const left = percentAt(start)
        const width = percentAt(end) - left
        if (width <= 0) return []
        const status: HealthSegmentStatus = segment.status in STATUS_LABEL ? segment.status : 'unknown'
        return [{
            key: `${segment.status}-${segment.start}`,
            status,
            left,
            width,
            title: `${STATUS_LABEL[status]} · ${clockOnDay(start)}–${clockOnDay(end)} (${formatDuration((end.getTime() - start.getTime()) / 1000)})`,
        }]
    })
})

/** Part of the day after the last observation (the rest of today). */
const futureLeft = computed(() => {
    if (!observedEnd.value || !windowEnd.value || observedEnd.value >= windowEnd.value) return 100
    return percentAt(observedEnd.value)
})

const axis = computed(() => {
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(props.day)
    const labels = ['00:00', '06:00', '12:00', '18:00', '24:00']
    return labels.map((label, index) => {
        let left = index * 25
        if (match && windowMs.value && index > 0 && index < 4) {
            const at = wallTimeInZone(Number(match[1]), Number(match[2]), Number(match[3]), index * 6, 0, 0, props.timeZone)
            left = percentAt(at)
        }
        return { label, left }
    })
})

const okText = computed(() => formatDuration(props.history?.ok_seconds ?? 0))
const unknownSeconds = computed(() => Number(props.history?.unknown_seconds) || 0)

function isOngoing(problem: HealthProblem): boolean {
    const end = parseApiDate(problem.end)
    if (!end || !observedEnd.value || !windowEnd.value) return false
    return observedEnd.value < windowEnd.value && end.getTime() >= observedEnd.value.getTime()
}

const problems = computed(() => {
    const rows = props.history?.problems ?? []
    return rows
        .flatMap((problem) => {
            const start = parseApiDate(problem.start)
            const end = parseApiDate(problem.end)
            if (!start || !end) return []
            const status: 'warning' | 'error' = problem.status === 'error' ? 'error' : 'warning'
            const message = (problem.message || '').trim()
            return [{
                key: `${problem.card_key}-${problem.start}`,
                name: (problem.name || problem.card_key || '').replace(/^(?:🖥|⚙)\uFE0F?\s*/u, ''),
                status,
                startMs: start.getTime(),
                range: `${clockOnDay(start)}–${isOngoing(problem) ? 'now' : clockOnDay(end)}`,
                duration: formatDuration((end.getTime() - start.getTime()) / 1000),
                message,
            }]
        })
        .sort((a, b) => a.startMs - b.startMs)
})

type JournalRow = (typeof problems.value)[number]

/** Open state by row key; kept across refreshes. `foldAll` applies to rows without an own choice. */
const opened = ref<Record<string, boolean>>({})
const foldAll = ref(false)

watch(() => props.foldSignal, (signal) => {
    if (!signal) return
    foldAll.value = signal.open
    opened.value = {}
})

function isOpen(key: string): boolean {
    return opened.value[key] ?? foldAll.value
}

function toggleOpen(key: string) {
    opened.value = { ...opened.value, [key]: !isOpen(key) }
}

const copiedKey = ref('')
let copiedTimer: ReturnType<typeof setTimeout> | null = null

function rowText(problem: JournalRow): string {
    const lines = [
        `${problem.name} · ${STATUS_LABEL[problem.status]}`,
        `${props.day} ${problem.range} (${problem.duration})`,
    ]
    if (problem.message) lines.push('', problem.message)
    return lines.join('\n')
}

async function copyRow(event: Event, problem: JournalRow) {
    event.preventDefault()
    event.stopPropagation()
    try {
        await navigator.clipboard.writeText(rowText(problem))
        copiedKey.value = problem.key
        if (copiedTimer) clearTimeout(copiedTimer)
        copiedTimer = setTimeout(() => {
            copiedKey.value = ''
        }, 1200)
    } catch {
        copiedKey.value = ''
    }
}

onUnmounted(() => {
    if (copiedTimer) clearTimeout(copiedTimer)
})
</script>

<template>
    <div class="health-history">
        <p v-if="error && !history" class="note">{{ error }}</p>
        <p v-else-if="loading && !history" class="note">Loading this day…</p>
        <template v-else-if="history">
            <div class="summary">
                <p class="summary-item">
                    <span class="summary-label">Without problems</span>
                    <span class="summary-value summary-value--ok">{{ okText }}</span>
                </p>
                <p v-if="unknownSeconds > 0" class="summary-item">
                    <span class="summary-label">No data</span>
                    <span class="summary-value">{{ formatDuration(unknownSeconds) }}</span>
                </p>
            </div>

            <div class="day-bar" role="img" :aria-label="`Health for ${day}`">
                <div class="bar-track">
                    <span
                        v-for="segment in segments"
                        :key="segment.key"
                        class="bar-segment"
                        :class="`bar-segment--${segment.status}`"
                        :style="{ left: `${segment.left}%`, width: `${segment.width}%` }"
                        :title="segment.title"
                    ></span>
                    <span
                        v-if="futureLeft < 100"
                        class="bar-future"
                        :style="{ left: `${futureLeft}%` }"
                        title="Not yet"
                    ></span>
                </div>
                <div class="bar-axis" aria-hidden="true">
                    <span
                        v-for="(tick, index) in axis"
                        :key="tick.label"
                        class="bar-tick"
                        :class="{ 'bar-tick--first': index === 0, 'bar-tick--last': index === axis.length - 1 }"
                        :style="{ left: `${tick.left}%` }"
                    >{{ tick.label }}</span>
                </div>
            </div>

            <ul class="legend" aria-label="Legend">
                <li v-for="status in LEGEND" :key="status" class="legend-item">
                    <span class="dot" :class="`dot--${status}`" aria-hidden="true"></span>
                    {{ STATUS_LABEL[status] }}
                </li>
            </ul>

            <h2 class="journal-title">Problems</h2>
            <p v-if="!problems.length" class="note">No problems on this day.</p>
            <ul v-else class="journal">
                <li
                    v-for="problem in problems"
                    :key="problem.key"
                    class="journal-row"
                    :class="{ 'journal-row--open': isOpen(problem.key), 'journal-row--expandable': problem.message }"
                    @click="problem.message && toggleOpen(problem.key)"
                >
                    <span class="dot journal-dot" :class="`dot--${problem.status}`" aria-hidden="true"></span>
                    <div class="journal-copy">
                        <p class="journal-head">
                            <span class="journal-name">{{ problem.name }}</span>
                            <span class="journal-status" :class="`journal-status--${problem.status}`">{{ STATUS_LABEL[problem.status] }}</span>
                        </p>
                        <p
                            v-if="problem.message"
                            class="journal-message"
                            :title="isOpen(problem.key) ? undefined : problem.message"
                            @click="isOpen(problem.key) && $event.stopPropagation()"
                        >{{ problem.message }}</p>
                    </div>
                    <div class="journal-time">
                        <span class="journal-range">{{ problem.range }}</span>
                        <span class="journal-duration">{{ problem.duration }}</span>
                    </div>
                    <div class="journal-actions">
                        <button
                            type="button"
                            class="journal-copy-btn"
                            :class="{ 'journal-copy-btn--done': copiedKey === problem.key }"
                            :title="copiedKey === problem.key ? 'Copied' : 'Copy'"
                            :aria-label="copiedKey === problem.key ? 'Copied' : 'Copy problem'"
                            @click="copyRow($event, problem)"
                        >
                            <svg v-if="copiedKey !== problem.key" viewBox="0 0 24 24" aria-hidden="true">
                                <rect x="8" y="8" width="12" height="12" rx="2"/>
                                <path d="M4 16V6a2 2 0 0 1 2-2h10"/>
                            </svg>
                            <svg v-else viewBox="0 0 24 24" aria-hidden="true">
                                <path d="M5 12.5 10 17l9-10"/>
                            </svg>
                        </button>
                        <button
                            v-if="problem.message"
                            type="button"
                            class="journal-expand-btn"
                            :aria-label="isOpen(problem.key) ? 'Collapse' : 'Expand'"
                            :aria-expanded="isOpen(problem.key)"
                            @click.stop="toggleOpen(problem.key)"
                        >
                            <svg class="journal-expand-icon" :class="{ 'journal-expand-icon--open': isOpen(problem.key) }" viewBox="0 0 24 24" aria-hidden="true">
                                <polyline points="6 9 12 15 18 9"/>
                            </svg>
                        </button>
                        <span v-else class="journal-expand-spacer" aria-hidden="true"></span>
                    </div>
                </li>
            </ul>
        </template>
    </div>
</template>

<style scoped>
.health-history {
    display: flex;
    flex-direction: column;
    gap: 1rem;
}

.note {
    margin: 0;
    color: var(--gray);
    font-size: 0.875rem;
}

.summary {
    display: flex;
    flex-wrap: wrap;
    gap: 1.5rem;
}

.summary-item {
    margin: 0;
    display: flex;
    flex-direction: column;
    gap: 0.15rem;
}

.summary-label {
    color: var(--gray);
    font-size: 0.75rem;
}

.summary-value {
    font-size: 0.875rem;
    font-weight: 400;
    color: var(--dark);
}

.summary-value--ok {
    color: #3cae3a;
}

.day-bar {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
}

.bar-track {
    position: relative;
    height: 0.75rem;
    border-radius: 4px;
    overflow: hidden;
    background: #c7c7cc;
}

.bar-segment,
.bar-future {
    position: absolute;
    top: 0;
    bottom: 0;
}

.bar-segment {
    min-width: 1px;
}

.bar-future {
    right: 0;
    background: #f2f2f4;
}

.bar-segment--ok {
    background: #3cae3a;
}

.bar-segment--warning {
    background: #f5a524;
}

.bar-segment--error {
    background: #d92d20;
}

.bar-segment--unknown {
    background: #c7c7cc;
}

.bar-axis {
    position: relative;
    height: 1rem;
}

.bar-tick {
    position: absolute;
    top: 0;
    transform: translateX(-50%);
    color: var(--gray);
    font-size: 0.75rem;
    white-space: nowrap;
}

.bar-tick--first {
    transform: none;
}

.bar-tick--last {
    transform: translateX(-100%);
}

.legend {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-wrap: wrap;
    gap: 1rem;
}

.legend-item {
    display: inline-flex;
    align-items: center;
    gap: 0.4rem;
    color: var(--gray);
    font-size: 0.8125rem;
}

.dot {
    flex: 0 0 auto;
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

.journal-title {
    margin: 0.25rem 0 0;
    font-size: 0.95rem;
    font-weight: 400;
}

.journal {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    background: #fff;
    border: 1px solid #e7f3e6;
    border-radius: 18px;
}

.journal-row {
    display: flex;
    align-items: flex-start;
    gap: 0.6rem;
    padding: 0.7rem 1rem;
    font-size: 0.875rem;
}

.journal-row + .journal-row {
    border-top: 1px solid #f0f0f2;
}

.journal-dot {
    margin-top: 0.35rem;
}

.journal-copy {
    flex: 1;
    min-width: 0;
    display: flex;
    flex-direction: column;
    gap: 0.15rem;
}

.journal-head {
    margin: 0;
    display: flex;
    align-items: baseline;
    gap: 0.5rem;
    min-width: 0;
}

.journal-name {
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.journal-status {
    flex: 0 0 auto;
    font-size: 0.75rem;
}

.journal-status--error {
    color: #d92d20;
}

.journal-status--warning {
    color: #c4840a;
}

.journal-message {
    margin: 0;
    color: var(--gray);
    font-size: 0.8125rem;
    font-weight: 300;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.journal-time {
    flex: 0 0 auto;
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: 0.15rem;
    font-variant-numeric: tabular-nums;
}

.journal-duration {
    color: var(--gray);
    font-size: 0.75rem;
}

.journal-row--expandable {
    cursor: pointer;
}

.journal-row--open .journal-message {
    overflow: visible;
    text-overflow: clip;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
    line-height: 1.5;
    cursor: text;
}

.journal-actions {
    flex: 0 0 auto;
    display: flex;
    align-items: center;
    gap: 0.15rem;
    margin: -0.15rem -0.35rem 0 0;
}

.journal-copy-btn,
.journal-expand-btn {
    display: grid;
    place-items: center;
    padding: 0;
    border: 1px solid transparent;
    background: transparent;
    color: var(--gray);
    cursor: pointer;
}

.journal-copy-btn {
    width: 1.5rem;
    height: 1.5rem;
    border-radius: 6px;
    opacity: 0;
    transition: opacity 0.15s;
}

.journal-row:hover .journal-copy-btn,
.journal-row:focus-within .journal-copy-btn,
.journal-row--open .journal-copy-btn,
.journal-copy-btn--done {
    opacity: 1;
}

.journal-copy-btn:hover {
    background: rgba(0, 0, 0, 0.05);
    border-color: #e4e4e7;
    color: var(--dark);
}

.journal-copy-btn svg {
    width: 0.85rem;
    height: 0.85rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.8;
    stroke-linecap: round;
    stroke-linejoin: round;
}

.journal-expand-btn {
    width: 1.75rem;
    height: 1.75rem;
    border-radius: 6px;
    transition: color 0.2s, background 0.2s;
}

.journal-expand-btn:hover {
    color: var(--dark);
    background: rgba(0, 0, 0, 0.06);
}

.journal-expand-icon {
    width: 20px;
    height: 20px;
    fill: none;
    stroke: currentColor;
    stroke-width: 2;
    transition: transform 0.2s;
}

.journal-expand-icon--open {
    transform: rotate(180deg);
}

.journal-expand-spacer {
    width: 1.75rem;
}

@media (hover: none) {
    .journal-copy-btn {
        opacity: 1;
    }
}
</style>
