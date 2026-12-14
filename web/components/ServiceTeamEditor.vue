<script setup lang="ts">
type ServiceRole = { service_id: number | null; user_role: string }
type MachineRole = { ip: string; user_role: string }
type UserCard = {
    id: number
    username: string
    name: string
    email: string
    role: string
    telegram_username: string
    permissions: string[]
    service_roles: ServiceRole[]
    machine_roles: MachineRole[]
    has_avatar: boolean
}

const props = defineProps<{
    serviceId: number
}>()

const emit = defineEmits<{
    changed: []
}>()

const { fetchAdmin } = useAdminApi()
const { can } = useAccess()

const users = ref<UserCard[]>([])
const loading = ref(false)
const errorText = ref('')
const busy = ref('')
const addUserId = ref('')
const addRole = ref('user')
const creating = ref(false)
const newUsername = ref('')
const newName = ref('')
const newEmail = ref('')
const newTelegram = ref('')
const newRole = ref('user')
const editingId = ref<number | null>(null)
const editName = ref('')
const editEmail = ref('')
const editTelegram = ref('')
const editRole = ref('')

const members = computed(() => users.value.filter((user) => roleOf(user)))
const selectedOnTeam = computed(() => {
    const user = users.value.find((item) => String(item.id) === addUserId.value)
    return Boolean(user && roleOf(user))
})

function sameService(serviceId: number | null): boolean {
    return Number(serviceId) === Number(props.serviceId)
}

function roleOf(user: UserCard): string {
    const found = user.service_roles.find((item) => sameService(item.service_id))
    return found?.user_role?.trim() ?? ''
}

function withRole(user: UserCard, role: string): ServiceRole[] {
    const rest = user.service_roles.filter((item) => !sameService(item.service_id))
    const next = role.trim()
    if (!next) return rest
    return [...rest, { service_id: props.serviceId, user_role: next }]
}

function asCard(raw: unknown): UserCard | null {
    if (!raw || typeof raw !== 'object') return null
    const row = raw as Record<string, unknown>
    const id = typeof row.id === 'number' ? row.id : Number(row.id)
    if (!Number.isFinite(id)) return null
    const serviceRoles = Array.isArray(row.service_roles) ? row.service_roles : []
    const machineRoles = Array.isArray(row.machine_roles) ? row.machine_roles : []
    return {
        id,
        username: typeof row.username === 'string' ? row.username : '',
        name: typeof row.name === 'string' ? row.name : '',
        email: typeof row.email === 'string' ? row.email : '',
        role: typeof row.role === 'string' ? row.role : 'user',
        telegram_username: typeof row.telegram_username === 'string' ? row.telegram_username : '',
        permissions: Array.isArray(row.permissions) ? row.permissions.filter((item) => typeof item === 'string') : [],
        has_avatar: row.has_avatar === true,
        service_roles: serviceRoles.map((item) => {
            const role = item && typeof item === 'object' ? item as Record<string, unknown> : {}
            const serviceId = typeof role.service_id === 'number' ? role.service_id : Number(role.service_id)
            return {
                service_id: Number.isFinite(serviceId) ? serviceId : null,
                user_role: typeof role.user_role === 'string' ? role.user_role : '',
            }
        }),
        machine_roles: machineRoles.map((item) => {
            const role = item && typeof item === 'object' ? item as Record<string, unknown> : {}
            return {
                ip: typeof role.ip === 'string' ? role.ip : '',
                user_role: typeof role.user_role === 'string' ? role.user_role : '',
            }
        }),
    }
}

function payload(user: UserCard, roles: ServiceRole[]) {
    return {
        id: user.id,
        username: user.username,
        name: user.name,
        email: user.email,
        telegram_username: user.telegram_username,
        role: user.role || 'user',
        permissions: user.permissions,
        service_roles: roles.filter((item) => item.service_id && item.user_role.trim()),
        machine_roles: user.machine_roles.filter((item) => item.ip.trim() && item.user_role.trim()),
    }
}

async function readJson(response: Response): Promise<Record<string, any>> {
    const json = await response.json().catch(() => ({}))
    if (!response.ok || json?.error) throw new Error(json?.error?.message || `Error ${response.status}`)
    return json
}

async function loadUsers() {
    loading.value = true
    errorText.value = ''
    try {
        const response = await fetchAdmin('/user/search', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: '{}',
        })
        const json = await readJson(response)
        const rows = Array.isArray(json?.result) ? json.result : []
        users.value = rows.map(asCard).filter((item): item is UserCard => item !== null)
    } catch (err) {
        errorText.value = err instanceof Error ? err.message : 'Could not load users'
    } finally {
        loading.value = false
    }
}

async function saveUser(user: UserCard, roles: ServiceRole[], key: string) {
    if (busy.value) return
    busy.value = key
    errorText.value = ''
    try {
        const response = await fetchAdmin('/user/update', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload(user, roles)),
        })
        await readJson(response)
        editingId.value = null
        await loadUsers()
        emit('changed')
    } catch (err) {
        errorText.value = err instanceof Error ? err.message : 'Could not save the user'
    } finally {
        busy.value = ''
    }
}

function startEdit(user: UserCard) {
    editingId.value = user.id
    editName.value = user.name || ''
    editEmail.value = user.email || ''
    editTelegram.value = user.telegram_username || ''
    editRole.value = roleOf(user)
}

function saveEdit(user: UserCard) {
    const next = {
        ...user,
        name: editName.value.trim() || user.username,
        email: editEmail.value.trim(),
        telegram_username: editTelegram.value.trim().replace(/^@+/, ''),
    }
    return saveUser(next, withRole(next, editRole.value), `edit-${user.id}`)
}

function addExisting() {
    const user = users.value.find((item) => String(item.id) === addUserId.value)
    if (!user) {
        errorText.value = 'Choose a user'
        return
    }
    return saveUser(user, withRole(user, addRole.value || 'user'), 'add')
}

async function createUser() {
    if (busy.value) return
    busy.value = 'create'
    errorText.value = ''
    try {
        const response = await fetchAdmin('/user/create', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                username: newUsername.value.trim(),
                name: newName.value.trim(),
                email: newEmail.value.trim(),
                telegram_username: newTelegram.value.trim(),
                role: 'user',
                permissions: [],
                service_roles: [{ service_id: props.serviceId, user_role: newRole.value.trim() || 'user' }],
                machine_roles: [],
            }),
        })
        await readJson(response)
        creating.value = false
        newUsername.value = ''
        newName.value = ''
        newEmail.value = ''
        newTelegram.value = ''
        newRole.value = 'user'
        await loadUsers()
        emit('changed')
    } catch (err) {
        errorText.value = err instanceof Error ? err.message : 'Could not create the user'
    } finally {
        busy.value = ''
    }
}

async function deleteUser(user: UserCard) {
    if (busy.value || user.username === 'admin') return
    busy.value = `delete-${user.id}`
    errorText.value = ''
    try {
        const response = await fetchAdmin('/user/delete', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id: user.id }),
        })
        await readJson(response)
        await loadUsers()
        emit('changed')
    } catch (err) {
        errorText.value = err instanceof Error ? err.message : 'Could not delete the user'
    } finally {
        busy.value = ''
    }
}

onMounted(loadUsers)
</script>

<template>
    <p v-if="errorText" class="team-error">{{ errorText }}</p>
    <p v-if="loading && !users.length" class="team-empty">Loading...</p>
    <p v-else-if="!members.length" class="team-empty">no members</p>

    <article v-for="user in members" :key="user.id" class="member">
        <div class="member-head">
            <UserAvatar :user-id="user.id" :has-avatar="user.has_avatar" />
            <div>
                <p class="member-name">
                    <span>{{ user.name || user.username }}</span>
                </p>
                <p class="member-line member-line--tight">{{ user.username }}</p>
            </div>
        </div>
        <template v-if="editingId === user.id">
            <label class="team-field">
                <span>Name</span>
                <input v-model="editName" type="text">
            </label>
            <label class="team-field">
                <span>Email</span>
                <input v-model="editEmail" type="email">
            </label>
            <label class="team-field">
                <span>Telegram</span>
                <input v-model="editTelegram" type="text">
            </label>
            <label class="team-field">
                <span>Role on this service</span>
                <input v-model="editRole" type="text">
            </label>
            <div class="team-actions">
                <button type="button" class="team-btn" :disabled="!!busy" @click="saveEdit(user)">
                    <MetaIcon name="check" />
                    save
                </button>
                <button type="button" class="team-btn team-btn--quiet" :disabled="!!busy" @click="editingId = null">
                    <MetaIcon name="x" />
                    cancel
                </button>
            </div>
        </template>
        <template v-else>
            <p v-if="user.email" class="member-line">
                <MetaIcon name="mail" />
                <span>{{ user.email }}</span>
            </p>
            <p v-if="user.telegram_username" class="member-line">
                <MetaIcon name="telegram" />
                <span>@{{ user.telegram_username }}</span>
            </p>
            <label class="team-field">
                <span>Role on this service</span>
                <input :value="roleOf(user)" type="text" @change="saveUser(user, withRole(user, ($event.target as HTMLInputElement).value), `role-${user.id}`)">
            </label>
            <div class="team-actions">
                <button type="button" class="team-btn" :disabled="!!busy" @click="startEdit(user)">
                    <MetaIcon name="pencil" />
                    edit
                </button>
                <button type="button" class="team-btn" :disabled="!!busy" @click="saveUser(user, withRole(user, ''), `remove-${user.id}`)">
                    <MetaIcon name="user-minus" />
                    remove
                </button>
                <button
                    v-if="(can('edit_service_teams') || can('user_delete')) && user.username !== 'admin'"
                    type="button"
                    class="team-btn team-btn--danger"
                    :disabled="!!busy"
                    @click="deleteUser(user)"
                >
                    <MetaIcon name="trash" />
                    delete
                </button>
            </div>
        </template>
    </article>

    <h3 class="team-sub">Add</h3>
    <label class="team-field">
        <span>Existing user</span>
        <select v-model="addUserId">
            <option value="">{{ users.length ? 'Choose' : 'No users' }}</option>
            <option v-for="user in users" :key="user.id" :value="String(user.id)">
                {{ user.name || user.username }} ({{ user.username }}){{ roleOf(user) ? ` — ${roleOf(user)}` : '' }}
            </option>
        </select>
    </label>
    <p v-if="!loading && !users.length" class="team-empty">No users in the directory.</p>
    <label class="team-field">
        <span>Role on this service</span>
        <input v-model="addRole" type="text">
    </label>
    <button type="button" class="team-btn" :disabled="!!busy || !addUserId" @click="addExisting">
        <MetaIcon :name="selectedOnTeam ? 'check' : 'user-plus'" />
        {{ selectedOnTeam ? 'update role' : 'add to team' }}
    </button>

    <button type="button" class="team-btn team-btn--quiet team-new" @click="creating = !creating">
        <MetaIcon :name="creating ? 'x' : 'user-plus'" />
        {{ creating ? 'close new user' : 'new user' }}
    </button>
    <template v-if="creating">
        <label class="team-field">
            <span>Username</span>
            <input v-model="newUsername" type="text">
        </label>
        <label class="team-field">
            <span>Name</span>
            <input v-model="newName" type="text">
        </label>
        <label class="team-field">
            <span>Email</span>
            <input v-model="newEmail" type="email">
        </label>
        <label class="team-field">
            <span>Telegram</span>
            <input v-model="newTelegram" type="text">
        </label>
        <label class="team-field">
            <span>Role on this service</span>
            <input v-model="newRole" type="text">
        </label>
        <button type="button" class="team-btn" :disabled="!!busy" @click="createUser">
            <MetaIcon name="check" />
            create
        </button>
    </template>
</template>

<style scoped>
.team-error {
    margin: 0.55rem 0 0;
    font-size: 0.75rem;
    font-weight: 300;
    color: #e85c4a;
}

.team-empty {
    margin: 0.7rem 0 0;
    font-size: 0.8125rem;
    font-weight: 200;
    color: var(--gray);
}

.member {
    margin-top: 0.75rem;
    padding: 0.85rem 0.9rem;
    border: 1px solid rgba(0, 0, 0, 0.14);
    border-radius: 12px;
    background: #fff;
}

.member-head {
    display: flex;
    align-items: center;
    gap: 0.65rem;
}

.member-name {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    margin: 0;
    font-size: 0.9rem;
    font-weight: 400;
    color: var(--dark);
}

.member-line--tight {
    margin-top: 0.1rem;
}

.member-line {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    margin: 0.3rem 0 0;
    font-size: 0.75rem;
    font-weight: 200;
    color: var(--gray);
    overflow-wrap: anywhere;
}

.team-sub {
    margin: 1rem 0 0;
    font-size: 0.85rem;
    font-weight: 400;
}

.team-field {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    margin-top: 0.55rem;
    font-size: 0.7rem;
    font-weight: 300;
    color: var(--gray);
}

.team-field input,
.team-field select {
    width: 100%;
    box-sizing: border-box;
    padding: 0.35rem 0.5rem;
    font-family: inherit;
    font-size: 0.8125rem;
    font-weight: 300;
    color: var(--dark);
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.16);
    border-radius: 8px;
}

.team-actions {
    display: flex;
    flex-wrap: wrap;
    gap: 0.35rem;
    margin-top: 0.55rem;
}

.team-btn {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    margin-top: 0.55rem;
    padding: 0.3rem 0.55rem;
    font-family: inherit;
    font-size: 0.75rem;
    font-weight: 300;
    color: var(--dark);
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.16);
    border-radius: 8px;
    cursor: pointer;
}

.team-actions .team-btn {
    margin-top: 0;
}

.team-btn:disabled {
    opacity: 0.55;
    cursor: default;
}

.team-btn--quiet {
    color: var(--gray);
}

.team-btn--danger {
    color: #e85c4a;
}

.team-new {
    display: inline-flex;
    margin-left: 0.35rem;
}
</style>
