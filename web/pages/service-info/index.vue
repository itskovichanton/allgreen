<script setup lang="ts">
import { compareServiceCards } from '~/composables/useServiceInfo'

useHead({ title: 'Services' })

const headerChrome = useHeaderChrome()
const { formatTimeAgo, startTickInterval } = useFormatTime()
const {
    items,
    isLoading,
    isRefreshing,
    hasLoadError,
    lastUpdateTime,
    fetchDeploys,
    refreshMs,
} = useServiceInfo()

const FLAG_SRC: Record<string, string> = {
    az: '/flags/az.svg',
    kg: '/flags/kg.webp',
    kz: '/flags/kz.png',
    ru: '/flags/ru.png',
}
const PAGE_SIZE = 20

const { selected } = useEnvironmentFilter()
const searchQuery = ref('')
const debouncedSearchQuery = ref('')
const selectedCategories = ref<string[]>([])
const page = ref(1)
let searchDebounceTimer: ReturnType<typeof setTimeout> | null = null

watch(searchQuery, (value) => {
    if (searchDebounceTimer) clearTimeout(searchDebounceTimer)
    searchDebounceTimer = setTimeout(() => {
        debouncedSearchQuery.value = value
    }, 300)
})

const categories = computed(() => {
    const map = new Map<string, string>()
    for (const item of items.value) {
        const code = item.categoryCode.trim().toLowerCase()
        if (!code || map.has(code)) continue
        map.set(code, item.categoryName || code)
    }
    return [...map.entries()]
        .map(([code, name]) => ({ code, name, src: FLAG_SRC[code] ?? '' }))
        .sort((a, b) => a.name.localeCompare(b.name, 'ru'))
})

function toggleCategory(code: string) {
    const selected = new Set(selectedCategories.value)
    if (selected.has(code)) selected.delete(code)
    else selected.add(code)
    selectedCategories.value = [...selected]
}

const filteredItems = computed(() => {
    const selected = new Set(selectedCategories.value)
    const query = debouncedSearchQuery.value.trim().toLowerCase()
    const words = query ? query.split(/\s+/).filter(Boolean) : []
    return items.value.filter((item) => {
        if (selected.size > 0 && !selected.has(item.categoryCode.trim().toLowerCase())) return false
        if (!allowsEnvironment(item.env)) return false
        return words.every((word) => item.searchText.includes(word))
    }).sort(compareServiceCards)
})

const pageCount = computed(() => Math.max(1, Math.ceil(filteredItems.value.length / PAGE_SIZE)))

watch([debouncedSearchQuery, selectedCategories], () => {
    page.value = 1
})

watch(pageCount, (count) => {
    if (page.value > count) page.value = count
})

const pageItems = computed(() => {
    const start = (page.value - 1) * PAGE_SIZE
    return filteredItems.value.slice(start, start + PAGE_SIZE)
})

const pageNumbers = computed(() => Array.from({ length: pageCount.value }, (_, index) => index + 1))

const headerStatusText = computed(() => {
    if (isLoading.value || isRefreshing.value) return 'Refreshing...'
    if (lastUpdateTime.value) return formatTimeAgo(lastUpdateTime.value)
    return '—'
})

watchEffect(() => {
    headerChrome.showStatus = true
    headerChrome.isLoading = isLoading.value || isRefreshing.value
    headerChrome.hasLoadError = hasLoadError.value
    headerChrome.statusText = headerStatusText.value
})

const emptyText = computed(() => {
    if (items.value.length === 0 && (isLoading.value || isRefreshing.value)) return 'Loading...'
    if (debouncedSearchQuery.value.trim() || selectedCategories.value.length > 0) return 'Nothing found'
    return 'No services found'
})

let refreshTimer: ReturnType<typeof setInterval> | null = null
let tickTimer: ReturnType<typeof setInterval> | undefined

function loadServices() {
    return fetchDeploys(selected.value)
}

watch(selected, () => {
    page.value = 1
    void loadServices()
})

onMounted(() => {
    void loadServices()
    refreshTimer = setInterval(() => void loadServices(), refreshMs)
    tickTimer = startTickInterval()
})

onUnmounted(() => {
    headerChrome.showStatus = false
    if (refreshTimer !== null) clearInterval(refreshTimer)
    if (tickTimer !== undefined) clearInterval(tickTimer)
    if (searchDebounceTimer) clearTimeout(searchDebounceTimer)
})
</script>

<template>
    <main class="page">
        <div class="search-row">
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
                    placeholder="Search by name, description, category..."
                    autocomplete="off"
                    aria-label="Search services"
                />
            </div>
            <div class="search-tools">
                <EnvFilter />
                <div v-if="categories.length" class="categories" role="group" aria-label="Categories">
                    <button
                        v-for="category in categories"
                        :key="category.code"
                        type="button"
                        class="category-btn"
                        :class="{ 'category-btn--on': selectedCategories.includes(category.code) }"
                        :aria-pressed="selectedCategories.includes(category.code)"
                        :title="category.name"
                        @click="toggleCategory(category.code)"
                    >
                        <img v-if="category.src" :src="category.src" :alt="category.name" />
                        <span v-else class="category-code">{{ category.code }}</span>
                    </button>
                </div>
                <button
                    type="button"
                    class="refresh-btn"
                    :disabled="isLoading || isRefreshing"
                    aria-label="Refresh"
                    title="Refresh"
                    @click="loadServices()"
                >
                    <span v-if="isRefreshing" class="spinner" aria-hidden="true" />
                    <MetaIcon v-else name="restart" />
                </button>
            </div>
        </div>

        <p v-if="pageItems.length === 0" class="empty">{{ emptyText }}</p>
        <ul v-else class="list">
            <li v-for="item in pageItems" :key="item.key">
                <ServiceInfoCard :item="item" />
            </li>
        </ul>

        <nav v-if="pageCount > 1" class="pager" aria-label="Pages">
            <button
                type="button"
                class="page-btn"
                :disabled="page === 1"
                @click="page = page - 1"
            >
                ←
            </button>
            <button
                v-for="number in pageNumbers"
                :key="number"
                type="button"
                class="page-btn"
                :class="{ 'page-btn--on': number === page }"
                @click="page = number"
            >
                {{ number }}
            </button>
            <button
                type="button"
                class="page-btn"
                :disabled="page === pageCount"
                @click="page = page + 1"
            >
                →
            </button>
        </nav>
    </main>
</template>

<style scoped>
.page {
    max-width: 860px;
    margin: 0 auto;
    padding: 2rem;
}

.search-row {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.65rem;
    margin-bottom: 1rem;
}

.search-input-wrap {
    position: relative;
    display: flex;
    align-items: center;
    flex: 1 1 auto;
    min-width: 12rem;
}

.search-icon {
    position: absolute;
    left: 1rem;
    top: 50%;
    transform: translateY(-50%);
    color: var(--gray);
    pointer-events: none;
    display: flex;
}

.search-input {
    width: 100%;
    padding: 0.6rem 1rem 0.6rem 2.75rem;
    font-size: 0.9375rem;
    font-weight: 300;
    font-family: inherit;
    color: var(--dark);
    background: rgba(0, 0, 0, 0.04);
    border: 1px solid rgba(0, 0, 0, 0.08);
    border-radius: 10px;
    outline: none;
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

.search-tools {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    flex: 0 0 auto;
    margin-left: auto;
}

.categories {
    display: flex;
    align-items: center;
    gap: 0.35rem;
    flex: 0 0 auto;
}

.category-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 2.35rem;
    height: 2rem;
    padding: 0;
    border: 1px solid rgba(0, 0, 0, 0.14);
    border-radius: 8px;
    background: #fff;
    box-shadow: 0 1px 0 rgba(0, 0, 0, 0.12);
    cursor: pointer;
}

.category-btn img {
    width: 1.35rem;
    height: 0.95rem;
    object-fit: cover;
    border-radius: 2px;
    pointer-events: none;
}

.category-code {
    font-size: 0.65rem;
    font-weight: 400;
    letter-spacing: 0.03em;
    text-transform: uppercase;
    color: var(--dark);
}

.category-btn--on {
    background: rgba(0, 0, 0, 0.06);
    box-shadow: inset 0 2px 4px rgba(0, 0, 0, 0.2);
    border-color: rgba(0, 0, 0, 0.22);
}

.refresh-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    flex: 0 0 auto;
    width: 2.35rem;
    height: 2rem;
    padding: 0;
    color: var(--dark);
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.16);
    border-radius: 8px;
    cursor: pointer;
}

.refresh-btn:hover:not(:disabled) {
    background: #f4fbf3;
    border-color: #b7dfb4;
}

.refresh-btn:disabled {
    opacity: 0.55;
    cursor: default;
}

.spinner {
    width: 14px;
    height: 14px;
    border: 2px solid rgba(0, 0, 0, 0.15);
    border-top-color: currentColor;
    border-radius: 50%;
    animation: list-spin 0.7s linear infinite;
}

@keyframes list-spin {
    to {
        transform: rotate(360deg);
    }
}

.pager {
    display: flex;
    justify-content: center;
    flex-wrap: wrap;
    gap: 0.35rem;
    margin-top: 1.25rem;
}

.page-btn {
    min-width: 2rem;
    height: 2rem;
    padding: 0 0.45rem;
    font-family: inherit;
    font-size: 0.8125rem;
    font-weight: 300;
    color: var(--dark);
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.14);
    border-radius: 8px;
    cursor: pointer;
}

.page-btn:disabled {
    opacity: 0.4;
    cursor: default;
}

.page-btn--on {
    background: rgba(0, 0, 0, 0.06);
    box-shadow: inset 0 1px 3px rgba(0, 0, 0, 0.16);
}

.list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
}

.empty {
    margin: 2rem 0 0;
    text-align: center;
    font-size: 0.875rem;
    font-weight: 300;
    color: var(--gray);
}
</style>
