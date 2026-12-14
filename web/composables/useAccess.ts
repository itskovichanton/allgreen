const permissions = ref<string[]>([])
const loaded = ref(false)
const accountId = ref<number | null>(null)
const hasAvatar = ref(false)
const avatarRevision = ref(0)

const EVERY_UI_PERMISSION = [
    'service_actions',
    'user_read',
    'user_cu',
    'user_delete',
    'read_health',
    'links_health',
    'edit_link_nodes',
    'service_edit',
    'edit_service_teams',
    'avatar_set_others',
    'machine_operator',
    'take_machine_duty',
    'assign_machine_duty',
    'take_service_duty',
    'assign_service_duty',
]

export function useAccess() {
    const { fetchAdmin } = useAdminApi()
    const { isAuthenticated } = useAuth()
    const { applyFromMe: applyTimezone } = useTimezone()

    function can(name: string) {
        return permissions.value.includes(name)
    }

    const canSettings = computed(() => can('user_read') || can('user_cu') || can('user_delete'))

    async function load() {
        if (!isAuthenticated.value) {
            permissions.value = []
            accountId.value = null
            hasAvatar.value = false
            loaded.value = false
            applyTimezone(null)
            return
        }
        try {
            const response = await fetchAdmin('/user/me')
            const json = await response.json().catch(() => ({}))
            if (response.status === 404) {
                permissions.value = [...EVERY_UI_PERMISSION]
                accountId.value = null
                hasAvatar.value = false
                applyTimezone(null)
            } else {
                const names = json?.result?.permissions
                permissions.value = Array.isArray(names) ? names : []
                const id = json?.result?.id
                accountId.value = typeof id === 'number' ? id : null
                hasAvatar.value = json?.result?.has_avatar === true
                applyTimezone(json?.result?.timezone)
            }
        } catch {
            permissions.value = []
        }
        loaded.value = true
    }

    function noteAvatar(has: boolean) {
        hasAvatar.value = has
        avatarRevision.value += 1
    }

    return { permissions, loaded, accountId, hasAvatar, avatarRevision, can, canSettings, load, noteAvatar }
}
