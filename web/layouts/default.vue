<script setup lang="ts">
const route = useRoute()
const { isAuthenticated, login: authLogin, userInfo, authReady } = useAuth()
const { load: loadAccess, can, loaded: accessLoaded } = useAccess()
const headerChrome = useHeaderChrome()
const { startProjectsWatch, stopProjectsWatch } = useProjects()

const serviceInfoPage = computed(() => route.path === '/service-info' || route.path.startsWith('/service-info/'))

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
    [isAuthenticated, serviceInfoPage],
    ([authenticated, onServiceInfo]) => {
        if (authenticated && !onServiceInfo) startProjectsWatch()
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
                    <footer class="site-footer">
                        <p>
                            <span>Allgreen is an open-source project by</span>
                            <a href="https://github.com/itskovichanton/" target="_blank" rel="noopener noreferrer">Anton Itskovich</a>
                            <span aria-hidden="true">·</span>
                            <a href="https://github.com/itskovichanton/allgreen" target="_blank" rel="noopener noreferrer">GitHub</a>
                            <span aria-hidden="true">·</span>
                            <a href="#" target="_blank" rel="noopener noreferrer">Donate</a>
                        </p>
                    </footer>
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
    min-height: 100vh;
    display: flex;
    flex-direction: column;
}

.app-main {
    flex: 1;
}

.site-footer {
    padding: 1.5rem 1.25rem 1.75rem;
    font-size: 0.8125rem;
    font-weight: 300;
    line-height: 1.45;
    text-align: center;
    color: var(--gray);
}

.site-footer p {
    margin: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-wrap: wrap;
    gap: 0.35rem;
}

.site-footer a {
    color: var(--dark);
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
