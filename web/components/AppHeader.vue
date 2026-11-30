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
const { can, canSettings } = useAccess()
const route = useRoute()
const infoSectionActive = computed(() => route.path === '/service-info' || route.path.startsWith('/service-info/'))

const userMenuOpen = ref(false)
const userMenuWrapRef = ref<HTMLElement | null>(null)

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

function onDocClick(e: MouseEvent) {
    const el = userMenuWrapRef.value
    if (!el || !userMenuOpen.value) return
    if (!el.contains(e.target as Node)) closeUserMenu()
}

onMounted(() => {
    document.addEventListener('click', onDocClick)
})
onUnmounted(() => {
    document.removeEventListener('click', onDocClick)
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
                            <span class="user-icon" aria-hidden="true">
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
                            v-if="canSettings"
                            to="/settings"
                            class="user-dropdown-item"
                            @click="closeUserMenu"
                        >
                            Settings
                        </NuxtLink>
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
                    <p class="brand-tagline">Minimalistic PaaS for observable software</p>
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
            <nav class="app-nav" aria-label="Sections">
                <NuxtLink v-if="can('read_health')" to="/" class="app-nav-link">Service health</NuxtLink>
                <NuxtLink to="/service-info" class="app-nav-link" :class="{ 'app-nav-link--current': infoSectionActive }">Service info</NuxtLink>
                <NuxtLink v-if="can('links_health')" to="/links" class="app-nav-link">Links</NuxtLink>
            </nav>
        </div>
    </header>
</template>

<style scoped>
.header {
    padding: 1.5rem 2rem;
}

.header-inner {
    max-width: 720px;
    margin: 0 auto;
    display: grid;
    grid-template-columns: 1fr auto 1fr;
    align-items: center;
}

.app-nav {
    grid-column: 1 / -1;
    display: flex;
    justify-content: center;
    gap: 1.5rem;
    margin-top: 0.85rem;
}

.app-nav-link {
    font-size: 0.8125rem;
    font-weight: 300;
    color: var(--gray);
    text-decoration: none;
    padding-bottom: 0.2rem;
    border-bottom: 1px solid transparent;
}

.app-nav-link.router-link-exact-active,
.app-nav-link--current {
    color: var(--dark);
    border-bottom-color: var(--dark);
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

.brand-tagline {
    margin: 0;
    max-width: 16rem;
    font-size: 0.7rem;
    font-weight: 300;
    line-height: 1.3;
    color: var(--gray);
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
