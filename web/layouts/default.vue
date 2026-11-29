<script setup lang="ts">
const route = useRoute()
const { isAuthenticated, login: authLogin, userInfo, authReady } = useAuth()
const headerChrome = useHeaderChrome()
const { startProjectsWatch, stopProjectsWatch } = useProjects()

const serviceInfoPage = computed(() => route.path === '/service-info' || route.path.startsWith('/service-info/'))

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
        loginError.value = result.error ?? 'Ошибка входа'
    }
}
</script>

<template>
    <div class="portal">
        <ClientOnly>
            <template v-if="!authReady">
                <div class="auth-loading">Загрузка...</div>
            </template>
            <template v-else-if="isAuthenticated">
                <AppHeader
                    :show-status="headerChrome.showStatus"
                    :is-loading="headerChrome.isLoading"
                    :has-load-error="headerChrome.hasLoadError"
                    :status-text="headerChrome.statusText"
                    :user-name="headerUserName"
                    :user-role="headerUserRole"
                />
                <slot />
            </template>
            <LoginModal
                v-else
                :error="loginError"
                @submit="onLoginSubmit"
            />
            <template #fallback>
                <div class="auth-loading">Загрузка...</div>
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
