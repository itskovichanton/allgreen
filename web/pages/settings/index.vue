<script setup lang="ts">
useHead({ title: 'Settings' })

type ServiceRole = { service_id: number | null; user_role: string }
type MachineRole = { ip: string; user_role: string }
type UserCard = {
    id: number
    username: string
    name: string
    email: string
    role: string
    telegram_username: string
    verified: boolean
    permissions: string[]
    service_roles: ServiceRole[]
    machine_roles: MachineRole[]
}

const PERMISSIONS: { name: string; label: string }[] = [
    { name: 'service_actions', label: 'Start, stop, and restart services' },
    { name: 'user_read', label: 'See the user list' },
    { name: 'user_cu', label: 'Add and edit users' },
    { name: 'user_delete', label: 'Delete users' },
    { name: 'read_health', label: 'Open Service health' },
    { name: 'links_health', label: 'Open Links' },
]

const { fetchAdmin } = useAdminApi()
const { can } = useAccess()

const users = ref<UserCard[]>([])
const services = ref<{ id: number; name: string; title: string }[]>([])
const loading = ref(true)
const saving = ref(false)
const errorText = ref('')
const editing = ref(false)
const userId = ref<number | null>(null)
const username = ref('')
const name = ref('')
const email = ref('')
const telegram = ref('')
const role = ref('user')
const selectedPermissions = ref<string[]>([])
const serviceRoles = ref<ServiceRole[]>([])
const machineRoles = ref<MachineRole[]>([])

function blank() {
    editing.value = true
    userId.value = null
    username.value = ''
    name.value = ''
    email.value = ''
    telegram.value = ''
    role.value = 'user'
    selectedPermissions.value = []
    serviceRoles.value = []
    machineRoles.value = []
    errorText.value = ''
}

function edit(user: UserCard) {
    editing.value = true
    userId.value = user.id
    username.value = user.username
    name.value = user.name || ''
    email.value = user.email || ''
    telegram.value = user.telegram_username || ''
    role.value = user.role || 'user'
    selectedPermissions.value = user.permissions.filter((item) => PERMISSIONS.some((row) => row.name === item))
    serviceRoles.value = user.service_roles.map((item) => ({ ...item }))
    machineRoles.value = user.machine_roles.map((item) => ({ ...item }))
    errorText.value = ''
}

function payload() {
    return {
        id: userId.value,
        username: username.value.trim(),
        name: name.value.trim(),
        email: email.value.trim(),
        telegram_username: telegram.value.trim(),
        role: role.value.trim() || 'user',
        permissions: selectedPermissions.value,
        service_roles: serviceRoles.value.filter((item) => item.service_id && item.user_role.trim()),
        machine_roles: machineRoles.value.filter((item) => item.ip.trim() && item.user_role.trim()),
    }
}

async function reload() {
    loading.value = true
    errorText.value = ''
    try {
        const [listResponse, catalogResponse] = await Promise.all([
            fetchAdmin('/user/search', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' }),
            fetchAdmin('/user/catalog'),
        ])
        const listJson = await listResponse.json().catch(() => ({}))
        const catalogJson = await catalogResponse.json().catch(() => ({}))
        if (!listResponse.ok) throw new Error(listJson?.error?.message || 'Could not load users')
        users.value = Array.isArray(listJson?.result) ? listJson.result : []
        services.value = Array.isArray(catalogJson?.result?.services) ? catalogJson.result.services : []
    } catch (err) {
        errorText.value = err instanceof Error ? err.message : 'Could not load users'
    } finally {
        loading.value = false
    }
}

async function save() {
    saving.value = true
    errorText.value = ''
    try {
        const path = userId.value ? '/user/update' : '/user/create'
        const response = await fetchAdmin(path, {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(payload()),
        })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) throw new Error(json?.error?.message || 'Could not save the user')
        editing.value = false
        await reload()
    } catch (err) {
        errorText.value = err instanceof Error ? err.message : 'Could not save the user'
    } finally {
        saving.value = false
    }
}

async function remove(user: UserCard) {
    if (!confirm(`Delete ${user.username}?`)) return
    const response = await fetchAdmin('/user/delete', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ id: user.id }),
    })
    const json = await response.json().catch(() => ({}))
    if (!response.ok || json?.error) {
        errorText.value = json?.error?.message || 'Could not delete the user'
        return
    }
    if (userId.value === user.id) editing.value = false
    await reload()
}

function togglePermission(name: string, checked: boolean) {
    if (checked) selectedPermissions.value = [...new Set([...selectedPermissions.value, name])]
    else selectedPermissions.value = selectedPermissions.value.filter((item) => item !== name)
}

onMounted(reload)
</script>

<template>
    <section class="settings">
        <header class="settings-head">
            <h1>Settings</h1>
            <p>People sign in with a PIN. Email and Telegram are required. The bot sends the PIN after the person writes to it.</p>
        </header>

        <p v-if="errorText" class="settings-error">{{ errorText }}</p>
        <p v-if="loading" class="settings-note">Loading users...</p>

        <div v-else class="settings-grid">
            <div class="settings-list">
                <div class="settings-list-head">
                    <h2>Users</h2>
                    <button v-if="can('user_cu')" type="button" class="settings-button" @click="blank">New user</button>
                </div>
                <button
                    v-for="user in users"
                    :key="user.id"
                    type="button"
                    class="user-row"
                    :class="{ 'user-row--current': userId === user.id }"
                    @click="edit(user)"
                >
                    <strong>{{ user.username }}</strong>
                    <span>{{ user.telegram_username || 'no telegram' }}</span>
                    <span>{{ user.verified ? 'verified' : 'waiting for Telegram' }}</span>
                </button>
                <p v-if="users.length === 0" class="settings-note">No users yet.</p>
            </div>

            <form v-if="editing" class="settings-form" @submit.prevent="save">
                <h2>{{ userId ? username : 'New user' }}</h2>
                <label>
                    Username
                    <input v-model="username" :disabled="!!userId" required autocomplete="off" />
                </label>
                <label>
                    Name
                    <input v-model="name" autocomplete="off" />
                </label>
                <label>
                    Email
                    <input v-model="email" type="email" required autocomplete="off" />
                </label>
                <label>
                    Telegram username
                    <input v-model="telegram" required placeholder="name" autocomplete="off" />
                </label>
                <label>
                    Role
                    <input v-model="role" autocomplete="off" />
                </label>

                <fieldset>
                    <legend>Permissions</legend>
                    <label v-for="item in PERMISSIONS" :key="item.name" class="check">
                        <input
                            type="checkbox"
                            :checked="selectedPermissions.includes(item.name)"
                            @change="togglePermission(item.name, ($event.target as HTMLInputElement).checked)"
                        />
                        <span>{{ item.label }}</span>
                    </label>
                </fieldset>

                <fieldset>
                    <legend>Service roles</legend>
                    <div v-for="(item, index) in serviceRoles" :key="index" class="role-row">
                        <select v-model="item.service_id">
                            <option :value="null">Service</option>
                            <option v-for="service in services" :key="service.id" :value="service.id">
                                {{ service.title || service.name }}
                            </option>
                        </select>
                        <input v-model="item.user_role" placeholder="role" />
                        <button type="button" @click="serviceRoles.splice(index, 1)">Remove</button>
                    </div>
                    <button type="button" @click="serviceRoles.push({ service_id: null, user_role: '' })">Add service role</button>
                </fieldset>

                <fieldset>
                    <legend>Machine roles</legend>
                    <div v-for="(item, index) in machineRoles" :key="index" class="role-row">
                        <input v-model="item.ip" placeholder="machine ip" />
                        <input v-model="item.user_role" placeholder="role" />
                        <button type="button" @click="machineRoles.splice(index, 1)">Remove</button>
                    </div>
                    <button type="button" @click="machineRoles.push({ ip: '', user_role: '' })">Add machine role</button>
                </fieldset>

                <div class="form-actions">
                    <button v-if="can('user_cu')" type="submit" class="settings-button" :disabled="saving">
                        {{ saving ? 'Saving...' : 'Save' }}
                    </button>
                    <button
                        v-if="userId && can('user_delete') && username !== 'admin'"
                        type="button"
                        class="settings-button settings-button--danger"
                        @click="remove(users.find((item) => item.id === userId)!)"
                    >
                        Delete
                    </button>
                    <button type="button" @click="editing = false">Close</button>
                </div>
            </form>
        </div>
    </section>
</template>

<style scoped>
.settings {
    min-height: calc(100vh - 8rem);
    padding: 1.5rem 2rem 3rem;
    background: #fff;
}

.settings-head h1 {
    margin: 0 0 0.35rem;
    font-size: 1.6rem;
    font-weight: 400;
}

.settings-head p,
.settings-note {
    margin: 0;
    color: #6b6b70;
    font-weight: 300;
}

.settings-error {
    color: #e85c4a;
}

.settings-grid {
    display: grid;
    grid-template-columns: minmax(16rem, 22rem) minmax(0, 1fr);
    gap: 1.5rem;
    margin-top: 1.5rem;
}

.settings-list,
.settings-form {
    border: 1px solid #e8e8ea;
    border-radius: 16px;
    padding: 1rem;
}

.settings-list-head,
.form-actions,
.role-row {
    display: flex;
    gap: 0.5rem;
    align-items: center;
}

.settings-list-head {
    justify-content: space-between;
    margin-bottom: 0.75rem;
}

.settings-list-head h2,
.settings-form h2 {
    margin: 0;
    font-size: 1rem;
    font-weight: 400;
}

.user-row {
    display: grid;
    grid-template-columns: 1fr auto;
    width: 100%;
    margin: 0 0 0.4rem;
    padding: 0.7rem 0.8rem;
    text-align: left;
    border: 1px solid #e8e8ea;
    border-radius: 12px;
    background: #fff;
    cursor: pointer;
}

.user-row span {
    color: #6b6b70;
    font-size: 0.8rem;
}

.user-row--current {
    border-color: #3d9a4a;
}

.settings-form {
    display: grid;
    gap: 0.75rem;
}

.settings-form label,
.check {
    display: grid;
    gap: 0.25rem;
    font-size: 0.85rem;
}

.settings-form input,
.settings-form select,
.settings-form button,
.settings-button {
    font: inherit;
}

.settings-form input,
.settings-form select {
    padding: 0.55rem 0.7rem;
    border: 1px solid #e8e8ea;
    border-radius: 10px;
}

fieldset {
    margin: 0;
    border: 1px solid #e8e8ea;
    border-radius: 12px;
}

.check {
    grid-template-columns: auto 1fr;
    align-items: center;
    margin: 0.35rem 0;
}

.role-row {
    margin-bottom: 0.4rem;
}

.role-row input,
.role-row select {
    flex: 1;
}

.settings-button {
    padding: 0.55rem 0.9rem;
    border: none;
    border-radius: 999px;
    background: #3d9a4a;
    color: #fff;
    cursor: pointer;
}

.settings-button--danger {
    background: #e85c4a;
}

@media (max-width: 800px) {
    .settings-grid {
        grid-template-columns: 1fr;
    }
}
</style>
