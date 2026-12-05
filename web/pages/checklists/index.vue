<script setup lang="ts">
import type { ChecklistStep, ServiceChecklists } from '~/types/checklist'

useHead({ title: 'Checklists' })

const headerChrome = useHeaderChrome()
const {
    checklists,
    isLoading,
    lastUpdateTime,
    hasLoadError,
    fetchProjects,
    fetchChecklistHistory,
} = useProjects()
const { formatTimeAgo, formatDateTime } = useFormatTime()

const WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

function today(): string {
    const date = new Date()
    const month = String(date.getMonth() + 1).padStart(2, '0')
    const day = String(date.getDate()).padStart(2, '0')
    return `${date.getFullYear()}-${month}-${day}`
}

const day = ref('')
const query = ref('')
const selectedName = ref('')
const historyGroups = ref<ServiceChecklists[]>([])
const historyLoading = ref(false)
const historyError = ref('')

const isToday = computed(() => day.value !== '' && day.value === today())
const source = computed(() => (isToday.value ? checklists.value : historyGroups.value))

const services = computed(() => {
    const words = query.value.trim().toLowerCase().split(/\s+/).filter(Boolean)
    return source.value.filter((group) => {
        const name = (group.service || '').toLowerCase()
        return words.every((word) => name.includes(word))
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

onMounted(() => {
    day.value = today()
})

onUnmounted(() => {
    headerChrome.showStatus = false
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
    if (!value || value === today()) {
        historyError.value = ''
        return
    }
    void loadHistory(value)
})

function refresh() {
    if (isToday.value) {
        void fetchProjects()
        return
    }
    void loadHistory(day.value)
}

function serviceOverdue(group: ServiceChecklists): boolean {
    return (group.checklists || []).some((card) =>
        card.status === 'overdue' || (card.steps || []).some((step) => step.status === 'overdue'),
    )
}

function expectedLabel(step: ChecklistStep): string {
    if (step.kind === 'interval' || !step.schedule) {
        const hours = Number(step.gap_hours || 0)
        if (hours <= 0) return '—'
        if (hours >= 1) {
            const rounded = Math.round(hours * 10) / 10
            return `every ${rounded} h`
        }
        const minutes = Math.round(hours * 60)
        if (minutes >= 1) return `every ${minutes} min`
        return `every ${Math.max(1, Math.round(hours * 3600))} s`
    }
    const clock = (step.expected_at || '').slice(0, 5) || '—'
    let when = clock
    if (step.schedule === 'week') when = `${WEEKDAYS[Number(step.due_weekday) || 0] || ''} ${clock}`.trim()
    if (step.schedule === 'month') when = `day ${step.due_day || 1} ${clock}`
    if (step.schedule === 'year') {
        when = `${MONTHS[(Number(step.due_month) || 1) - 1] || ''} ${step.due_day || 1} ${clock}`.trim()
    }
    const tolerance = Number(step.tolerance_min || 0)
    return tolerance > 0 ? `${when} ±${tolerance} min` : when
}

function clockOf(value?: string | null): string {
    if (!value) return '—'
    const match = String(value).match(/T(\d{2}:\d{2}:\d{2})/)
    return match ? match[1] : '—'
}

function startedLabel(value?: string | null): string {
    if (!value) return '—'
    const date = new Date(value)
    if (Number.isNaN(date.getTime())) return value
    return formatDateTime(date)
}

function processLabel(status: string): string {
    if (status === 'running') return 'Running'
    if (status === 'done') return 'Done'
    if (status === 'overdue') return 'Overdue'
    return 'Waiting'
}

function stepLabel(status: string): string {
    if (status === 'success') return 'Success'
    if (status === 'overdue') return 'Overdue'
    return 'Waiting'
}
</script>

<template>
    <div class="board">
        <aside class="services">
            <h2 class="services-title">Services</h2>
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
                        <span class="service-mark" aria-hidden="true"></span>
                        <span class="service-name">{{ group.service }}</span>
                        <span
                            class="dot"
                            :class="{ 'dot--overdue': serviceOverdue(group) }"
                            :aria-label="serviceOverdue(group) ? 'Overdue' : 'On time'"
                        ></span>
                    </button>
                </li>
            </ul>
        </aside>

        <section class="detail">
            <div class="detail-bar">
                <p class="crumb">Checklists <span v-if="selected">/ {{ selected.service }}</span></p>
                <div class="detail-tools">
                    <input
                        v-model="day"
                        class="day"
                        type="date"
                        :max="today()"
                        aria-label="Checklist day"
                    >
                    <button type="button" class="refresh" :disabled="isLoading || historyLoading" aria-label="Refresh" @click="refresh">
                        <svg viewBox="0 0 24 24"><path d="M21 12a9 9 0 1 1-2.2-5.8"/><path d="M21 4v5h-5"/></svg>
                    </button>
                </div>
            </div>

            <p v-if="historyError" class="note">{{ historyError }}</p>
            <p v-else-if="historyLoading" class="note">Loading this day…</p>
            <p v-else-if="!selected" class="note">Moments show up here after a service registers them.</p>

            <template v-else>
                <header class="service-head">
                    <span class="service-logo" aria-hidden="true"></span>
                    <div>
                        <h1>{{ selected.service }}</h1>
                    </div>
                </header>

                <article v-for="card in selected.checklists" :key="card.id" class="card">
                    <header class="card-head">
                        <div>
                            <h2>Checklist</h2>
                            <p>{{ card.title }}</p>
                        </div>
                        <div class="card-meta">
                            <span class="chip" :class="`chip--${card.status}`">{{ processLabel(card.status) }}</span>
                            <span class="start">Start: {{ startedLabel(card.started_at) }}</span>
                        </div>
                    </header>
                    <div class="table-wrap">
                        <table>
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
                                <tr v-for="step in card.steps" :key="step.name">
                                    <td class="time">{{ clockOf(step.actual_at) }}</td>
                                    <td class="time">{{ expectedLabel(step) }}</td>
                                    <td>{{ step.action || step.name }}</td>
                                    <td>{{ step.result || '—' }}</td>
                                    <td>
                                        <span class="pill" :class="`pill--${step.status}`">{{ stepLabel(step.status) }}</span>
                                    </td>
                                </tr>
                                <tr v-if="!card.steps.length">
                                    <td colspan="5" class="empty-row">No steps.</td>
                                </tr>
                            </tbody>
                        </table>
                    </div>
                </article>
            </template>
        </section>
    </div>
</template>

<style scoped>
.board {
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
    align-items: center;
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
    width: 1.1rem;
    height: 1.1rem;
    border-radius: 4px;
    background:
        linear-gradient(#9ed492, #9ed492) 0 0 / 7px 7px no-repeat,
        linear-gradient(#c6ecc0, #c6ecc0) 7px 7px / 7px 7px no-repeat;
}

.service-name {
    flex: 1;
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.dot {
    width: 0.55rem;
    height: 0.55rem;
    border-radius: 50%;
    background: #3cae3a;
}

.dot--overdue {
    background: #f5a524;
}

.detail-bar {
    display: flex;
    justify-content: space-between;
    align-items: center;
    gap: 1rem;
    margin-bottom: 1rem;
}

.crumb {
    margin: 0;
    color: var(--gray);
    font-size: 0.8125rem;
}

.detail-tools {
    display: flex;
    align-items: center;
    gap: 0.5rem;
}

.day,
.refresh {
    border: 1px solid #e4e4e7;
    background: #fff;
    border-radius: 12px;
    font: inherit;
}

.day {
    padding: 0.45rem 0.7rem;
    color: var(--dark);
}

.refresh {
    width: 2.25rem;
    height: 2.25rem;
    display: grid;
    place-items: center;
    cursor: pointer;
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
    box-shadow: inset 0 0 0 8px #d9f5d2;
}

.card {
    background: #fff;
    border: 1px solid #e7f3e6;
    border-radius: 18px;
    padding: 1rem 1rem 0.4rem;
    margin-bottom: 1rem;
}

.card-head {
    display: flex;
    justify-content: space-between;
    gap: 1rem;
    align-items: flex-start;
    margin-bottom: 0.75rem;
}

.card-head h2 {
    margin: 0;
    font-size: 1rem;
    font-weight: 400;
}

.card-head p {
    margin: 0.15rem 0 0;
    color: var(--gray);
    font-size: 0.8125rem;
}

.card-meta {
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: 0.25rem;
}

.chip,
.pill {
    display: inline-flex;
    align-items: center;
    border-radius: 999px;
    padding: 0.2rem 0.6rem;
    font-size: 0.75rem;
}

.chip--running,
.chip--done,
.pill--success {
    background: #e8f8e6;
    color: #1f8a38;
}

.chip--waiting,
.pill--waiting {
    background: #f4f4f5;
    color: #6b6b70;
}

.chip--overdue,
.pill--overdue {
    background: #fff4e5;
    color: #b86e00;
}

.start {
    color: var(--gray);
    font-size: 0.75rem;
}

.table-wrap {
    overflow-x: auto;
}

table {
    width: 100%;
    border-collapse: collapse;
    font-size: 0.875rem;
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

@media (max-width: 800px) {
    .board {
        grid-template-columns: 1fr;
    }

    .card-head,
    .detail-bar {
        flex-direction: column;
        align-items: flex-start;
    }

    .card-meta {
        align-items: flex-start;
    }
}
</style>
