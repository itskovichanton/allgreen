import { TIMEZONE_OPTIONS, browserTimezone } from '~/utils/timezones'

const preference = ref<string | null>(null)
const loaded = ref(false)

export function useTimezone() {
    const { fetchAdmin } = useAdminApi()
    const { isAuthenticated } = useAuth()

    const resolved = computed(() => preference.value || browserTimezone())

    function applyFromMe(value: unknown) {
        if (typeof value === 'string' && value.trim()) {
            preference.value = value.trim()
        } else {
            preference.value = null
        }
        loaded.value = true
    }

    async function load() {
        if (!isAuthenticated.value) {
            preference.value = null
            loaded.value = false
            return
        }
        try {
            const response = await fetchAdmin('/user/me')
            const json = await response.json().catch(() => ({}))
            applyFromMe(json?.result?.timezone)
        } catch {
            preference.value = null
            loaded.value = true
        }
    }

    async function save(timezone: string | null) {
        const body = { timezone: timezone || '' }
        const response = await fetchAdmin('/user/me/timezone', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(body),
        })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) {
            throw new Error(json?.error?.message || 'Could not save the timezone')
        }
        applyFromMe(json?.result?.timezone)
        return preference.value
    }

    return {
        preference,
        resolved,
        loaded,
        options: TIMEZONE_OPTIONS,
        browserTimezone,
        applyFromMe,
        load,
        save,
    }
}
