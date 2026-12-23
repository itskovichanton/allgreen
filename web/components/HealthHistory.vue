<script setup lang="ts">
/**
 * One calendar day of health for a service or the Machines row: summary, status bar, problem journal.
 */

import type {
    HealthActionKind,
    HealthActionStatus,
    HealthProblem,
    HealthSegmentStatus,
    ServiceHistory,
} from '~/types/healthHistory'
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
                kind: 'problem' as const,
                key: `${problem.card_key}-${problem.start}`,
                name: (problem.name || problem.card_key || '').replace(/^(?:🖥|⚙)\uFE0F?\s*/u, ''),
                status,
                startMs: start.getTime(),
                endMs: end.getTime(),
                range: `${clockOnDay(start)}–${isOngoing(problem) ? 'now' : clockOnDay(end)}`,
                duration: formatDuration((end.getTime() - start.getTime()) / 1000),
                message,
            }]
        })
})

type JournalRow = (typeof problems.value)[number]

const ACTION_LABEL: Record<HealthActionKind, string> = {
    restart: 'Restart',
    stop: 'Stop',
    start: 'Start',
}

const ACTION_STATUS_LABEL: Record<HealthActionStatus, string> = {
    running: 'Running',
    done: 'Done',
    failed: 'Failed',
}

/** Today: a running action is still going, so it ends "now" like an ongoing problem. */
const dayStillGoing = computed(() =>
    Boolean(observedEnd.value && windowEnd.value && observedEnd.value < windowEnd.value))

const actions = computed(() => {
    const rows = props.history?.actions ?? []
    return rows
        .flatMap((item) => {
            const start = parseApiDate(item.start)
            const end = parseApiDate(item.end)
            if (!start || !end) return []
            const kind = String(item.action || '').toLowerCase() as HealthActionKind
            const status: HealthActionStatus = item.status in ACTION_STATUS_LABEL ? item.status : 'done'
            const actor = (item.actor || '').trim() || 'unknown'
            const reason = (item.reason || '').trim()
            const fields = ([
                ['By', actor],
                ['Reason', reason],
                ['Machine', (item.machine_ip || '').trim()],
                ['Unit', (item.systemd_name || '').trim()],
                ['Env', (item.env || '').trim()],
                ['Status', ACTION_STATUS_LABEL[status]],
                ['Error', (item.error || '').trim()],
                ['Details', (item.details || '').trim()],
            ] as [string, string][]).filter(([, value]) => value)
            return [{
                kind: 'action' as const,
                key: `action-${item.id}-${item.start}`,
                label: ACTION_LABEL[kind] ?? (kind ? kind[0].toUpperCase() + kind.slice(1) : 'Action'),
                name: (item.name || item.systemd_name || '').replace(/^(?:🖥|⚙)\uFE0F?\s*/u, ''),
                status,
                statusLabel: ACTION_STATUS_LABEL[status],
                startMs: start.getTime(),
                endMs: end.getTime(),
                range: `${clockOnDay(start)}–${status === 'running' && dayStillGoing.value ? 'now' : clockOnDay(end)}`,
                duration: formatDuration((end.getTime() - start.getTime()) / 1000),
                summary: [`by ${actor}`, reason].filter(Boolean).join(' · '),
                fields,
            }]
        })
})

type ActionRow = (typeof actions.value)[number]

/** Newest end first, so a card that lasts until now is on top. */
const journalCards = computed(() =>
    [...problems.value, ...actions.value].sort((a, b) => b.endMs - a.endMs || b.startMs - a.startMs))

const actionMarks = computed(() => {
    const rows = props.history?.actions ?? []
    return rows.flatMap((item) => {
        const start = parseApiDate(item.start)
        const end = parseApiDate(item.end)
        if (!start || !end) return []
        const left = percentAt(start)
        const width = Math.max(percentAt(end) - left, 0.35)
        const kind = String(item.action || '').toLowerCase() as HealthActionKind
        const label = ACTION_LABEL[kind] ?? (kind ? kind[0].toUpperCase() + kind.slice(1) : 'Action')
        const name = (item.name || item.systemd_name || '').replace(/^(?:🖥|⚙)\uFE0F?\s*/u, '')
        return [{
            key: `mark-${item.id}-${item.start}`,
            left,
            width: Math.min(width, Math.max(0, 100 - left)),
            title: `${label} ${name} · ${clockOnDay(start)}–${clockOnDay(end)}`.trim(),
        }]
    })
})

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

function actionText(row: ActionRow): string {
    return [
        `${row.label} · ${row.name} · ${row.statusLabel}`,
        `${props.day} ${row.range} (${row.duration})`,
        '',
        ...row.fields.map(([label, value]) => `${label}: ${value}`),
    ].join('\n')
}

async function copyRow(event: Event, problem: JournalRow) {
    await copyText(event, problem.key, rowText(problem))
}

async function copyAction(event: Event, row: ActionRow) {
    await copyText(event, row.key, actionText(row))
}

async function copyText(event: Event, key: string, text: string) {
    event.preventDefault()
    event.stopPropagation()
    try {
        await navigator.clipboard.writeText(text)
        copiedKey.value = key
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
                    <span
                        v-for="mark in actionMarks"
                        :key="mark.key"
                        class="bar-action"
                        :style="{ left: `${mark.left}%`, width: `${mark.width}%` }"
                        :title="mark.title"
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
                <li class="legend-item">
                    <span class="dot dot--action" aria-hidden="true"></span>
                    Action
                </li>
            </ul>

            <p v-if="!journalCards.length" class="note">No events on this day.</p>
            <ul v-else class="journal">
                <template v-for="card in journalCards" :key="card.key">
                    <li
                        v-if="card.kind === 'problem'"
                        class="journal-row"
                        :class="{ 'journal-row--open': isOpen(card.key), 'journal-row--expandable': card.message }"
                        @click="card.message && toggleOpen(card.key)"
                    >
                        <span class="dot journal-dot" :class="`dot--${card.status}`" aria-hidden="true"></span>
                        <div class="journal-copy">
                            <p class="journal-head">
                                <span class="journal-name">{{ card.name }}</span>
                                <span class="journal-status" :class="`journal-status--${card.status}`">{{ STATUS_LABEL[card.status] }}</span>
                            </p>
                            <p
                                v-if="card.message"
                                class="journal-message"
                                :title="isOpen(card.key) ? undefined : card.message"
                                @click="isOpen(card.key) && $event.stopPropagation()"
                            >{{ card.message }}</p>
                        </div>
                        <div class="journal-time">
                            <span class="journal-range">{{ card.range }}</span>
                            <span class="journal-duration">{{ card.duration }}</span>
                        </div>
                        <div class="journal-actions">
                            <button
                                type="button"
                                class="journal-copy-btn"
                                :class="{ 'journal-copy-btn--done': copiedKey === card.key }"
                                :title="copiedKey === card.key ? 'Copied' : 'Copy'"
                                :aria-label="copiedKey === card.key ? 'Copied' : 'Copy problem'"
                                @click="copyRow($event, card)"
                            >
                                <svg v-if="copiedKey !== card.key" viewBox="0 0 24 24" aria-hidden="true">
                                    <rect x="8" y="8" width="12" height="12" rx="2"/>
                                    <path d="M4 16V6a2 2 0 0 1 2-2h10"/>
                                </svg>
                                <svg v-else viewBox="0 0 24 24" aria-hidden="true">
                                    <path d="M5 12.5 10 17l9-10"/>
                                </svg>
                            </button>
                            <button
                                v-if="card.message"
                                type="button"
                                class="journal-expand-btn"
                                :aria-label="isOpen(card.key) ? 'Collapse' : 'Expand'"
                                :aria-expanded="isOpen(card.key)"
                                @click.stop="toggleOpen(card.key)"
                            >
                                <svg class="journal-expand-icon" :class="{ 'journal-expand-icon--open': isOpen(card.key) }" viewBox="0 0 24 24" aria-hidden="true">
                                    <polyline points="6 9 12 15 18 9"/>
                                </svg>
                            </button>
                            <span v-else class="journal-expand-spacer" aria-hidden="true"></span>
                        </div>
                    </li>
                    <li
                        v-else
                        class="journal-row journal-row--expandable"
                        :class="{ 'journal-row--open': isOpen(card.key) }"
                        @click="toggleOpen(card.key)"
                    >
                        <span class="dot journal-dot" :class="`dot--${card.status}`" aria-hidden="true"></span>
                        <div class="journal-copy">
                            <p class="journal-head">
                                <span class="journal-action">{{ card.label }}</span>
                                <span class="journal-name">{{ card.name }}</span>
                                <span class="journal-status" :class="`journal-status--${card.status}`">{{ card.statusLabel }}</span>
                            </p>
                            <p
                                v-if="!isOpen(card.key)"
                                class="journal-message"
                                :title="card.summary"
                            >{{ card.summary }}</p>
                            <dl v-else class="journal-fields" @click.stop>
                                <template v-for="[label, value] in card.fields" :key="label">
                                    <dt>{{ label }}</dt>
                                    <dd>{{ value }}</dd>
                                </template>
                            </dl>
                        </div>
                        <div class="journal-time">
                            <span class="journal-range">{{ card.range }}</span>
                            <span class="journal-duration">{{ card.duration }}</span>
                        </div>
                        <div class="journal-actions">
                            <button
                                type="button"
                                class="journal-copy-btn"
                                :class="{ 'journal-copy-btn--done': copiedKey === card.key }"
                                :title="copiedKey === card.key ? 'Copied' : 'Copy'"
                                :aria-label="copiedKey === card.key ? 'Copied' : 'Copy action'"
                                @click="copyAction($event, card)"
                            >
                                <svg v-if="copiedKey !== card.key" viewBox="0 0 24 24" aria-hidden="true">
                                    <rect x="8" y="8" width="12" height="12" rx="2"/>
                                    <path d="M4 16V6a2 2 0 0 1 2-2h10"/>
                                </svg>
                                <svg v-else viewBox="0 0 24 24" aria-hidden="true">
                                    <path d="M5 12.5 10 17l9-10"/>
                                </svg>
                            </button>
                            <button
                                type="button"
                                class="journal-expand-btn"
                                :aria-label="isOpen(card.key) ? 'Collapse' : 'Expand'"
                                :aria-expanded="isOpen(card.key)"
                                @click.stop="toggleOpen(card.key)"
                            >
                                <svg class="journal-expand-icon" :class="{ 'journal-expand-icon--open': isOpen(card.key) }" viewBox="0 0 24 24" aria-hidden="true">
                                    <polyline points="6 9 12 15 18 9"/>
                                </svg>
                            </button>
                        </div>
                    </li>
                </template>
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
    height: 0.375rem;
    border-radius: 3px;
    overflow: hidden;
    background: #c7c7cc;
}

.bar-segment,
.bar-future,
.bar-action {
    position: absolute;
    top: 0;
    bottom: 0;
}

.bar-action {
    background: #2f5d8c;
    min-width: 2px;
    z-index: 1;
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

.dot--ok,
.dot--done {
    background: #3cae3a;
}

.dot--failed {
    background: #d92d20;
}

.dot--running {
    background: #5d7364;
}

.dot--action {
    background: #2f5d8c;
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

.journal-status--done {
    color: #3f7f3d;
}

.journal-status--failed {
    color: #d92d20;
}

.journal-status--running {
    color: #5d7364;
}

.journal-action {
    flex: 0 0 auto;
    color: var(--gray);
    font-size: 0.75rem;
    text-transform: uppercase;
    letter-spacing: 0.03em;
}

.journal-fields {
    margin: 0.2rem 0 0;
    display: grid;
    grid-template-columns: max-content minmax(0, 1fr);
    gap: 0.15rem 0.75rem;
    font-size: 0.8125rem;
    cursor: text;
}

.journal-fields dt {
    color: var(--gray);
}

.journal-fields dd {
    margin: 0;
    font-weight: 300;
    white-space: pre-wrap;
    overflow-wrap: anywhere;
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
