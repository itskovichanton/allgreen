<script setup lang="ts">
import { linksFromSelected } from '~/composables/useServiceLinks'

definePageMeta({ ssr: false })
useHead({ title: 'Связи' })

const FLAG_SRC: Record<string, string> = {
    az: '/flags/az.svg',
    kg: '/flags/kg.webp',
    kz: '/flags/kz.png',
    ru: '/flags/ru.png',
}

const EDGE_STYLE_KEY = 'links-edge-style'
const SHOW_DEV_KEY = 'links-show-dev'
const SHOW_DB_KEY = 'links-show-databases'
const SHOW_REDIS_KEY = 'links-show-redis'

const { graph, selectedIds, positions, isLoading, hasLoadError, load, setSelectedIds, setPositions } = useServiceLinks()
const searchQuery = ref('')
const selectedCountries = ref<string[]>([])
const layoutEpoch = ref(0)
const arrangeEpoch = ref(0)
const edgeStyle = ref<'angular' | 'straight'>('angular')
const showDev = ref(false)
const showDatabases = ref(true)
const showRedis = ref(true)
const settingsOpen = ref(false)

if (import.meta.client) {
    const stored = localStorage.getItem(EDGE_STYLE_KEY)
    if (stored === 'straight' || stored === 'angular') edgeStyle.value = stored
    showDev.value = localStorage.getItem(SHOW_DEV_KEY) === '1'
    const storedDb = localStorage.getItem(SHOW_DB_KEY)
    if (storedDb !== null) showDatabases.value = storedDb === '1'
    const storedRedis = localStorage.getItem(SHOW_REDIS_KEY)
    if (storedRedis !== null) showRedis.value = storedRedis === '1'
}

function setEdgeStyle(style: 'angular' | 'straight') {
    edgeStyle.value = style
    localStorage.setItem(EDGE_STYLE_KEY, style)
}

function setShowDev(checked: boolean) {
    showDev.value = checked
    localStorage.setItem(SHOW_DEV_KEY, checked ? '1' : '0')
}

function setShowDatabases(checked: boolean) {
    showDatabases.value = checked
    localStorage.setItem(SHOW_DB_KEY, checked ? '1' : '0')
}

function setShowRedis(checked: boolean) {
    showRedis.value = checked
    localStorage.setItem(SHOW_REDIS_KEY, checked ? '1' : '0')
}

function isDev(node: { env?: string }): boolean {
    return (node.env ?? '').trim().toLowerCase() === 'dev'
}

function isHiddenNode(node: { kind: string; env?: string }): boolean {
    if (!showDev.value && node.kind === 'service' && isDev(node)) return true
    if (!showDatabases.value && node.kind === 'database') return true
    if (!showRedis.value && node.kind === 'redis') return true
    return false
}

const listedGraph = computed(() => {
    const hidden = new Set(graph.value.nodes.filter(isHiddenNode).map((node) => node.id))
    if (!hidden.size) return graph.value
    return {
        nodes: graph.value.nodes.filter((node) => !hidden.has(node.id)),
        edges: graph.value.edges.filter((edge) => !hidden.has(edge.source) && !hidden.has(edge.target)),
    }
})

const deploys = computed(() => {
    return listedGraph.value.nodes
        .filter((node) => node.kind === 'service')
        .slice()
        .sort((a, b) => a.title.localeCompare(b.title, 'ru') || a.address.localeCompare(b.address))
})

const countries = computed(() => {
    const map = new Map<string, string>()
    for (const node of deploys.value) {
        const code = node.country_code?.trim().toLowerCase() ?? ''
        if (!code || map.has(code)) continue
        map.set(code, node.country_name || code)
    }
    return [...map.entries()]
        .map(([code, name]) => ({ code, name, src: FLAG_SRC[code] ?? '' }))
        .sort((a, b) => a.name.localeCompare(b.name, 'ru'))
})

function flagSrc(code: string | undefined): string {
    const key = code?.trim().toLowerCase() ?? ''
    return FLAG_SRC[key] ?? ''
}

function toggleCountry(code: string) {
    const selected = new Set(selectedCountries.value)
    if (selected.has(code)) selected.delete(code)
    else selected.add(code)
    selectedCountries.value = [...selected]
}

const filteredDeploys = computed(() => {
    const query = searchQuery.value.trim().toLowerCase()
    const countries = new Set(selectedCountries.value)
    return deploys.value.filter((node) => {
        const code = node.country_code?.trim().toLowerCase() ?? ''
        if (countries.size > 0 && !countries.has(code)) return false
        if (!query) return true
        const haystack = `${node.title}\n${node.service_name ?? ''}\n${node.env ?? ''}\n${node.address}`.toLowerCase()
        return haystack.includes(query)
    })
})

const visible = computed(() => linksFromSelected(listedGraph.value, selectedIds.value))

function arrangeVisible() {
    if (!visible.value.nodes.length) return
    arrangeEpoch.value += 1
}

function resetSelection() {
    if (!selectedIds.value.length) return
    layoutEpoch.value += 1
    setSelectedIds([])
}

function toggleDeploy(id: string, checked: boolean) {
    const selected = new Set(selectedIds.value)
    if (checked) selected.add(id)
    else selected.delete(id)
    layoutEpoch.value += 1
    setSelectedIds([...selected])
}

let refreshTimer: ReturnType<typeof setInterval> | null = null

onMounted(() => {
    load()
    refreshTimer = setInterval(load, 60_000)
})

function onSettingsKeydown(event: KeyboardEvent) {
    if (event.key === 'Escape') settingsOpen.value = false
}

watch(settingsOpen, (open) => {
    if (!import.meta.client) return
    if (open) window.addEventListener('keydown', onSettingsKeydown)
    else window.removeEventListener('keydown', onSettingsKeydown)
})

onUnmounted(() => {
    if (refreshTimer !== null) clearInterval(refreshTimer)
    if (import.meta.client) window.removeEventListener('keydown', onSettingsKeydown)
})
</script>

<template>
    <main class="page">
        <div class="workspace">
            <aside class="tools">
                <div class="tool-row">
                    <button type="button" class="reset-btn" @click="settingsOpen = true">
                        Настройки
                    </button>
                    <span class="tool-actions">
                        <button
                            type="button"
                            class="reset-btn"
                            :disabled="visible.nodes.length === 0"
                            @click="arrangeVisible"
                        >
                            Разместить
                        </button>
                        <button
                            type="button"
                            class="reset-btn"
                            :disabled="selectedIds.length === 0"
                            @click="resetSelection"
                        >
                            Сбросить
                        </button>
                    </span>
                </div>
                <h2 class="section">Сервисы</h2>
                <div v-if="countries.length" class="countries" role="group" aria-label="Страны">
                    <button
                        v-for="country in countries"
                        :key="country.code"
                        type="button"
                        class="country-btn"
                        :class="{ 'country-btn--on': selectedCountries.includes(country.code) }"
                        :aria-pressed="selectedCountries.includes(country.code)"
                        :title="country.name"
                        @click="toggleCountry(country.code)"
                    >
                        <img v-if="country.src" :src="country.src" :alt="country.name" />
                        <span v-else class="country-code">{{ country.code }}</span>
                    </button>
                </div>
                <input
                    v-model="searchQuery"
                    type="search"
                    class="search"
                    placeholder="Поиск сервиса..."
                    autocomplete="off"
                    aria-label="Поиск сервиса"
                />
                <p v-if="isLoading" class="hint">Загрузка...</p>
                <p v-else-if="hasLoadError" class="hint">Не удалось загрузить связи</p>
                <p v-else-if="filteredDeploys.length === 0" class="hint">Сервисы не найдены</p>
                <ul v-else class="deploy-list">
                    <li v-for="deploy in filteredDeploys" :key="deploy.id">
                        <label class="deploy">
                            <input
                                type="checkbox"
                                :checked="selectedIds.includes(deploy.id)"
                                @change="toggleDeploy(deploy.id, ($event.target as HTMLInputElement).checked)"
                            />
                            <img
                                v-if="flagSrc(deploy.country_code)"
                                class="deploy-flag"
                                :src="flagSrc(deploy.country_code)"
                                :alt="deploy.country_name || deploy.country_code"
                            />
                            <span class="deploy-text">
                                <span class="deploy-title">
                                    <span class="deploy-title-text">{{ deploy.title }}</span>
                                    <span v-if="deploy.env" class="deploy-env">{{ deploy.env }}</span>
                                </span>
                                <span class="deploy-address">{{ deploy.address }}</span>
                            </span>
                        </label>
                    </li>
                </ul>
            </aside>

            <section class="board">
                <p v-if="isLoading && graph.nodes.length === 0" class="hint board-hint">Загрузка...</p>
                <p v-else-if="hasLoadError && graph.nodes.length === 0" class="hint board-hint">Не удалось загрузить связи</p>
                <template v-else>
                    <p v-show="visible.nodes.length === 0" class="hint board-hint">Отметьте сервисы слева</p>
                    <ServiceLinksCanvas
                        v-show="visible.nodes.length > 0"
                        :nodes="visible.nodes"
                        :edges="visible.edges"
                        :selected-ids="selectedIds"
                        :positions="positions"
                        :relayout="layoutEpoch"
                        :arrange="arrangeEpoch"
                        :edge-style="edgeStyle"
                        @positions="setPositions"
                    />
                </template>
            </section>
        </div>

        <div v-if="settingsOpen" class="settings-overlay" @click.self="settingsOpen = false">
            <div class="settings" role="dialog" aria-labelledby="links-settings-title">
                <div class="settings-header">
                    <h2 id="links-settings-title" class="settings-title">Настройки</h2>
                    <button type="button" class="settings-close" aria-label="Закрыть" @click="settingsOpen = false">×</button>
                </div>
                <div class="settings-body">
                    <section class="settings-section">
                        <h3 class="settings-section-title">Отображение</h3>
                        <div class="edge-styles" role="group" aria-label="Вид стрелок">
                            <button
                                type="button"
                                class="edge-btn"
                                :class="{ 'edge-btn--on': edgeStyle === 'angular' }"
                                :aria-pressed="edgeStyle === 'angular'"
                                title="Угловатые"
                                @click="setEdgeStyle('angular')"
                            >
                                <svg viewBox="0 0 20 20" aria-hidden="true">
                                    <path d="M3 5.5h6.2v9H17" />
                                    <path d="M14.1 12.1 17 14.5l-2.9 2.4" />
                                </svg>
                            </button>
                            <button
                                type="button"
                                class="edge-btn"
                                :class="{ 'edge-btn--on': edgeStyle === 'straight' }"
                                :aria-pressed="edgeStyle === 'straight'"
                                title="Прямые"
                                @click="setEdgeStyle('straight')"
                            >
                                <svg viewBox="0 0 20 20" aria-hidden="true">
                                    <path d="M3.2 16.2 15.4 4.8" />
                                    <path d="M11.2 4.4 15.8 4.6 14.2 8.8" />
                                </svg>
                            </button>
                        </div>
                        <label class="show-dev">
                            <input
                                type="checkbox"
                                :checked="showDev"
                                @change="setShowDev(($event.target as HTMLInputElement).checked)"
                            />
                            <span>показывать dev-сервисы</span>
                        </label>
                    </section>
                    <section class="settings-section">
                        <h3 class="settings-section-title">Узлы</h3>
                        <label class="show-dev">
                            <input
                                type="checkbox"
                                :checked="showDatabases"
                                @change="setShowDatabases(($event.target as HTMLInputElement).checked)"
                            />
                            <span>базы данных</span>
                        </label>
                        <label class="show-dev">
                            <input
                                type="checkbox"
                                :checked="showRedis"
                                @change="setShowRedis(($event.target as HTMLInputElement).checked)"
                            />
                            <span>Redis</span>
                        </label>
                    </section>
                </div>
            </div>
        </div>
    </main>
</template>

<style scoped>
.page {
    padding: 0 1.25rem 1.25rem;
}

.workspace {
    display: flex;
    align-items: stretch;
    gap: 1rem;
    min-height: calc(100vh - 11rem);
}

.tools {
    flex: 0 0 17rem;
    display: flex;
    flex-direction: column;
    min-height: 0;
    max-height: calc(100vh - 11rem);
    padding: 0.85rem 0.75rem;
    border: 1px solid rgba(0, 0, 0, 0.08);
    border-radius: 12px;
    background: #fff;
}

.edge-styles {
    display: flex;
    gap: 0.35rem;
}

.tool-row {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
    margin: 0 0.15rem 0.75rem;
}

.tool-actions {
    display: flex;
    align-items: center;
    gap: 0.5rem;
}

.reset-btn {
    padding: 0.28rem 0.6rem;
    font-family: inherit;
    font-size: 0.75rem;
    font-weight: 400;
    color: var(--dark);
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.14);
    border-radius: 8px;
    box-shadow: 0 1px 0 rgba(0, 0, 0, 0.12);
    cursor: pointer;
}

.reset-btn:disabled {
    opacity: 0.45;
    cursor: default;
}

.edge-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 2.15rem;
    height: 1.7rem;
    padding: 0;
    color: var(--dark);
    border: 1px solid rgba(0, 0, 0, 0.14);
    border-radius: 8px;
    background: #fff;
    box-shadow: 0 1px 0 rgba(0, 0, 0, 0.12);
    cursor: pointer;
}

.edge-btn svg {
    width: 1.05rem;
    height: 1.05rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.6;
    stroke-linecap: round;
    stroke-linejoin: round;
}

.edge-btn--on {
    background: rgba(0, 0, 0, 0.06);
    box-shadow: inset 0 2px 4px rgba(0, 0, 0, 0.2);
    border-color: rgba(0, 0, 0, 0.22);
}

.section {
    margin: 0 0.35rem 0.65rem;
    font-size: 0.95rem;
    font-weight: 400;
}

.show-dev {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    margin: 0;
    font-size: 0.8125rem;
    font-weight: 400;
    color: var(--dark);
    cursor: pointer;
}

.settings-overlay {
    position: fixed;
    inset: 0;
    z-index: 40;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 1.5rem;
    background: rgba(0, 0, 0, 0.28);
}

.settings {
    width: min(24rem, 100%);
    background: #fff;
    border-radius: 16px;
    box-shadow: 0 16px 48px rgba(0, 0, 0, 0.18);
}

.settings-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 1rem 1.1rem 0.35rem;
}

.settings-title {
    margin: 0;
    font-size: 1.05rem;
    font-weight: 400;
}

.settings-close {
    width: 1.8rem;
    height: 1.8rem;
    padding: 0;
    border: none;
    background: transparent;
    font-size: 1.4rem;
    line-height: 1;
    color: var(--gray);
    cursor: pointer;
}

.settings-body {
    display: flex;
    flex-direction: column;
    gap: 1.1rem;
    padding: 0.6rem 1.1rem 1.15rem;
}

.settings-section {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 0.7rem;
}

.settings-section-title {
    margin: 0;
    font-size: 0.78rem;
    font-weight: 400;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    color: var(--gray);
}

.countries {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
    margin: 0 0.15rem 0.65rem;
}

.country-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 2.15rem;
    height: 1.7rem;
    padding: 0;
    border: 1px solid rgba(0, 0, 0, 0.14);
    border-radius: 8px;
    background: #fff;
    box-shadow: 0 1px 0 rgba(0, 0, 0, 0.12);
    cursor: pointer;
}

.country-btn img {
    width: 1.2rem;
    height: 0.85rem;
    object-fit: cover;
    border-radius: 2px;
    pointer-events: none;
}

.country-code {
    font-size: 0.62rem;
    font-weight: 400;
    letter-spacing: 0.03em;
    text-transform: uppercase;
}

.country-btn--on {
    background: rgba(0, 0, 0, 0.06);
    box-shadow: inset 0 2px 4px rgba(0, 0, 0, 0.2);
    border-color: rgba(0, 0, 0, 0.22);
}

.deploy-flag {
    width: 1.15rem;
    height: 0.8rem;
    margin-top: 0.2rem;
    object-fit: cover;
    border-radius: 2px;
    flex: 0 0 auto;
}

.search {
    width: 100%;
    margin-bottom: 0.65rem;
    padding: 0.45rem 0.7rem;
    font-size: 0.8125rem;
    font-weight: 300;
    font-family: inherit;
    color: var(--dark);
    background: rgba(0, 0, 0, 0.04);
    border: 1px solid rgba(0, 0, 0, 0.08);
    border-radius: 8px;
    outline: none;
}

.search:focus {
    border-color: var(--gray);
    background: #fff;
}

.deploy-list {
    list-style: none;
    margin: 0;
    padding: 0;
    overflow: auto;
}

.deploy {
    display: flex;
    align-items: flex-start;
    gap: 0.45rem;
    padding: 0.4rem 0.35rem;
    border-radius: 8px;
    cursor: pointer;
}

.deploy:hover {
    background: rgba(0, 0, 0, 0.04);
}

.deploy input {
    margin-top: 0.2rem;
}

.deploy-text {
    display: flex;
    flex-direction: column;
    min-width: 0;
}

.deploy-title {
    display: flex;
    align-items: baseline;
    gap: 0.35rem;
    font-size: 0.8125rem;
    font-weight: 400;
    color: var(--dark);
}

.deploy-title-text {
    min-width: 0;
}

.deploy-env {
    flex: 0 0 auto;
    font-size: 0.65rem;
    font-weight: 400;
    letter-spacing: 0.02em;
    color: var(--gray);
}

.deploy-address {
    font-size: 0.72rem;
    font-weight: 300;
    color: var(--gray);
    word-break: break-all;
}

.board {
    position: relative;
    flex: 1 1 auto;
    min-width: 0;
}

.board :deep(.canvas) {
    height: calc(100vh - 11rem);
}

.hint {
    margin: 0.4rem 0.35rem;
    font-size: 0.8125rem;
    font-weight: 300;
    color: var(--gray);
}

.board-hint {
    margin: 2rem 0 0;
    text-align: center;
}
</style>
