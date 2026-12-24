<script setup lang="ts">
import { barWidth, cpuStateLabel, formatCpu, formatKb, usedPercent, formatUptime, type MachineCard, type MachineVolume } from '~/composables/useMachines'

useHead({ title: 'Machines' })

const FLAG_SRC: Record<string, string> = {
    az: '/flags/az.svg',
    kg: '/flags/kg.webp',
    kz: '/flags/kz.png',
    ru: '/flags/ru.png',
}

const { machines: items, loadMachines, showRequestFailed } = useMachines()
const { canSettings } = useAccess()

const isLoading = ref(items.value.length === 0)
const isRefreshing = ref(false)
const hasLoadError = ref(false)
const searchQuery = ref('')
let refreshTimer: ReturnType<typeof setInterval> | null = null

function dutyName(item: MachineCard) {
    const person = item.team.find((member) => member.duty_role === 'primary')
        ?? item.team.find((member) => member.on_duty)
    return person ? (person.name || person.username) : ''
}

function title(item: MachineCard) {
    return item.name || item.hostname || item.ip
}

function sortKey(item: MachineCard) {
    return (item.name || item.ip).trim().toLowerCase()
}

function isInactive(item: MachineCard) {
    return item.healthcheck_enabled === false
}

const visible = computed(() => {
    const query = searchQuery.value.trim().toLowerCase()
    const filtered = !query
        ? items.value.slice()
        : items.value.filter((item) => {
            const team = item.team.map((person) => `${person.name} ${person.username} ${person.role}`).join(' ')
            const haystack = [item.name, item.ip, item.description, item.env, item.category, item.hostname, team]
                .join(' ')
                .toLowerCase()
            return haystack.includes(query)
        })
    return filtered.sort((a, b) => {
        const inactiveDiff = Number(isInactive(a)) - Number(isInactive(b))
        if (inactiveDiff !== 0) return inactiveDiff
        const byName = sortKey(a).localeCompare(sortKey(b), 'en', { sensitivity: 'base', numeric: true })
        if (byName !== 0) return byName
        return a.ip.localeCompare(b.ip, 'en', { numeric: true })
    })
})

function flag(category: string) {
    return FLAG_SRC[category.trim().toLowerCase()] || ''
}

function statusLabel(item: MachineCard) {
    if (item.healthcheck_enabled === false) return 'Inactive'
    return item.reachable ? 'Online' : 'Unreachable'
}

function statusClass(item: MachineCard) {
    if (item.healthcheck_enabled === false) return 'badge--idle'
    return item.reachable ? 'badge--up' : 'badge--down'
}

function barClass(percent: number | null, cpu = false) {
    if (percent == null) return ''
    if (cpu) {
        if (percent >= 100) return 'meter-fill--hot'
        if (percent >= 70) return 'meter-fill--warm'
        return ''
    }
    if (percent >= 90) return 'meter-fill--hot'
    if (percent >= 75) return 'meter-fill--warm'
    return ''
}

function volumeLabel(volume: MachineVolume | null) {
    return `${formatKb(volume?.used ?? null)} / ${formatKb(volume?.total ?? null)}`
}

function swapLabel(volume: MachineVolume | null) {
    if (!volume || volume.total == null) return '—'
    if (volume.total <= 0) return 'none'
    return volumeLabel(volume)
}

function cpuLabel(item: MachineCard) {
    const state = item.reachable ? cpuStateLabel(item.cpu?.state) : ''
    return state ? `CPU · ${state}` : 'CPU'
}

async function load(refresh = false) {
    if (refresh) isRefreshing.value = true
    else if (!items.value.length) isLoading.value = true
    hasLoadError.value = false
    try {
        items.value = await loadMachines()
    } catch (error) {
        hasLoadError.value = true
        if (!(error instanceof Error) || !error.message) showRequestFailed('Failed to load machines', error)
    } finally {
        isLoading.value = false
        isRefreshing.value = false
    }
}

onMounted(() => {
    load()
    refreshTimer = setInterval(() => load(true), 60_000)
})

onBeforeUnmount(() => {
    if (refreshTimer) clearInterval(refreshTimer)
})
</script>

<template>
    <div class="page">
        <div class="toolbar">
            <h1>Machines</h1>
            <div class="toolbar-actions">
                <NuxtLink v-if="canSettings" to="/settings?tab=machines" class="refresh">Edit</NuxtLink>
                <button
                    type="button"
                    class="icon-btn"
                    :disabled="isRefreshing"
                    aria-label="Refresh"
                    title="Refresh"
                    @click="load(true)"
                >
                    <span v-if="isRefreshing" class="spinner" aria-hidden="true" />
                    <MetaIcon v-else name="restart" />
                </button>
            </div>
        </div>
        <p class="lead">Hosts the agent can see: who runs them, how full they are, and whether the agent answers.</p>
        <input v-model="searchQuery" class="search" type="search" placeholder="Search name, address, team, or description">

        <p v-if="isLoading && !items.length" class="note">Loading machines…</p>
        <p v-else-if="hasLoadError && !items.length" class="note">Machine list did not load.</p>
        <p v-else-if="!visible.length" class="note">No machines match.</p>

        <div v-else class="grid">
            <NuxtLink
                v-for="item in visible"
                :key="item.ip"
                class="card"
                :class="{ 'card--idle': item.healthcheck_enabled === false }"
                :to="`/machines/${encodeURIComponent(item.ip)}`"
            >
                <div class="card-top">
                    <img v-if="flag(item.category)" class="flag" :src="flag(item.category)" alt="">
                    <div class="card-title">
                        <strong>{{ title(item) }}</strong>
                        <span>{{ item.ip }}</span>
                    </div>
                    <span class="badge" :class="statusClass(item)">
                        {{ statusLabel(item) }}
                    </span>
                </div>
                <p v-if="item.description" class="desc">{{ item.description }}</p>
                <p v-else class="desc desc--empty">No description</p>
                <dl class="facts">
                    <div>
                        <dt>Environment</dt>
                        <dd>{{ item.env || '—' }}</dd>
                    </div>
                    <div>
                        <dt>Uptime</dt>
                        <dd>{{ item.reachable ? formatUptime(item.cpu?.uptime_seconds ?? null) : '—' }}</dd>
                    </div>
                    <div>
                        <dt>Team</dt>
                        <dd>{{ item.team.length ? item.team.length : '—' }}</dd>
                    </div>
                    <div>
                        <dt>Duty</dt>
                        <dd>{{ dutyName(item) || 'Nobody' }}</dd>
                    </div>
                </dl>
                <div class="meters">
                    <div class="meter">
                        <div class="meter-label">
                            <span>Memory</span>
                            <span>{{ volumeLabel(item.ram) }}</span>
                        </div>
                        <div class="meter-track">
                            <div
                                class="meter-fill"
                                :class="barClass(usedPercent(item.ram))"
                                :style="{ width: `${barWidth(usedPercent(item.ram))}%` }"
                            />
                        </div>
                    </div>
                    <div class="meter">
                        <div class="meter-label">
                            <span>Disk</span>
                            <span>{{ volumeLabel(item.disk) }}</span>
                        </div>
                        <div class="meter-track">
                            <div
                                class="meter-fill"
                                :class="barClass(usedPercent(item.disk))"
                                :style="{ width: `${barWidth(usedPercent(item.disk))}%` }"
                            />
                        </div>
                    </div>
                    <div class="meter">
                        <div class="meter-label">
                            <span>{{ cpuLabel(item) }}</span>
                            <span>{{ item.reachable ? formatCpu(item.cpu?.percent) : '—' }}</span>
                        </div>
                        <div class="meter-track">
                            <div
                                class="meter-fill"
                                :class="barClass(item.cpu?.percent ?? null, true)"
                                :style="{ width: `${item.reachable ? barWidth(item.cpu?.percent ?? null) : 0}%` }"
                            />
                        </div>
                    </div>
                    <div class="meter">
                        <div class="meter-label">
                            <span>Swap</span>
                            <span>{{ item.reachable ? swapLabel(item.swap) : '—' }}</span>
                        </div>
                        <div class="meter-track">
                            <div
                                class="meter-fill"
                                :class="barClass(usedPercent(item.swap))"
                                :style="{ width: `${item.reachable ? barWidth(usedPercent(item.swap)) : 0}%` }"
                            />
                        </div>
                    </div>
                </div>
            </NuxtLink>
        </div>
    </div>
</template>

<style scoped>
.page {
    max-width: 920px;
    margin: 0 auto;
    padding: 2rem;
}

.toolbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
}

.toolbar-actions {
    display: flex;
    align-items: center;
    gap: 0.45rem;
}

h1 {
    margin: 0;
    font-size: 1.6rem;
    font-weight: 400;
}

.lead,
.note,
.desc {
    color: var(--gray);
    font-weight: 200;
}

.lead {
    margin: 0.45rem 0 1rem;
    font-size: 0.9rem;
}

.search {
    width: 100%;
    margin-bottom: 1rem;
    padding: 0.65rem 0.8rem;
    border: 1px solid rgba(0, 0, 0, 0.14);
    border-radius: 10px;
    background: #fff;
    font: inherit;
}

.refresh {
    border: 1px solid rgba(0, 0, 0, 0.14);
    border-radius: 10px;
    background: #fff;
    padding: 0.45rem 0.8rem;
    font: inherit;
    color: inherit;
    text-decoration: none;
    cursor: pointer;
}

.refresh:hover:not(:disabled) {
    background: #f4fbf3;
    border-color: #b7dfb4;
}

.icon-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 2.15rem;
    height: 2.15rem;
    padding: 0;
    border: 1px solid rgba(0, 0, 0, 0.14);
    border-radius: 10px;
    background: #fff;
    color: inherit;
    cursor: pointer;
}

.icon-btn:hover:not(:disabled) {
    background: #f4fbf3;
    border-color: #b7dfb4;
}

.icon-btn:disabled {
    opacity: 0.55;
    cursor: default;
}

.spinner {
    width: 14px;
    height: 14px;
    border: 2px solid rgba(0, 0, 0, 0.15);
    border-top-color: currentColor;
    border-radius: 50%;
    animation: machines-spin 0.7s linear infinite;
}

@keyframes machines-spin {
    to {
        transform: rotate(360deg);
    }
}

.grid {
    display: grid;
    gap: 0.85rem;
}

.card {
    display: block;
    padding: 1rem 1.05rem 1.05rem;
    border: 1px solid rgba(0, 0, 0, 0.12);
    border-radius: 14px;
    background: rgba(255, 255, 255, 0.92);
    color: inherit;
    text-decoration: none;
}

.card-top {
    display: flex;
    align-items: center;
    gap: 0.7rem;
}

.flag {
    width: 1.35rem;
    height: 1rem;
    object-fit: cover;
    border-radius: 2px;
}

.card-title {
    min-width: 0;
    display: flex;
    flex-direction: column;
}

.card-title strong {
    font-weight: 500;
}

.card-title span,
.facts dd {
    color: var(--gray);
    font-size: 0.82rem;
    font-weight: 200;
}

.badge {
    margin-left: auto;
    padding: 0.18rem 0.5rem;
    border-radius: 999px;
    font-size: 0.75rem;
    white-space: nowrap;
}

.badge--up {
    background: #e7f7e4;
    color: #217a22;
}

.badge--down {
    background: #f8ecea;
    color: #a33b2e;
}

.badge--idle {
    background: #f1f1f1;
    color: #6b6b6b;
}

.card--idle {
    opacity: 0.72;
}

.desc {
    margin: 0.7rem 0 0;
    font-size: 0.9rem;
}

.facts {
    display: grid;
    grid-template-columns: repeat(4, minmax(0, 1fr));
    gap: 0.6rem;
    margin: 0.85rem 0 0;
}

@media (max-width: 720px) {
    .facts {
        grid-template-columns: repeat(2, minmax(0, 1fr));
    }
}

.facts dt {
    font-size: 0.72rem;
    letter-spacing: 0.02em;
    text-transform: uppercase;
    color: var(--gray);
    font-weight: 300;
}

.facts dd {
    margin: 0.15rem 0 0;
}

.meters {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 0.65rem 1.1rem;
    margin-top: 0.85rem;
}

.meter {
    min-width: 0;
}

.meter-label {
    display: flex;
    justify-content: space-between;
    gap: 1rem;
    font-size: 0.78rem;
    color: var(--gray);
}

.meter-track {
    height: 0.4rem;
    margin-top: 0.28rem;
    border-radius: 999px;
    background: rgba(0, 0, 0, 0.06);
    overflow: hidden;
}

.meter-fill {
    height: 100%;
    background: #3cae3a;
}

.meter-fill--warm {
    background: #d39a2d;
}

.meter-fill--hot {
    background: #d15b4a;
}
</style>
