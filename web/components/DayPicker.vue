<script setup lang="ts">
const model = defineModel<string>({ required: true })

const props = withDefaults(defineProps<{
    max?: string
    ariaLabel?: string
}>(), {
    ariaLabel: 'Day',
})

const open = ref(false)
const root = ref<HTMLElement | null>(null)
const viewYear = ref(0)
const viewMonth = ref(0)

const MONTHS = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December']
const WEEKDAYS = ['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su']

function pad(n: number): string {
    return String(n).padStart(2, '0')
}

function toIso(year: number, month: number, day: number): string {
    return `${year}-${pad(month + 1)}-${pad(day)}`
}

function parseIso(value: string): { year: number, month: number, day: number } | null {
    const match = /^(\d{4})-(\d{2})-(\d{2})$/.exec(value || '')
    if (!match) return null
    return {
        year: Number(match[1]),
        month: Number(match[2]) - 1,
        day: Number(match[3]),
    }
}

function todayIso(): string {
    const date = new Date()
    return toIso(date.getFullYear(), date.getMonth(), date.getDate())
}

const maxIso = computed(() => props.max || todayIso())

const label = computed(() => {
    const parsed = parseIso(model.value)
    if (!parsed) return '—'
    return `${pad(parsed.day)}.${pad(parsed.month + 1)}.${parsed.year}`
})

const title = computed(() => `${MONTHS[viewMonth.value]} ${viewYear.value}`)

const cells = computed(() => {
    const first = new Date(viewYear.value, viewMonth.value, 1)
    const startOffset = (first.getDay() + 6) % 7
    const daysInMonth = new Date(viewYear.value, viewMonth.value + 1, 0).getDate()
    const selected = parseIso(model.value)
    const today = parseIso(todayIso())
    const rows: Array<{
        key: string
        day: number | null
        iso: string
        selected: boolean
        today: boolean
        disabled: boolean
    }> = []

    for (let i = 0; i < startOffset; i++) {
        rows.push({
            key: `pad-${i}`,
            day: null,
            iso: '',
            selected: false,
            today: false,
            disabled: true,
        })
    }

    for (let day = 1; day <= daysInMonth; day++) {
        const iso = toIso(viewYear.value, viewMonth.value, day)
        rows.push({
            key: iso,
            day,
            iso,
            selected: !!selected && selected.year === viewYear.value && selected.month === viewMonth.value && selected.day === day,
            today: !!today && today.year === viewYear.value && today.month === viewMonth.value && today.day === day,
            disabled: iso > maxIso.value,
        })
    }

    while (rows.length % 7 !== 0) {
        rows.push({
            key: `tail-${rows.length}`,
            day: null,
            iso: '',
            selected: false,
            today: false,
            disabled: true,
        })
    }

    return rows
})

const canGoNext = computed(() => {
    const max = parseIso(maxIso.value)
    if (!max) return true
    return viewYear.value < max.year || (viewYear.value === max.year && viewMonth.value < max.month)
})

function syncViewFromModel() {
    const parsed = parseIso(model.value) || parseIso(todayIso())
    if (!parsed) return
    viewYear.value = parsed.year
    viewMonth.value = parsed.month
}

function toggle() {
    open.value = !open.value
    if (open.value) syncViewFromModel()
}

function close() {
    open.value = false
}

function prevMonth() {
    if (viewMonth.value === 0) {
        viewMonth.value = 11
        viewYear.value -= 1
        return
    }
    viewMonth.value -= 1
}

function nextMonth() {
    if (!canGoNext.value) return
    if (viewMonth.value === 11) {
        viewMonth.value = 0
        viewYear.value += 1
        return
    }
    viewMonth.value += 1
}

function pick(iso: string, disabled: boolean) {
    if (disabled || !iso) return
    model.value = iso
    close()
}

function onDocPointerDown(event: PointerEvent) {
    if (!open.value || !root.value) return
    if (!root.value.contains(event.target as Node)) close()
}

function onKeydown(event: KeyboardEvent) {
    if (event.key === 'Escape' && open.value) close()
}

onMounted(() => {
    document.addEventListener('pointerdown', onDocPointerDown)
    document.addEventListener('keydown', onKeydown)
})

onUnmounted(() => {
    document.removeEventListener('pointerdown', onDocPointerDown)
    document.removeEventListener('keydown', onKeydown)
})
</script>

<template>
    <div ref="root" class="day-picker">
        <button
            type="button"
            class="day-trigger"
            :aria-label="ariaLabel"
            :aria-expanded="open"
            aria-haspopup="dialog"
            @click="toggle"
        >
            <span>{{ label }}</span>
            <MetaIcon name="calendar" />
        </button>

        <div v-if="open" class="day-panel" role="dialog" :aria-label="ariaLabel">
            <div class="day-nav">
                <button type="button" class="nav-btn" aria-label="Previous month" @click="prevMonth">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M15 6 9 12l6 6"/></svg>
                </button>
                <p class="day-title">{{ title }}</p>
                <button type="button" class="nav-btn" aria-label="Next month" :disabled="!canGoNext" @click="nextMonth">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="m9 6 6 6-6 6"/></svg>
                </button>
            </div>

            <div class="day-weekdays">
                <span v-for="name in WEEKDAYS" :key="name">{{ name }}</span>
            </div>

            <div class="day-grid">
                <button
                    v-for="cell in cells"
                    :key="cell.key"
                    type="button"
                    class="day-cell"
                    :class="{
                        'day-cell--empty': cell.day === null,
                        'day-cell--selected': cell.selected,
                        'day-cell--today': cell.today && !cell.selected,
                    }"
                    :disabled="cell.disabled"
                    @click="pick(cell.iso, cell.disabled)"
                >
                    {{ cell.day ?? '' }}
                </button>
            </div>
        </div>
    </div>
</template>

<style scoped>
.day-picker {
    position: relative;
    flex: 0 0 auto;
}

.day-trigger {
    display: inline-flex;
    align-items: center;
    gap: 0.55rem;
    padding: 0.45rem 0.75rem;
    border: 1px solid #e4e4e7;
    background: #fff;
    border-radius: 12px;
    font: inherit;
    color: var(--dark);
    cursor: pointer;
}

.day-trigger :deep(svg) {
    width: 1rem;
    height: 1rem;
    stroke: currentColor;
    fill: none;
    stroke-width: 1.8;
}

.day-panel {
    position: absolute;
    top: calc(100% + 0.4rem);
    right: 0;
    z-index: 40;
    width: 17.5rem;
    padding: 0.75rem;
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.08);
    border-radius: 14px;
    box-shadow: 0 10px 30px rgba(0, 0, 0, 0.12);
}

.day-nav {
    display: grid;
    grid-template-columns: 2rem 1fr 2rem;
    align-items: center;
    gap: 0.35rem;
    margin-bottom: 0.65rem;
}

.day-title {
    margin: 0;
    text-align: center;
    font-size: 0.95rem;
    font-weight: 500;
    color: var(--dark);
}

.nav-btn {
    width: 2rem;
    height: 2rem;
    display: grid;
    place-items: center;
    border: none;
    background: transparent;
    border-radius: 8px;
    cursor: pointer;
    color: var(--dark);
}

.nav-btn:hover:not(:disabled) {
    background: rgba(0, 0, 0, 0.05);
}

.nav-btn:disabled {
    opacity: 0.35;
    cursor: default;
}

.nav-btn svg {
    width: 1rem;
    height: 1rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.8;
    stroke-linecap: round;
    stroke-linejoin: round;
}

.day-weekdays,
.day-grid {
    display: grid;
    grid-template-columns: repeat(7, 1fr);
    gap: 0.15rem;
}

.day-weekdays {
    margin-bottom: 0.25rem;
}

.day-weekdays span {
    text-align: center;
    font-size: 0.72rem;
    color: var(--gray);
    padding: 0.2rem 0;
}

.day-cell {
    aspect-ratio: 1;
    border: none;
    background: transparent;
    border-radius: 10px;
    font: inherit;
    font-size: 0.85rem;
    color: var(--dark);
    cursor: pointer;
}

.day-cell:hover:not(:disabled) {
    background: rgba(0, 0, 0, 0.05);
}

.day-cell--empty {
    cursor: default;
}

.day-cell--today {
    box-shadow: inset 0 0 0 1px #cfe8cc;
}

.day-cell--selected {
    background: #e8f8e6;
    color: #1f6b2a;
    font-weight: 500;
}

.day-cell:disabled:not(.day-cell--empty) {
    color: #c4c4c8;
    cursor: default;
}

.day-cell--empty:disabled {
    background: transparent;
}
</style>
