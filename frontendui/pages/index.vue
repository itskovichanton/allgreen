<script setup lang="ts">
/**
 * Здоровье сервисов — мониторинг проектов с отслеживанием изменений и ошибок.
 */

import type { ProjectId } from '~/types/project'

useHead({ title: 'Здоровье сервисов' })

const { isAuthenticated } = useAuth()
const headerChrome = useHeaderChrome()

const {
    projects,
    isLoading,
    lastUpdateTime,
    hasLoadError,
    updatedIds,
    sortedProjects,
    getHistory,
    fetchProjects,
    voiceAlertsEnabled,
    soundAlertsEnabled,
    errorsOnlyEnabled,
    browserNotificationsEnabled,
    setBrowserNotificationsEnabled,
} = useProjects()

const { formatTimeAgo, formatDateTime, startTickInterval } = useFormatTime()
const {
    pullDistance,
    PULL_THRESHOLD,
    setupListeners: setupPullListeners,
} = usePullToRefresh(fetchProjects)

const selectedProjectId = ref<ProjectId | null>(null)

/** Строка поиска (ввод пользователя) */
const searchQuery = ref('')
/** Строка поиска с задержкой — фильтр применяется после окончания ввода */
const debouncedSearchQuery = ref('')
const searchDropdownOpen = ref(false)
const searchRowRef = ref<HTMLElement | null>(null)

const SEARCH_HISTORY_KEY = 'project-search-history'
const SEARCH_HISTORY_MAX = 10
const searchHistory = ref<string[]>([])
function loadSearchHistory() {
    if (import.meta.client) {
        try {
            const raw = localStorage.getItem(SEARCH_HISTORY_KEY)
            searchHistory.value = raw ? JSON.parse(raw) : []
        } catch {
            searchHistory.value = []
        }
    }
}
function saveSearchHistory() {
    if (import.meta.client) {
        try {
            localStorage.setItem(SEARCH_HISTORY_KEY, JSON.stringify(searchHistory.value))
        } catch {}
    }
}
function addToSearchHistory(query: string) {
    const q = query.trim()
    if (!q) return
    searchHistory.value = [q, ...searchHistory.value.filter((s) => s !== q)].slice(0, SEARCH_HISTORY_MAX)
    saveSearchHistory()
}

let searchDebounceTimer: ReturnType<typeof setTimeout> | null = null
watch(searchQuery, (v) => {
    if (searchDebounceTimer) clearTimeout(searchDebounceTimer)
    searchDebounceTimer = setTimeout(() => {
        debouncedSearchQuery.value = v
    }, 300)
})

function onSearchFocus() {
    searchDropdownOpen.value = searchHistory.value.length > 0
}
function onSearchBlur() {
    if (searchQuery.value.trim()) addToSearchHistory(searchQuery.value)
    setTimeout(() => { searchDropdownOpen.value = false }, 150)
}
function onSearchKeydown(e: KeyboardEvent) {
    if (e.key === 'Escape') {
        searchDropdownOpen.value = false
        e.preventDefault()
    }
    if (e.key === 'Enter') {
        if (searchQuery.value.trim()) addToSearchHistory(searchQuery.value)
        searchDropdownOpen.value = false
    }
}
function selectSearchHistoryItem(item: string) {
    searchQuery.value = item
    searchDropdownOpen.value = false
}

/** Список проектов: все слова запроса должны встречаться в project.name или project.message (порядок и регистр не важны) */
const filteredProjects = computed(() => {
    const source = errorsOnlyEnabled.value
        ? sortedProjects.value.filter((p) => p.hasError)
        : sortedProjects.value
    const q = debouncedSearchQuery.value.trim().toLowerCase()
    if (!q) return source
    const words = q.split(/\s+/).filter(Boolean)
    const nameLower = (p: { name: string; message?: string }) => p.name.toLowerCase()
    const messageLower = (p: { name: string; message?: string }) => (p.message ?? '').toLowerCase()
    return source.filter((p) =>
        words.every((word) => nameLower(p).includes(word) || messageLower(p).includes(word))
    )
})

const headerStatusText = computed(() => {
    if (isLoading.value) return 'Обновление...'
    if (lastUpdateTime.value) return `${formatTimeAgo(lastUpdateTime.value)}`
    return '—'
})

watchEffect(() => {
    headerChrome.showStatus = true
    headerChrome.isLoading = isLoading.value
    headerChrome.hasLoadError = hasLoadError.value
    headerChrome.statusText = headerStatusText.value
})

function onBrowserNotificationsToggle(event: Event) {
    const want = (event.target as HTMLInputElement).checked
    void setBrowserNotificationsEnabled(want)
}

function openHistory(projectId: ProjectId) {
    selectedProjectId.value = projectId
}

function closeHistory() {
    selectedProjectId.value = null
}

const selectedProjectName = computed(() => {
    if (selectedProjectId.value === null) return ''
    return projects.value.find((p) => p.id === selectedProjectId.value)?.name ?? ''
})

const selectedProjectHistory = computed(() => {
    if (selectedProjectId.value === null) return []
    return getHistory(selectedProjectId.value)
})

watch(selectedProjectId, (id) => {
    const handler = (e: KeyboardEvent) => {
        if (e.key === 'Escape') closeHistory()
    }
    if (id !== null) {
        window.addEventListener('keydown', handler)
    }
    return () => window.removeEventListener('keydown', handler)
})

onMounted(() => {
    loadSearchHistory()
})

let tickIntervalId: ReturnType<typeof setInterval> | undefined
let cleanupPull: (() => void) | undefined

watch(
    isAuthenticated,
    (authenticated) => {
        if (!authenticated) {
            if (tickIntervalId !== undefined) {
                clearInterval(tickIntervalId)
                tickIntervalId = undefined
            }
            if (cleanupPull) {
                cleanupPull()
                cleanupPull = undefined
            }
            return
        }
        tickIntervalId = startTickInterval()
        cleanupPull = setupPullListeners()
    },
    { immediate: true }
)

onUnmounted(() => {
    headerChrome.showStatus = false
    if (tickIntervalId !== undefined) clearInterval(tickIntervalId)
    if (cleanupPull) cleanupPull()
})
</script>

<template>
                <main class="main">
            <div class="control-panel">
                <label class="voice-toggle">
                    <input
                        v-model="soundAlertsEnabled"
                        type="checkbox"
                        class="voice-toggle-input"
                    />
                    <span class="voice-toggle-switch" aria-hidden="true"></span>
                    <span class="voice-toggle-label">Звук</span>
                </label>
                <label class="voice-toggle">
                    <input
                        v-model="voiceAlertsEnabled"
                        type="checkbox"
                        class="voice-toggle-input"
                    />
                    <span class="voice-toggle-switch" aria-hidden="true"></span>
                    <span class="voice-toggle-label">Голос</span>
                </label>
                <label class="voice-toggle">
                    <input
                        :checked="browserNotificationsEnabled"
                        type="checkbox"
                        class="voice-toggle-input"
                        @change="onBrowserNotificationsToggle"
                    />
                    <span class="voice-toggle-switch" aria-hidden="true"></span>
                    <span class="voice-toggle-label">Уведомления</span>
                </label>
                <label class="voice-toggle">
                    <input
                        v-model="errorsOnlyEnabled"
                        type="checkbox"
                        class="voice-toggle-input"
                    />
                    <span class="voice-toggle-switch" aria-hidden="true"></span>
                    <span class="voice-toggle-label">Только ошибки</span>
                </label>
            </div>
            <PullIndicator :pull-distance="pullDistance" :pull-threshold="PULL_THRESHOLD" />
            <div ref="searchRowRef" class="search-row">
                <div class="search-input-wrap">
                    <span class="search-icon" aria-hidden="true">
                        <svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                            <circle cx="11" cy="11" r="8"/>
                            <path d="m21 21-4.35-4.35"/>
                        </svg>
                    </span>
                    <input
                        v-model="searchQuery"
                        type="search"
                        class="search-input"
                        placeholder="Поиск..."
                        autocomplete="off"
                        aria-label="Поиск"
                        @focus="onSearchFocus"
                        @blur="onSearchBlur"
                        @keydown="onSearchKeydown"
                    />
                </div>
                <div v-if="searchDropdownOpen && searchHistory.length" class="search-dropdown">
                    <button
                        v-for="item in searchHistory"
                        :key="item"
                        type="button"
                        class="search-dropdown-item"
                        @mousedown.prevent="selectSearchHistoryItem(item)"
                    >
                        {{ item }}
                    </button>
                </div>
            </div>
            <ProjectList
                :projects="filteredProjects"
                :updated-ids="updatedIds"
                @select="openHistory"
            />
            </main>

            <Teleport to="body">
                <HistoryModal
                    v-if="selectedProjectId !== null"
                    :project-id="selectedProjectId"
                    :project-name="selectedProjectName"
                    :history="selectedProjectHistory"
                    :format-date-time="formatDateTime"
                    @close="closeHistory"
                />
            </Teleport>
</template>

<style scoped>
.main {
    max-width: 720px;
    margin: 0 auto;
    padding: 2rem;
}

.control-panel {
    margin-bottom: 0.75rem;
    display: flex;
    justify-content: flex-end;
    flex-wrap: wrap;
    gap: 1rem;
}

.voice-toggle {
    display: inline-flex;
    align-items: center;
    gap: 0.5rem;
    font-size: 0.8125rem;
    color: var(--gray);
    cursor: pointer;
}

.voice-toggle-input {
    position: absolute;
    opacity: 0;
    pointer-events: none;
}

.voice-toggle-switch {
    width: 32px;
    height: 18px;
    border-radius: 999px;
    background: #d4d4d8;
    position: relative;
    transition: background 0.2s;
}

.voice-toggle-switch::before {
    content: '';
    position: absolute;
    top: 2px;
    left: 2px;
    width: 14px;
    height: 14px;
    border-radius: 50%;
    background: #fff;
    box-shadow: 0 1px 2px rgba(0, 0, 0, 0.25);
    transition: transform 0.2s;
}

.voice-toggle-input:checked + .voice-toggle-switch {
    background: #fabb0066;
}

.voice-toggle-input:checked + .voice-toggle-switch::before {
    transform: translateX(14px);
}

.voice-toggle-label {
    user-select: none;
}

.search-row {
    margin-bottom: 1rem;
    position: relative;
}

.search-input-wrap {
    position: relative;
    display: flex;
    align-items: center;
}

.search-icon {
    position: absolute;
    left: 1rem;
    top: 50%;
    transform: translateY(-50%);
    color: var(--gray);
    pointer-events: none;
    display: flex;
    align-items: center;
    justify-content: center;
}

.search-input {
    width: 100%;
    padding: 0.6rem 1rem 0.6rem 2.75rem;
    font-size: 0.9375rem;
    font-weight: 300;
    color: var(--dark);
    background: rgba(0, 0, 0, 0.04);
    border: 1px solid rgba(0, 0, 0, 0.08);
    border-radius: 10px;
    outline: none;
    transition: border-color 0.2s, background 0.2s;
}

.search-input::placeholder {
    color: var(--gray);
}

.search-input:hover {
    background: rgba(0, 0, 0, 0.06);
}

.search-input:focus {
    border-color: var(--gray);
    background: #fff;
}

.search-dropdown {
    position: absolute;
    top: 100%;
    left: 0;
    right: 0;
    margin-top: 0.25rem;
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.08);
    border-radius: 10px;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.12);
    max-height: 240px;
    overflow-y: auto;
    z-index: 100;
}

.search-dropdown-item {
    display: block;
    width: 100%;
    padding: 0.5rem 1rem 0.5rem 2.75rem;
    font-size: 0.9375rem;
    font-weight: 300;
    color: var(--dark);
    background: none;
    border: none;
    text-align: left;
    cursor: pointer;
    transition: background 0.15s;
}

.search-dropdown-item:hover {
    background: rgba(0, 0, 0, 0.04);
}

.search-dropdown-item:first-child {
    border-radius: 9px 9px 0 0;
}

.search-dropdown-item:last-child {
    border-radius: 0 0 9px 9px;
}
</style>
