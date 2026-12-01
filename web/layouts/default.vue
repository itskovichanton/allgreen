<script setup lang="ts">
const route = useRoute()
const { isAuthenticated, login: authLogin, userInfo, authReady } = useAuth()
const { load: loadAccess, can, loaded: accessLoaded } = useAccess()
const headerChrome = useHeaderChrome()
const { topDecor, bottomDecor } = useAppearance()
const { startProjectsWatch, stopProjectsWatch } = useProjects()

const serviceInfoPage = computed(() => route.path === '/service-info' || route.path.startsWith('/service-info/'))
const machinesPage = computed(() => route.path === '/machines' || route.path.startsWith('/machines/'))
const settingsPage = computed(() => route.path === '/settings' || route.path.startsWith('/settings/'))

watch(isAuthenticated, (authenticated) => {
    if (authenticated) loadAccess()
}, { immediate: true })

watch(
    [accessLoaded, () => route.path, isAuthenticated],
    () => {
        if (!isAuthenticated.value || !accessLoaded.value) return
        if (route.path === '/' && !can('read_health')) navigateTo('/service-info')
        if (route.path.startsWith('/links') && !can('links_health')) navigateTo('/service-info')
    },
    { immediate: true },
)

watch(
    [isAuthenticated, serviceInfoPage, machinesPage, settingsPage],
    ([authenticated, onServiceInfo, onMachines, onSettings]) => {
        if (authenticated && !onServiceInfo && !onMachines && !onSettings) startProjectsWatch()
        else stopProjectsWatch()
    },
    { immediate: true },
)

const loginError = ref('')

const headerUserName = computed(() => {
    const u = userInfo.value
    if (!u) return ''
    return u.name?.trim() ? u.name.trim() : u.username
})

const headerUserRole = computed(() => userInfo.value?.role?.trim() ?? '')

async function onLoginSubmit(payload: { username: string; password: string }) {
    loginError.value = ''
    const result = await authLogin(payload.username, payload.password)
    if (!result.success) {
        loginError.value = result.error ?? 'Sign-in failed'
    }
}
</script>

<template>
    <div class="portal">
        <ClientOnly>
            <template v-if="!authReady">
                <div class="auth-loading">Loading...</div>
            </template>
            <template v-else-if="isAuthenticated">
                <div class="app-shell">
                    <div v-if="topDecor" class="shell-decor" aria-hidden="true">
                        <svg class="shell-gear" viewBox="0 0 200 200">
                            <path fill="#9ed492" fill-rule="evenodd" d="M166.2,84.47 L190.87,85.61 L191.98,98.07 L167.91,103.56 L165.1,119.65 L185.89,132.97 L180.62,144.32 L157.03,137.04 L146.55,149.57 L157.9,171.5 L147.66,178.69 L130.87,160.59 L115.53,166.2 L114.39,190.87 L101.93,191.98 L96.44,167.91 L80.35,165.1 L67.03,185.89 L55.68,180.62 L62.96,157.03 L50.43,146.55 L28.5,157.9 L21.31,147.66 L39.41,130.87 L33.8,115.53 L9.13,114.39 L8.02,101.93 L32.09,96.44 L34.9,80.35 L14.11,67.03 L19.38,55.68 L42.97,62.96 L53.45,50.43 L42.1,28.5 L52.34,21.31 L69.13,39.41 L84.47,33.8 L85.61,9.13 L98.07,8.02 L103.56,32.09 L119.65,34.9 L132.97,14.11 L144.32,19.38 L137.04,42.97 L149.57,53.45 L171.5,42.1 L178.69,52.34 L160.59,69.13 Z M100,78 a22,22 0 1,0 0.1,0 Z M100,64 a7,7 0 1,0 0.1,0 Z M131.18,82 a7,7 0 1,0 0.1,0 Z M131.18,118 a7,7 0 1,0 0.1,0 Z M100,136 a7,7 0 1,0 0.1,0 Z M68.82,118 a7,7 0 1,0 0.1,0 Z M68.82,82 a7,7 0 1,0 0.1,0 Z" />
                        </svg>
                    </div>
                    <div v-if="bottomDecor" class="shell-ground" aria-hidden="true">
                        <svg class="shell-waves" viewBox="0 0 1440 180" preserveAspectRatio="none">
                            <path fill="#e7f7e4" d="M0 90c180 50 320-20 520 10s280 70 460 30 280-80 460-20v70H0z" />
                            <path fill="#f4fbf3" d="M0 120c220 40 360-30 560 0s300 60 480 20 240-50 400-10v50H0z" />
                        </svg>
                        <svg class="shell-leaf" viewBox="0 0 80 120">
                            <path fill="#c6ecc0" d="M48 112c-2-34 8-62 28-90-22 8-40 32-42 66-8 6-16 8-24 8 14 8 26 12 38 16z" />
                            <path fill="#d9f5d2" d="M58 108c6-28 22-52 18-84-20 22-28 50-26 82 4 2 6 2 8 2z" />
                        </svg>
                    </div>
                    <AppHeader
                        :show-status="headerChrome.showStatus"
                        :is-loading="headerChrome.isLoading"
                        :has-load-error="headerChrome.hasLoadError"
                        :status-text="headerChrome.statusText"
                        :user-name="headerUserName"
                        :user-role="headerUserRole"
                    />
                    <main class="app-main">
                        <slot />
                    </main>
                </div>
            </template>
            <LoginModal
                v-else
                :error="loginError"
                @submit="onLoginSubmit"
            />
            <template #fallback>
                <div class="auth-loading">Loading...</div>
            </template>
        </ClientOnly>
    </div>
</template>

<style scoped>
.portal {
    --dark: #1a1a1c;
    --gray: #6b6b70;
    --light: #e8e8ea;
    min-height: 100vh;
    font-family: 'Sora', -apple-system, BlinkMacSystemFont, sans-serif;
    font-weight: 200;
    color: var(--dark);
    background: #fff;
}

.app-shell {
    position: relative;
    isolation: isolate;
    min-height: 100vh;
    display: flex;
    flex-direction: column;
}

.shell-decor {
    position: absolute;
    inset: 0 0 auto 0;
    height: 22rem;
    overflow: hidden;
    pointer-events: none;
    z-index: 0;
}

.shell-gear {
    position: absolute;
    left: -15rem;
    top: -15rem;
    width: min(34rem, 62vw);
    height: auto;
    opacity: 0.22;
}

.shell-ground {
    position: fixed;
    left: 0;
    right: 0;
    bottom: 0;
    height: 9rem;
    pointer-events: none;
    z-index: 0;
}

.shell-waves {
    display: block;
    width: 100%;
    height: 100%;
}

.shell-leaf {
    position: absolute;
    right: 4vw;
    bottom: 1.25rem;
    width: 4.5rem;
    height: auto;
}

.app-shell > :deep(header),
.app-main {
    position: relative;
}

.app-shell > :deep(header) {
    z-index: 2;
}

.app-main {
    z-index: 1;
}

.app-main {
    flex: 1;
    padding-bottom: 6rem;
}

.auth-loading {
    min-height: 100vh;
    display: flex;
    align-items: center;
    justify-content: center;
    font-size: 0.9375rem;
    font-weight: 300;
    color: var(--gray);
}
</style>
