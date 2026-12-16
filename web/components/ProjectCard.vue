<script setup lang="ts">
import type { Project } from '~/types/project'
import { translateField } from '~/utils/fieldLabels'
import { parseApiDate } from '~/utils/zonedTime'
import { JsonViewer } from 'vue3-json-viewer'
import 'vue3-json-viewer/dist/vue3-json-viewer.css'

const props = defineProps<{
    project: Project
    isUpdated: boolean
    dutyName?: string
    dutyOff?: boolean
    /** Set by Expand all / Collapse all. Each new value applies `open`. */
    foldSignal?: { n: number; open: boolean } | null
}>()

defineEmits<{
    click: []
}>()

const expanded = ref(false)

watch(() => props.foldSignal, (signal) => {
    if (!signal) return
    expanded.value = signal.open
})

const LEADING_EMOJI = /^(?:🖥|⚙)\uFE0F?\s*/u

const cardIcon = computed<'monitor' | 'gear' | null>(() => {
    const id = String(props.project.id ?? '')
    if (id.startsWith('machine-healthcheck')) return 'monitor'
    if (id.startsWith('deploy-healthcheck')) return 'gear'
    const name = props.project.name ?? ''
    if (name.startsWith('🖥')) return 'monitor'
    if (name.startsWith('⚙')) return 'gear'
    return null
})

const cardTitle = computed(() => (props.project.name ?? '').replace(LEADING_EMOJI, ''))

function toggleExpanded(e: Event) {
    e.stopPropagation()
    expanded.value = !expanded.value
}

const { formatServerTimeAgo } = useFormatTime()

type MessageSegment = { type: 'text'; value: string } | { type: 'json'; value: object }

/** Find end of JSON/Python fragment (object or array), respecting nesting and strings in " and ' */
function findJsonEnd(str: string, start: number): number | null {
    const open = str[start]
    if (open !== '{' && open !== '[') return null
    const close = open === '{' ? '}' : ']'
    let depth = 1
    let i = start + 1
    while (i < str.length && depth > 0) {
        const c = str[i]
        if (c === '"') {
            i++
            while (i < str.length) {
                if (str[i] === '\\') i += 2
                else if (str[i] === '"') { i++; break }
                else i++
            }
            continue
        }
        if (c === "'") {
            i++
            while (i < str.length) {
                if (str[i] === '\\') i += 2
                else if (str[i] === "'") { i++; break }
                else i++
            }
            continue
        }
        if (c === open) depth++
        else if (c === close) depth--
        i++
    }
    return depth === 0 ? i : null
}

/** Convert Python-like literal (single quotes, True/False/None) to valid JSON */
function pythonLiteralToJson(s: string): string {
    let out = s
        .replace(/\bTrue\b/g, 'true')
        .replace(/\bFalse\b/g, 'false')
        .replace(/\bNone\b/g, 'null')
    // Single quotes in string literals: '...' -> "..."
    out = out.replace(/'([^'\\]|\\.)*'/g, (match) => {
        const inner = match.slice(1, -1)
            .replace(/\\'/g, "'")
            .replace(/\\/g, '\\\\')
            .replace(/"/g, '\\"')
        return `"${inner}"`
    })
    // Strip trailing commas before ] or } (allowed in Python, not JSON)
    out = out.replace(/,(\s*[}\]])/g, '$1')
    return out
}

/** Split message into segments: text and valid JSON (objects/arrays) */
function extractMessageSegments(message: string): MessageSegment[] {
    const segments: MessageSegment[] = []
    let textStart = 0
    let i = 0
    while (i < message.length) {
        const c = message[i]
        if (c === '{' || c === '[') {
            const end = findJsonEnd(message, i)
            if (end !== null) {
                const slice = message.slice(i, end)
                let parsed: unknown = null
                try {
                    parsed = JSON.parse(slice)
                } catch {
                    try {
                        parsed = JSON.parse(pythonLiteralToJson(slice))
                    } catch {
                        // neither JSON nor Python literal — keep as text
                    }
                }
                if (typeof parsed === 'object' && parsed !== null) {
                    if (textStart < i) {
                        segments.push({ type: 'text', value: message.slice(textStart, i) })
                    }
                    segments.push({ type: 'json', value: parsed })
                    textStart = end
                    i = end
                    continue
                }
            }
        }
        i++
    }
    if (textStart < message.length) {
        segments.push({ type: 'text', value: message.slice(textStart) })
    }
    return segments
}

const messageSegments = computed(() => extractMessageSegments(props.project.message))
const hasMessageContent = computed(() => messageSegments.value.length > 0)

/** Keys always rendered as tables */
const TABLE_KEYS = ['most_long_requests', 'stats_by_url', 'basic_stats', 'extended_metrics']

type DisplayPart =
    | { type: 'text'; value: string }
    | { type: 'table'; title?: string; columns: string[]; rows: unknown[][] }
    | { type: 'json'; value: unknown }

function isPlainObject(x: unknown): x is Record<string, unknown> {
    return typeof x === 'object' && x !== null && !Array.isArray(x)
}

/** Single-level object: all values are primitives (not objects/arrays) */
function isFlatObject(x: unknown): x is Record<string, string | number | boolean | null> {
    if (!isPlainObject(x)) return false
    const obj = x as Record<string, unknown>
    return Object.values(obj).every(
        (v) => v === null || typeof v !== 'object'
    )
}

function isArrayOfObjects(arr: unknown[]): boolean {
    return arr.length === 0 || arr.every((x) => isPlainObject(x))
}

/**
 * Array like [{ "long label": null }, { "other label": null }].
 * Keys are not shared, so table columns drift to the right.
 */
function isSingletonLabelList(arr: unknown[]): arr is Record<string, unknown>[] {
    if (arr.length === 0 || !arr.every((row) => isPlainObject(row))) return false
    const names = (arr as Record<string, unknown>[]).map((row) => Object.keys(row))
    if (!names.every((keys) => keys.length === 1)) return false
    const labels = names.map((keys) => keys[0])
    return new Set(labels).size === labels.length
}

function arrayToTableData(arr: unknown[]): { columns: string[]; rows: unknown[][] } {
    if (arr.length === 0) return { columns: [], rows: [] }
    if (isSingletonLabelList(arr)) {
        const entries = arr.map((row) => Object.entries(row)[0])
        const hasValue = entries.some(([, value]) => value !== null && value !== undefined && value !== '')
        if (!hasValue) return { columns: [], rows: entries.map(([label]) => [label]) }
        return { columns: [], rows: entries.map(([label, value]) => [label, value ?? '']) }
    }
    const first = arr[0]
    if (isPlainObject(first)) {
        const rawColumns = [...new Set(arr.flatMap((row) => (isPlainObject(row) ? Object.keys(row) : [])))]
        const columns = rawColumns.map((c) => translateField(c))
        const rows = arr.map((row) =>
            isPlainObject(row) ? rawColumns.map((c) => row[c] ?? '') : rawColumns.map(() => '')
        )
        return { columns, rows }
    }
    return { columns: ['Value'], rows: arr.map((v) => [v]) }
}

function isTableArray(arr: unknown[]): boolean {
    return (
        isArrayOfObjects(arr) ||
        arr.every((x) => typeof x !== 'object' || x === null)
    )
}

/** Object is a map of similar objects if all values are plain objects (not arrays) */
function isMapOfObjects(val: unknown): val is Record<string, Record<string, unknown>> {
    if (!isPlainObject(val)) return false
    const values = Object.values(val as Record<string, unknown>)
    return values.length === 0 || values.every((x) => isPlainObject(x) && !Array.isArray(x))
}

/** Map whose every value is a flat record, like a logger-idle payload. */
function isMapOfFlatObjects(val: unknown): val is Record<string, Record<string, unknown>> {
    if (!isPlainObject(val)) return false
    const values = Object.values(val)
    return values.length > 0 && values.every((item) => isFlatObject(item))
}

/** Map key column name depending on table name */
const MAP_KEY_COLUMN: Record<string, string> = { stats_by_url: 'url' }

function objectToTableData(
    map: Record<string, Record<string, unknown>>,
    tableKey: string,
    keyColumnName = MAP_KEY_COLUMN[tableKey] ?? 'key',
): { columns: string[]; rows: unknown[][] } {
    const entries = Object.entries(map)
    if (entries.length === 0) return { columns: [], rows: [] }
    const keyColumn = translateField(keyColumnName)
    const rawFieldColumns = [...new Set(entries.flatMap(([, v]) => Object.keys(v)))]
    const fieldColumns = rawFieldColumns.map((c) => translateField(c))
    const columns = [keyColumn, ...fieldColumns]
    const rows = entries.map(([key, rowObj]) => [
        key,
        ...rawFieldColumns.map((c) => rowObj[c] ?? ''),
    ])
    return { columns, rows }
}

/** Recursively collect tables and build JSON "remainder" without extracted keys (any depth) */
function processValue(val: unknown): { parts: DisplayPart[]; rest: unknown } {
    if (val === null || typeof val !== 'object') {
        return { parts: [], rest: val }
    }
    if (isMapOfFlatObjects(val)) {
        const { columns, rows } = objectToTableData(val, '', 'name')
        return { parts: [{ type: 'table', columns, rows }], rest: undefined }
    }
    if (Array.isArray(val)) {
        if (isTableArray(val)) {
            const { columns, rows } = arrayToTableData(val)
            return { parts: [{ type: 'table', columns, rows }], rest: undefined }
        }
        return { parts: [], rest: val }
    }
    const obj = val as Record<string, unknown>
    const parts: DisplayPart[] = []
    const rest: Record<string, unknown> = {}
    for (const k of Object.keys(obj)) {
        const v = obj[k]
        const isTableKey = TABLE_KEYS.includes(k)
        const isArrayTable = Array.isArray(v) && isTableArray(v as unknown[])
        const isObjectMap = isTableKey && isPlainObject(v) && !Array.isArray(v) && isMapOfObjects(v)
        if (isTableKey && Array.isArray(v) && isTableArray(v as unknown[])) {
            const { columns, rows } = arrayToTableData(v as unknown[])
            parts.push({ type: 'table', title: translateField(k), columns, rows })
        } else if (isObjectMap) {
            const { columns, rows } = objectToTableData(v as Record<string, Record<string, unknown>>, k)
            parts.push({ type: 'table', title: translateField(k), columns, rows })
        } else if (isMapOfFlatObjects(v)) {
            const { columns, rows } = objectToTableData(v, k, 'name')
            parts.push({ type: 'table', title: translateField(k), columns, rows })
        } else if (!isTableKey && isArrayTable) {
            const { columns, rows } = arrayToTableData(v as unknown[])
            parts.push({ type: 'table', title: translateField(k), columns, rows })
        } else {
            const child = processValue(v)
            parts.push(...child.parts)
            if (child.rest !== undefined) rest[k] = child.rest
        }
    }
    const restVal = Object.keys(rest).length ? rest : undefined
    return { parts, rest: restVal }
}

const MAX_FLAT_TABLE_ROWS = 5

/** Build field | value table with max 5 rows; multiple field/value column pairs if needed */
function flatObjectToTable(rest: Record<string, string | number | boolean | null>): { columns: string[]; rows: unknown[][] } {
    const entries = Object.entries(rest)
    const N = entries.length
    if (N === 0) return { columns: [], rows: [] }
    const pairsPerRow = Math.ceil(N / MAX_FLAT_TABLE_ROWS)
    const columns = Array.from({ length: pairsPerRow }, () => ['field', 'value']).flat()
    const rowCount = Math.min(MAX_FLAT_TABLE_ROWS, Math.ceil(N / pairsPerRow))
    const rows: unknown[][] = []
    for (let r = 0; r < rowCount; r++) {
        const row: unknown[] = []
        for (let c = 0; c < pairsPerRow; c++) {
            const idx = r * pairsPerRow + c
            if (idx < N) {
                row.push(translateField(entries[idx][0]), entries[idx][1])
            } else {
                row.push('', '')
            }
        }
        rows.push(row)
    }
    return { columns, rows }
}

function getDisplayParts(val: unknown): DisplayPart[] {
    const { parts, rest } = processValue(val)
    if (rest !== undefined) {
        if (isFlatObject(rest)) {
            const { columns, rows } = flatObjectToTable(rest)
            parts.push({ type: 'table', columns, rows })
        } else {
            parts.push({ type: 'json', value: rest })
        }
    }
    return parts.length ? parts : [{ type: 'json', value: val }]
}

/** Merge tables with the same title (shared columns, all rows in sequence) */
function mergeTableParts(parts: DisplayPart[]): DisplayPart[] {
    const buckets = new Map<string, { columns: string[]; rows: unknown[][] }>()
    for (const part of parts) {
        if (part.type !== 'table' || part.title == null) continue
        const existing = buckets.get(part.title)
        if (!existing) {
            buckets.set(part.title, { columns: [...part.columns], rows: part.rows.map((r) => [...r]) })
        } else {
            const allColumns = [...existing.columns, ...part.columns.filter((c) => !existing.columns.includes(c))]
            existing.rows = existing.rows.map((row) =>
                allColumns.map((c) => (existing.columns.includes(c) ? row[existing.columns.indexOf(c)] ?? '' : ''))
            )
            for (const row of part.rows) {
                existing.rows.push(
                    allColumns.map((c) => (part.columns.includes(c) ? row[part.columns.indexOf(c)] ?? '' : ''))
                )
            }
            existing.columns = allColumns
        }
    }
    const result: DisplayPart[] = []
    const seen = new Set<string>()
    for (const part of parts) {
        if (part.type === 'table' && part.title != null) {
            if (!seen.has(part.title)) {
                seen.add(part.title)
                const b = buckets.get(part.title)!
                result.push({ type: 'table', title: part.title, columns: b.columns, rows: b.rows })
            }
        } else {
            result.push(part)
        }
    }
    return result
}

/** Flat block list: text, tables, and json for message display */
const messageDisplayParts = computed(() => {
    const out: DisplayPart[] = []
    for (const seg of messageSegments.value) {
        if (seg.type === 'text') {
            out.push({ type: 'text', value: seg.value })
        } else {
            out.push(...getDisplayParts(seg.value))
        }
    }
    return mergeTableParts(out)
})

/** field | value table (no title; first two columns are field, value) */
function isFlatKeyValueTable(part: DisplayPart): boolean {
    return part.type === 'table' && part.columns.length >= 2 && part.columns[0] === 'field' && part.columns[1] === 'value'
}

/** In tables, show numbers rounded to 3 decimal places */
function formatTableCell(cell: unknown): unknown {
    if (typeof cell === 'number' && Number.isFinite(cell)) {
        return Number(cell.toFixed(3))
    }
    return cell
}

/** Error stays red. A warn() check is amber even when the payload was stored with hasError. */
const tone = computed<'error' | 'warning' | 'ok'>(() => {
    if (props.project.hasWarning) return 'warning'
    if (props.project.hasError) return 'error'
    return 'ok'
})

/** "just now" / "Ns ago" / "Nm ago" / "Nh ago" from an API timestamp (naive = UTC). */
function timeAgo(iso: string): string {
    const d = parseApiDate(iso)
    if (!d) return '—'
    return formatServerTimeAgo(d)
}
</script>

<template>
    <li
        class="item"
        :class="{
            'item--updated': isUpdated,
            'item--updated--error': isUpdated && tone === 'error',
            'item--updated--warning': isUpdated && tone === 'warning',
            'item--updated--ok': isUpdated && tone === 'ok',
            'item--error': tone === 'error',
            'item--warning': tone === 'warning',
            'item--expanded': expanded,
        }"
        role="button"
        tabindex="0"
        @click="$emit('click')"
        @keydown.enter="$emit('click')"
        @keydown.space.prevent="$emit('click')"
    >
        <div class="item-content">
            <div class="item-header">
                <div class="item-heading">
                    <h3 class="item-title">
                        <MetaIcon v-if="cardIcon" :name="cardIcon" class="item-kind" />
                        <span>{{ cardTitle }}</span>
                    </h3>
                    <p v-if="dutyName" class="item-duty">
                        <MetaIcon name="duty" />
                        <span>{{ dutyName }}</span>
                    </p>
                </div>
                <div class="item-header-right">
                    <span v-if="dutyOff" class="item-duty-off">Duty off</span>
                    <span v-if="project.updatedAt" class="item-badge">~{{ timeAgo(project.updatedAt) }}</span>
                    <button
                        v-if="hasMessageContent"
                        type="button"
                        class="item-expand-btn"
                        :aria-label="expanded ? 'Collapse' : 'Expand'"
                        @click="toggleExpanded"
                    >
                        <svg class="item-expand-icon" :class="{ 'item-expand-icon--expanded': expanded }" xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                            <polyline points="6 9 12 15 18 9"/>
                        </svg>
                    </button>
                </div>
            </div>
            <div v-if="expanded && hasMessageContent" class="item-message item-message--block item-message--expanded" @click.stop>
                <template v-for="(part, pidx) in messageDisplayParts" :key="pidx">
                    <span v-if="part.type === 'text'" class="item-message-text" :class="{ 'item-message--error': tone === 'error', 'item-message--warning': tone === 'warning' }">{{ part.value }}</span>
                    <div v-else-if="part.type === 'table'" class="item-data-table-wrap">
                        <div v-if="part.title" class="item-data-table-title">{{ part.title }}</div>
                        <table
                            class="item-data-table"
                            :class="{
                                'item-data-table--flat': isFlatKeyValueTable(part),
                                'item-data-table--stack': part.columns.length === 0,
                            }"
                        >
                            <thead v-if="part.columns.length">
                                <tr>
                                    <th v-for="col in part.columns" :key="col" class="item-data-table-th">{{ col }}</th>
                                </tr>
                            </thead>
                            <tbody>
                                <tr v-for="(row, ri) in part.rows" :key="ri">
                                    <td
                                        v-for="(cell, ci) in row"
                                        :key="ci"
                                        class="item-data-table-td"
                                        :class="{ 'item-data-table-td--bool': typeof cell === 'boolean' }"
                                    >
                                        <span
                                            v-if="typeof cell === 'boolean'"
                                            class="item-bool"
                                            :class="cell ? 'item-bool--yes' : 'item-bool--no'"
                                            role="img"
                                            :aria-label="cell ? 'true' : 'false'"
                                        >
                                            <MetaIcon :name="cell ? 'check' : 'x'" />
                                        </span>
                                        <template v-else>{{ formatTableCell(cell) }}</template>
                                    </td>
                                </tr>
                            </tbody>
                        </table>
                    </div>
                    <JsonViewer
                        v-else
                        :value="part.value"
                        theme="light"
                        sort
                        :expand-depth="999"
                        class="item-json-viewer item-json-viewer--inline"
                    />
                </template>
            </div>

        </div>
    </li>
</template>

<style scoped>
.item {
    position: relative;
    background: rgba(0, 0, 0, 0.02);
    border-radius: 12px;
    cursor: pointer;
    transition: background 0.2s;
}

.item:hover {
    background: rgba(0, 0, 0, 0.04);
}

.item--error {
    background: rgba(232, 92, 74, 0.1);
}

.item--error:hover {
    background: rgba(232, 92, 74, 0.1);
}

.item--warning {
    background: rgba(196, 132, 26, 0.16);
}

.item--warning:hover {
    background: rgba(196, 132, 26, 0.16);
}

.item--updated--error {
    background: rgba(232, 92, 74, 0.06);
}

.item--updated--error::after {
    content: '';
    position: absolute;
    inset: 0;
    border-radius: 12px;
    animation: highlight-pulse-error 4.5s ease-in-out forwards;
    pointer-events: none;
}

.item--updated--warning {
    background: rgba(196, 132, 26, 0.1);
}

.item--updated--warning::after {
    content: '';
    position: absolute;
    inset: 0;
    border-radius: 12px;
    animation: highlight-pulse-warning 4.5s ease-in-out forwards;
    pointer-events: none;
}

.item--updated--ok {
    background: rgba(0, 0, 0, 0.02);
}

.item--updated--ok::after {
    content: '';
    position: absolute;
    inset: 0;
    border-radius: 12px;
    animation: highlight-pulse-ok 4.5s ease-in-out forwards;
    pointer-events: none;
}

.item-content {
    padding: 1.25rem 1.5rem;
    padding-right: 2rem;
}

.item-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
}

.item--expanded .item-header {
    margin-bottom: 0.75rem;
    padding-bottom: 0.75rem;
    border-bottom: 1px solid rgba(0, 0, 0, 0.08);
}

.item-header-right {
    display: flex;
    align-items: center;
    gap: 0.5rem;
}

.item-expand-btn {
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 0.25rem;
    margin: -0.25rem 0;
    border: none;
    background: transparent;
    border-radius: 6px;
    cursor: pointer;
    color: var(--gray);
    transition: color 0.2s, background 0.2s;
}

.item-expand-btn:hover {
    color: var(--dark);
    background: rgba(0, 0, 0, 0.06);
}

.item-expand-icon {
    flex-shrink: 0;
    transition: transform 0.2s;
}

.item-expand-icon--expanded {
    transform: rotate(180deg);
}

.item-header-flag {
    display: flex;
    flex-direction: column;
    align-items: center;
}

.item-header-flag img {
    opacity: 0.4;
}

.item-heading {
    min-width: 0;
}

.item-duty {
    display: flex;
    align-items: center;
    gap: 0.35rem;
    margin: 0.2rem 0 0;
    color: #c4840a;
    font-size: 0.78rem;
    font-weight: 400;
}

.item-duty :deep(svg) {
    width: 14px;
    height: 14px;
    flex: 0 0 14px;
}

.item-title {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    min-width: 0;
    font-size: 1rem;
    font-weight: 300;
    color: var(--dark);
    margin: 0;
}

.item-title :deep(.item-kind) {
    flex: 0 0 18px;
    width: 18px;
    height: 18px;
    color: var(--gray);
}

.item-message {
    white-space: pre-line;
    font-size: 0.875rem;
    font-weight: 200;
    color: var(--gray);
    line-height: 1.5;
    margin: 0;
}

.item-message--error {
    color: #e85c4a;
    font-weight: 300;
}

.item-message--warning {
    color: #8a5a00;
    font-weight: 300;
}

.item-message--block {
    margin: 0;
    padding-bottom: 5px;
    display: flex;
    flex-direction: column;
    gap: 0.5rem;
    max-height: 280px;
    overflow-y: auto;
    overflow-x: hidden;
}

.item-message--block.item-message--expanded {
    max-height: none;
}

.item-message-text {
    white-space: pre-line;
    font-size: 0.875rem;
    font-weight: 200;
    color: var(--gray);
    line-height: 1.5;
}

.item-data-table-wrap {
    overflow-x: auto;
    overflow-y: auto;
    max-height: 20rem;
    border-radius: 8px;
    border: 1px solid rgba(0, 0, 0, 0.08);
    background: rgba(0, 0, 0, 0.02);
    flex-shrink: 0;
}

.item-data-table-title {
    font-size: 0.75rem;
    font-weight: 700;
    color: var(--gray);
    padding: 0.35rem 0.5rem 0.25rem;
    border-bottom: 1px solid rgba(0, 0, 0, 0.08);
}

.item-data-table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.8125rem;
    font-weight: 200;
}

.item-data-table-th {
    position: sticky;
    top: 0;
    z-index: 1;
    background: #f5f1f1;
    text-align: left;
    padding: 0.4rem 0.5rem;
    color: var(--gray);
    font-weight: 600;
    border-bottom: 1px solid rgba(0, 0, 0, 0.08);
    white-space: nowrap;
}

.item-data-table-td {
    padding: 0.35rem 0.5rem;
    color: var(--dark);
    border-bottom: 1px solid rgba(0, 0, 0, 0.04);
    white-space: normal;
    overflow-wrap: anywhere;
}

.item-data-table-td--bool {
    text-align: center;
    width: 1%;
    white-space: nowrap;
}

.item-bool {
    display: inline-flex;
    align-items: center;
    justify-content: center;
}

.item-bool :deep(.meta-icon) {
    width: 14px;
    height: 14px;
}

.item-bool--yes {
    color: #3d9a54;
}

.item-bool--no {
    color: #b0a8a8;
}

.item-data-table--stack {
    table-layout: fixed;
    width: 100%;
}

.item-data-table tbody tr:last-child .item-data-table-td {
    border-bottom: none;
}

/* Vertical dividers between field | value column pairs */
.item-data-table--flat th:nth-child(2n+3),
.item-data-table--flat td:nth-child(2n+3) {
    border-left: 1px solid rgba(0, 0, 0, 0.12);
}

.item-json-viewer--inline {
    display: block;
    width: 100%;
    margin: 0;
}

.item-json-viewer {
    --jv-font-size-mono: 0.8125rem;
    font-size: 0.8125rem;
    font-weight: 200;
    border-radius: 8px;
    border: 1px solid rgba(0, 0, 0, 0.08);
    background: rgba(0, 0, 0, 0.02);
    max-height: 20rem;
    overflow: auto;
    flex-shrink: 0;
}

.item-json-viewer :deep(.jv-container .jv-code) {
    padding: 0.35rem 0.5rem !important;
}

.item-json-viewer :deep(.jv-code) {
    font-size: 0.8125rem;
    background: transparent;
}

.item-footer {
    margin-top: 0.5rem;
    padding-top: 0.5rem;
    border-top: 1px solid rgba(0, 0, 0, 0.06);
    display: flex;
    align-items: center;
    gap: 0.5rem;
    flex-wrap: wrap;
}

.item-duty-off {
    font-size: 0.75rem;
    font-weight: 300;
    color: #8a5a00;
}

.item-badge {
    font-size: 0.75rem;
    font-weight: 200;
    color: var(--gray);
}

.item-badge-sep {
    font-size: 0.75rem;
    color: var(--gray);
    opacity: 0.7;
}

@keyframes highlight-pulse-error {
    0% {
        box-shadow: 0 0 0 0 rgba(232, 92, 74, 0.2);
    }
    50% {
        box-shadow: 0 0 0 8px rgba(232, 92, 74, 0);
    }
    100% {
        box-shadow: none;
    }
}

@keyframes highlight-pulse-warning {
    0% {
        box-shadow: 0 0 0 0 rgba(196, 132, 26, 0.28);
    }
    50% {
        box-shadow: 0 0 0 8px rgba(196, 132, 26, 0);
    }
    100% {
        box-shadow: none;
    }
}

@keyframes highlight-pulse-ok {
    0% {
        box-shadow: 0 0 0 0 rgba(0, 0, 0, 0.06);
    }
    50% {
        box-shadow: 0 0 0 8px rgba(0, 0, 0, 0);
    }
    100% {
        box-shadow: none;
    }
}
</style>
