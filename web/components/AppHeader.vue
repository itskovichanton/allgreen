<script setup lang="ts">
const props = withDefaults(defineProps<{
    isLoading?: boolean
    hasLoadError?: boolean
    statusText?: string
    showStatus?: boolean
    userName?: string
    userRole?: string
}>(), {
    isLoading: false,
    hasLoadError: false,
    statusText: '',
    showStatus: false,
})

const { logout } = useAuth()
const { can, accountId, hasAvatar } = useAccess()
const route = useRoute()
const infoSectionActive = computed(() => route.path === '/service-info' || route.path.startsWith('/service-info/'))
const machinesSectionActive = computed(() => route.path === '/machines' || route.path.startsWith('/machines/'))
const onSettings = computed(() => route.path === '/settings' || route.path.startsWith('/settings/'))

const userMenuOpen = ref(false)
const userMenuWrapRef = ref<HTMLElement | null>(null)
const navRef = ref<HTMLElement | null>(null)
const indicatorReady = ref(false)
const indicatorStyle = ref({ left: '0px', top: '0px', width: '0px', opacity: '0' })
let indicatorFrame = 0

function updateNavIndicator() {
    const nav = navRef.value
    if (!nav) return
    const active = nav.querySelector<HTMLElement>('.app-nav-link.router-link-exact-active, .app-nav-link--current')
    if (!active) {
        indicatorStyle.value = { left: '0px', top: '0px', width: '0px', opacity: '0' }
        return
    }
    const navBox = nav.getBoundingClientRect()
    const linkBox = active.getBoundingClientRect()
    indicatorStyle.value = {
        left: `${linkBox.left - navBox.left + nav.scrollLeft}px`,
        top: `${linkBox.bottom - navBox.top - 2}px`,
        width: `${linkBox.width}px`,
        opacity: '1',
    }
    if (!indicatorReady.value) {
        requestAnimationFrame(() => {
            indicatorReady.value = true
        })
    }
}

function scheduleNavIndicator() {
    cancelAnimationFrame(indicatorFrame)
    indicatorFrame = requestAnimationFrame(updateNavIndicator)
}

function toggleUserMenu() {
    userMenuOpen.value = !userMenuOpen.value
}

function closeUserMenu() {
    userMenuOpen.value = false
}

function onLogout() {
    closeUserMenu()
    logout()
}

function onCloseSettings() {
    closeUserMenu()
    navigateTo('/')
}

function onDocClick(e: MouseEvent) {
    const el = userMenuWrapRef.value
    if (!el || !userMenuOpen.value) return
    if (!el.contains(e.target as Node)) closeUserMenu()
}

watch(
    () => [route.fullPath, can('read_health'), can('links_health'), onSettings.value] as const,
    async () => {
        if (onSettings.value) {
            indicatorReady.value = false
            indicatorStyle.value = { left: '0px', top: '0px', width: '0px', opacity: '0' }
            return
        }
        await nextTick()
        scheduleNavIndicator()
    },
    { immediate: true },
)

onMounted(() => {
    document.addEventListener('click', onDocClick)
    window.addEventListener('resize', scheduleNavIndicator)
    scheduleNavIndicator()
})
onUnmounted(() => {
    document.removeEventListener('click', onDocClick)
    window.removeEventListener('resize', scheduleNavIndicator)
    cancelAnimationFrame(indicatorFrame)
})
</script>

<template>
    <header class="header">
        <div class="header-inner">
            <div class="header-left">
                <div v-if="props.userName" ref="userMenuWrapRef" class="user-menu-wrap">
                    <div class="user-block">
                        <button
                            type="button"
                            class="user-avatar-btn"
                            :aria-expanded="userMenuOpen"
                            aria-haspopup="true"
                            aria-label="User menu"
                            @click.stop="toggleUserMenu"
                        >
                            <UserAvatar v-if="accountId" :user-id="accountId" :has-avatar="hasAvatar" />
                            <span v-else class="user-icon" aria-hidden="true">
                                <svg xmlns="http://www.w3.org/2000/svg" width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                    <path d="M20 21a8 8 0 0 0-16 0"/>
                                    <circle cx="12" cy="7" r="4"/>
                                </svg>
                            </span>
                        </button>
                        <div class="user-name">{{ props.userName }}</div>
                        <div v-if="props.userRole" class="user-role">{{ props.userRole }}</div>
                    </div>
                    <div v-show="userMenuOpen" class="user-dropdown">
                        <NuxtLink
                            v-if="!onSettings"
                            to="/settings?tab=appearance"
                            class="user-dropdown-item"
                            @click="closeUserMenu"
                        >
                            Settings
                        </NuxtLink>
                        <button v-if="onSettings" type="button" class="user-dropdown-item" @click="onCloseSettings">
                            Back to Main
                        </button>
                        <button type="button" class="user-dropdown-item" @click="onLogout">
                            Sign out
                        </button>
                    </div>
                </div>
            </div>
            <div class="logo">
                <span class="logo-symbol">
                    <img src="/logo.png" width="40" height="40" style="border-radius: 5px" alt="" />
                </span>
                <span class="brand-block">
                    <h1 class="brand">Allgreen</h1>
                </span>
            </div>
            <div class="header-controls">
                <span
                    v-if="props.showStatus"
                    class="sync"
                    :class="{ 'sync--active': !isLoading, 'sync--error': hasLoadError }"
                >
                    {{ statusText }}
                </span>
            </div>
            <nav v-if="!onSettings" ref="navRef" class="app-nav" aria-label="Sections">
                <NuxtLink v-if="can('read_health')" to="/" class="app-nav-link">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 13a8 8 0 1 0 16 0"/><path d="M12 13V7"/><path d="M12 13l4 2"/></svg>
                    Health
                </NuxtLink>
                <NuxtLink v-if="can('read_health')" to="/checklists" class="app-nav-link">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 6h11"/><path d="M9 12h11"/><path d="M9 18h11"/><path d="M4 6l1 1 2-2"/><path d="M4 12l1 1 2-2"/><path d="M4 18l1 1 2-2"/></svg>
                    Checklists
                </NuxtLink>
                <NuxtLink to="/service-info" class="app-nav-link" :class="{ 'app-nav-link--current': infoSectionActive }">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="4" width="16" height="16" rx="2"/><path d="M8 9h8M8 13h8M8 17h5"/></svg>
                    Services
                </NuxtLink>
                <NuxtLink to="/machines" class="app-nav-link" :class="{ 'app-nav-link--current': machinesSectionActive }">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="6" rx="1.5"/><rect x="3" y="14" width="18" height="6" rx="1.5"/><path d="M7 7h.01M7 17h.01"/></svg>
                    Machines
                </NuxtLink>
                <NuxtLink v-if="can('links_health')" to="/links" class="app-nav-link">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M9 12a5 5 0 0 1 0-7l1-1a5 5 0 0 1 7 7l-1 1"/><path d="M15 12a5 5 0 0 1 0 7l-1 1a5 5 0 0 1-7-7l1-1"/></svg>
                    Links
                </NuxtLink>
                <span
                    class="app-nav-indicator"
                    :class="{ 'app-nav-indicator--ready': indicatorReady }"
                    :style="indicatorStyle"
                    aria-hidden="true"
                />
            </nav>
        </div>
    </header>
</template>

<style scoped>
.header {
    padding: 1.5rem 2rem;
}

.header-inner {
    max-width: 920px;
    margin: 0 auto;
    display: grid;
    grid-template-columns: 1fr auto 1fr;
    align-items: center;
}

.app-nav {
    position: relative;
    grid-column: 1 / -1;
    display: flex;
    justify-content: center;
    gap: 1.15rem;
    flex-wrap: wrap;
    margin-top: 0.85rem;
}

.app-nav-link {
    position: relative;
    z-index: 1;
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    font-size: 0.8125rem;
    font-weight: 300;
    color: var(--gray);
    text-decoration: none;
    padding-bottom: 0.28rem;
}

.app-nav-link svg {
    width: 0.95rem;
    height: 0.95rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.8;
    stroke-linecap: round;
    stroke-linejoin: round;
}

.app-nav-link.router-link-exact-active,
.app-nav-link--current {
    color: var(--dark);
}

.app-nav-indicator {
    position: absolute;
    height: 2px;
    border-radius: 999px;
    background: #3cae3a;
    pointer-events: none;
    opacity: 0;
    transform: translateZ(0);
}

.app-nav-indicator--ready {
    transition:
        left 0.28s cubic-bezier(0.22, 1, 0.36, 1),
        top 0.28s cubic-bezier(0.22, 1, 0.36, 1),
        width 0.28s cubic-bezier(0.22, 1, 0.36, 1),
        opacity 0.18s ease;
}

.header-left {
    min-width: 0;
}

.user-menu-wrap {
    position: relative;
    justify-self: start;
    min-width: 0;
}

.user-block {
    display: grid;
    grid-template-columns: auto 1fr;
    grid-template-rows: auto auto;
    column-gap: 0.5rem;
    row-gap: 0.15rem;
    min-width: 0;
    align-items: center;
}

.user-avatar-btn {
    grid-row: 1 / span 2;
    align-self: center;
    display: flex;
    align-items: center;
    justify-content: center;
    width: 2.25rem;
    height: 2.25rem;
    padding: 0;
    border: none;
    border-radius: 50%;
    background: rgba(0, 0, 0, 0.05);
    cursor: pointer;
    transition: background 0.15s;
}

.user-avatar-btn:hover {
    background: rgba(0, 0, 0, 0.09);
}

.user-avatar-btn :deep(.round-avatar) {
    width: 100%;
    height: 100%;
}

.user-icon {
    color: var(--gray);
    opacity: 0.95;
    display: flex;
}

.user-dropdown {
    position: absolute;
    top: calc(100% + 0.35rem);
    left: 0;
    min-width: 10rem;
    padding: 0.35rem 0;
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.08);
    border-radius: 10px;
    box-shadow: 0 8px 28px rgba(0, 0, 0, 0.12);
    z-index: 50;
}

.user-dropdown-item {
    display: block;
    text-decoration: none;
    box-sizing: border-box;
    width: 100%;
    padding: 0.55rem 1rem;
    font-size: 0.875rem;
    font-weight: 400;
    font-family: inherit;
    color: var(--dark);
    text-align: left;
    border: none;
    background: none;
    cursor: pointer;
    transition: background 0.12s;
}

.user-dropdown-item:hover {
    background: rgba(0, 0, 0, 0.05);
}

.user-name {
    font-size: 0.875rem;
    font-weight: 300;
    color: var(--dark);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.user-role {
    grid-column: 2;
    font-size: 0.75rem;
    font-weight: 200;
    color: var(--gray);
    white-space: nowrap;
    overflow: hidden;
    text-overflow: ellipsis;
}

.logo {
    justify-self: center;
    display: flex;
    align-items: center;
    gap: 0.5rem;
}

.logo-symbol {
    color: var(--dark);
    font-size: 1.25rem;
    font-weight: 200;
}

.brand-block {
    display: flex;
    flex-direction: column;
    align-items: flex-start;
    gap: 0.1rem;
}

.brand {
    font-size: 1.25rem;
    font-weight: 300;
    margin: 0;
    color: var(--dark);
}

.brand-accent {
    color: var(--gray);
    font-weight: 200;
}

.header-controls {
    justify-self: end;
    display: flex;
    align-items: center;
    gap: 1rem;
}

.sync {
    font-size: 0.8125rem;
    font-weight: 200;
    color: var(--gray);
}

.sync--active {
    color: var(--dark);
}

.sync--error {
    color: #e85c4a;
}
</style>
