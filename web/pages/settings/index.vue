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
    timezone?: string | null
    verified: boolean
    permissions: string[]
    service_roles: ServiceRole[]
    machine_roles: MachineRole[]
    has_avatar?: boolean
}

const PERMISSIONS: { name: string; label: string }[] = [
    { name: 'service_actions', label: 'Start, stop, and restart services' },
    { name: 'user_read', label: 'See the user list' },
    { name: 'user_cu', label: 'Add and edit users' },
    { name: 'user_delete', label: 'Delete users' },
    { name: 'read_health', label: 'Open Health' },
    { name: 'links_health', label: 'Open Links' },
    { name: 'edit_link_nodes', label: 'Edit link cards' },
    { name: 'service_edit', label: 'Edit service pages' },
    { name: 'edit_service_teams', label: 'Edit service teams' },
    { name: 'avatar_set_others', label: 'Set avatars for other users' },
    { name: 'machine_operator', label: 'Reboot machines' },
    { name: 'take_machine_duty', label: 'Take machine duty' },
    { name: 'assign_machine_duty', label: 'Assign machine duty to others' },
    { name: 'take_service_duty', label: 'Take service duty' },
    { name: 'assign_service_duty', label: 'Assign service duty to others' },
]

const { fetchAdmin } = useAdminApi()
const { can, permissions, load: loadAccess, noteAvatar } = useAccess()
const { userInfo } = useAuth()
const {
    preference: myTimezone,
    resolved: resolvedTimezone,
    options: baseTimezoneOptions,
    browserTimezone,
    save: saveMyTimezone,
    applyFromMe: applyMyTimezone,
} = useTimezone()

function withTimezoneOption(current: string) {
    const value = (current || '').trim()
    if (!value || baseTimezoneOptions.some((item) => item.value === value)) return baseTimezoneOptions
    return [...baseTimezoneOptions, { value, label: value }]
}

const tgToken = ref('')
const tgHint = ref('')
const tgGroupId = ref('')
const tgGroupTitle = ref('')
const tgTopics = ref<{ category: string; title: string; thread_id: number }[]>([])
const pairingCode = ref('')
const pairingExpires = ref('')
const pairingCommand = ref('')
const tgBotUsername = ref('')
const mailHost = ref('')
const mailPort = ref('587')
const mailUser = ref('')
const mailPassword = ref('')
const mailFrom = ref('')
const mailTls = ref(true)
const mailUrl = ref('consolemail://')
const mailUrlMasked = ref('consolemail://')
const glitchtipApplying = ref(false)
const mailTestTo = ref('')
const integrationNote = ref('')
const checkIntervalMin = ref(5)
const pageRefreshSec = ref(10)
const ignoreDevDeploys = ref(true)
const ignoreDevMachines = ref(true)
const serverLimitSec = ref(6)
const externalLimitSec = ref(10)
const portLimitSec = ref(10)
const lateToleranceMin = ref(10)
const cpuUsedPercent = ref(98)
const diskUsedPercent = ref(80)
const ramUsedPercent = ref(90)
const loggerIdleChecks = ref(true)
const serviceApplying = ref(false)
const serviceNote = ref('')
const serviceError = ref('')
const noteTab = ref<'email' | 'telegram' | ''>('')
const integrationSaving = ref(false)
const route = useRoute()
const router = useRouter()
const reportTime = ref('')
const reportRecipientIds = ref<number[]>([])
const reportEnabled = ref(false)
const REPORT_FORMATS = [
    { id: 'pdf', label: 'PDF' },
    { id: 'html', label: 'HTML' },
] as const
const REPORT_SECTIONS = [
    { id: 'checklists', label: 'Checklists' },
    { id: 'checklist_problems', label: 'Checklist problems' },
    { id: 'by_service', label: 'By service' },
    { id: 'health', label: 'Health and actions' },
] as const
const reportFormats = ref<string[]>(['pdf'])
const reportSections = ref<string[]>(REPORT_SECTIONS.map((item) => item.id))
const reportLastSentAt = ref<string | null>(null)
const reportLastError = ref('')
const reportsLoading = ref(false)
const reportsLoaded = ref(false)
const reportSaving = ref(false)
const reportSending = ref(false)
const reportNote = ref('')
const reportError = ref('')
const settingsTabs = ['appearance', 'email', 'telegram', 'users', 'machines', 'service', 'reports'] as const
type SettingsTab = typeof settingsTabs[number]

function tabFromQuery(value: unknown): SettingsTab {
    const name = Array.isArray(value) ? value[0] : value
    return settingsTabs.includes(name as SettingsTab) ? name as SettingsTab : 'appearance'
}

const tab = ref<SettingsTab>(tabFromQuery(route.query.tab))

function openTab(name: SettingsTab) {
    tab.value = name
    router.replace({ query: { ...route.query, tab: name } })
}
const { topDecor, bottomDecor } = useAppearance()

type MachineCard = {
    ip: string
    name: string
    description: string
    env: string
    category: string
    agent_port: number
    agent_username?: string
    agent_password_set?: boolean
    healthcheck_enabled?: boolean
}

const users = ref<UserCard[]>([])
const machines = ref<MachineCard[]>([])
const machinesLoading = ref(false)
const machineEditing = ref(false)
const machineOriginalIp = ref('')
const machineIp = ref('')
const machineName = ref('')
const machineDescription = ref('')
const machineEnv = ref('')
const machineCategory = ref('')
const machinePort = ref('4001')
const machineAgentUser = ref('')
const machineAgentPassword = ref('')
const machineClearAgentPassword = ref(false)
const machineHealthcheck = ref(true)
const machineSaving = ref(false)
const machineError = ref('')
const avatarUploading = ref(false)
const avatarPreview = ref('')
const formHasAvatar = ref(false)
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
const userTimezone = ref('')
const selectedPermissions = ref<string[]>([])
const serviceRoles = ref<ServiceRole[]>([])
const machineRoles = ref<MachineRole[]>([])
const timezoneSaving = ref(false)
const timezoneNote = ref('')
const timezoneError = ref('')
const appearanceTimezone = ref('')

const timezoneOptions = computed(() => withTimezoneOption(appearanceTimezone.value || myTimezone.value || ''))
const userTimezoneOptions = computed(() => withTimezoneOption(userTimezone.value))

const canSetAvatar = computed(() => !!userId.value && (userInfo.value?.username === username.value || can('avatar_set_others')))

function blank() {
    editing.value = true
    userId.value = null
    formHasAvatar.value = false
    if (avatarPreview.value) URL.revokeObjectURL(avatarPreview.value)
    avatarPreview.value = ''
    username.value = ''
    name.value = ''
    email.value = ''
    telegram.value = ''
    role.value = 'user'
    userTimezone.value = ''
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
    userTimezone.value = user.timezone || ''
    selectedPermissions.value = user.permissions.filter((item) => PERMISSIONS.some((row) => row.name === item))
    serviceRoles.value = user.service_roles.map((item) => ({ ...item }))
    machineRoles.value = user.machine_roles.map((item) => ({ ...item }))
    formHasAvatar.value = !!user.has_avatar
    if (avatarPreview.value) URL.revokeObjectURL(avatarPreview.value)
    avatarPreview.value = ''
    errorText.value = ''
}

async function onAvatarFile(event: Event) {
    const input = event.target as HTMLInputElement
    const file = input.files?.[0]
    input.value = ''
    if (!file || !userId.value) return
    if (file.size > 2 * 1024 * 1024) {
        errorText.value = 'The image must be 2 MB or smaller'
        return
    }
    avatarUploading.value = true
    errorText.value = ''
    try {
        const body = new FormData()
        body.append('user_id', String(userId.value))
        body.append('file', file)
        const response = await fetchAdmin('/user/avatar', { method: 'POST', body })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) throw new Error(json?.error?.message || 'Could not save the avatar')
        formHasAvatar.value = true
        const row = users.value.find((item) => item.id === userId.value)
        if (row) row.has_avatar = true
        if (avatarPreview.value) URL.revokeObjectURL(avatarPreview.value)
        avatarPreview.value = URL.createObjectURL(file)
        if (userInfo.value?.username === username.value) {
            noteAvatar(true)
            await loadAccess()
        }
    } catch (err) {
        errorText.value = err instanceof Error ? err.message : 'Could not save the avatar'
    } finally {
        avatarUploading.value = false
    }
}

async function clearAvatar() {
    if (!userId.value) return
    avatarUploading.value = true
    errorText.value = ''
    try {
        const response = await fetchAdmin('/user/avatar/clear', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ id: userId.value }),
        })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) throw new Error(json?.error?.message || 'Could not remove the avatar')
        formHasAvatar.value = false
        if (avatarPreview.value) URL.revokeObjectURL(avatarPreview.value)
        avatarPreview.value = ''
        const row = users.value.find((item) => item.id === userId.value)
        if (row) row.has_avatar = false
        if (userInfo.value?.username === username.value) {
            noteAvatar(false)
            await loadAccess()
        }
    } catch (err) {
        errorText.value = err instanceof Error ? err.message : 'Could not remove the avatar'
    } finally {
        avatarUploading.value = false
    }
}

function payload() {
    return {
        id: userId.value,
        username: username.value.trim(),
        name: name.value.trim(),
        email: email.value.trim(),
        telegram_username: telegram.value.trim(),
        role: role.value.trim() || 'user',
        timezone: userTimezone.value.trim(),
        permissions: selectedPermissions.value,
        // Sent back unchanged. The settings form no longer edits these, and an empty list would clear them.
        service_roles: serviceRoles.value.filter((item) => item.service_id && item.user_role.trim()),
        machine_roles: machineRoles.value.filter((item) => item.ip.trim() && item.user_role.trim()),
    }
}

async function saveAppearanceTimezone() {
    timezoneSaving.value = true
    timezoneError.value = ''
    timezoneNote.value = ''
    try {
        await saveMyTimezone(appearanceTimezone.value || null)
        applyMyTimezone(myTimezone.value)
        timezoneNote.value = 'Timezone saved.'
        if (userInfo.value?.username && userId.value && username.value === userInfo.value.username) {
            userTimezone.value = appearanceTimezone.value
        }
        await loadAccess()
    } catch (err) {
        timezoneError.value = err instanceof Error ? err.message : 'Could not save the timezone'
    } finally {
        timezoneSaving.value = false
    }
}

async function reload() {
    loading.value = true
    errorText.value = ''
    try {
        const listResponse = await fetchAdmin('/user/search', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: '{}' })
        const listJson = await listResponse.json().catch(() => ({}))
        if (!listResponse.ok) throw new Error(listJson?.error?.message || 'Could not load users')
        users.value = Array.isArray(listJson?.result) ? listJson.result : []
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
        if (userInfo.value?.username === username.value) {
            applyMyTimezone(json?.result?.timezone)
            appearanceTimezone.value = json?.result?.timezone || ''
            await loadAccess()
        }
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

function blankMachine() {
    machineEditing.value = true
    machineOriginalIp.value = ''
    machineIp.value = ''
    machineName.value = ''
    machineDescription.value = ''
    machineEnv.value = ''
    machineCategory.value = ''
    machinePort.value = '4001'
    machineAgentUser.value = ''
    machineAgentPassword.value = ''
    machineClearAgentPassword.value = false
    machineHealthcheck.value = true
    machineError.value = ''
}

function editMachine(machine: MachineCard) {
    machineEditing.value = true
    machineOriginalIp.value = machine.ip
    machineIp.value = machine.ip
    machineName.value = machine.name
    machineDescription.value = machine.description
    machineEnv.value = machine.env
    machineCategory.value = machine.category
    machinePort.value = String(machine.agent_port || 4001)
    machineAgentUser.value = machine.agent_username || ''
    machineAgentPassword.value = ''
    machineClearAgentPassword.value = false
    machineHealthcheck.value = machine.healthcheck_enabled !== false
    machineError.value = ''
}

async function loadMachines() {
    if (machines.value.length === 0) machinesLoading.value = true
    machineError.value = ''
    try {
        const response = await fetchAdmin('/machine/search', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: '{}',
        })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) throw new Error(json?.error?.message || 'Could not load machines')
        machines.value = Array.isArray(json?.result) ? json.result : []
    } catch (err) {
        machineError.value = err instanceof Error ? err.message : 'Could not load machines'
    } finally {
        machinesLoading.value = false
    }
}

async function saveMachine() {
    machineSaving.value = true
    machineError.value = ''
    try {
        const response = await fetchAdmin('/machine/save', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                original_ip: machineOriginalIp.value,
                ip: machineIp.value.trim(),
                name: machineName.value.trim(),
                description: machineDescription.value.trim(),
                env: machineEnv.value.trim(),
                category: machineCategory.value.trim(),
                agent_port: Number(machinePort.value || 4001),
                agent_username: machineAgentUser.value.trim(),
                agent_password: machineAgentPassword.value,
                clear_agent_password: machineClearAgentPassword.value,
                healthcheck_enabled: machineHealthcheck.value,
            }),
        })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) throw new Error(json?.error?.message || 'Could not save the machine')
        const saved = json.result as MachineCard
        const rest = machines.value.filter((item) => item.ip !== machineOriginalIp.value && item.ip !== saved.ip)
        machines.value = [...rest, saved].sort((a, b) => a.ip.localeCompare(b.ip))
        machineAgentPassword.value = ''
        machineClearAgentPassword.value = false
        machineEditing.value = false
    } catch (err) {
        machineError.value = err instanceof Error ? err.message : 'Could not save the machine'
    } finally {
        machineSaving.value = false
    }
}

async function removeMachine(machine: MachineCard) {
    if (!confirm(`Delete ${machine.ip}?`)) return
    const response = await fetchAdmin('/machine/delete', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ip: machine.ip }),
    })
    const json = await response.json().catch(() => ({}))
    if (!response.ok || json?.error) {
        machineError.value = json?.error?.message || 'Could not delete the machine'
        return
    }
    if (machineOriginalIp.value === machine.ip) machineEditing.value = false
    machines.value = machines.value.filter((item) => item.ip !== machine.ip)
}

function togglePermission(name: string, checked: boolean) {
    if (checked) selectedPermissions.value = [...new Set([...selectedPermissions.value, name])]
    else selectedPermissions.value = selectedPermissions.value.filter((item) => item !== name)
}

async function loadIntegrations() {
    if (!can('user_cu')) return
    const [telegramResponse, mailResponse] = await Promise.all([
        fetchAdmin('/settings/telegram'),
        fetchAdmin('/settings/mail'),
    ])
    const telegramJson = await telegramResponse.json().catch(() => ({}))
    const mailJson = await mailResponse.json().catch(() => ({}))
    const telegram = telegramJson?.result ?? {}
    const mail = mailJson?.result ?? {}
    applyTelegram(telegram)
    tgHint.value = telegram.token_hint || ''
    mailHost.value = mail.host || ''
    mailPort.value = String(mail.port || 587)
    mailUser.value = mail.username || ''
    mailFrom.value = mail.from || ''
    mailTls.value = mail.tls !== false
    applyMailAddress(mail)
}

function applyTelegram(telegram: {
    group_chat_id?: string
    group_title?: string
    bot_username?: string
    topics?: { category: string; title: string; thread_id: number }[]
}) {
    tgGroupId.value = telegram.group_chat_id || ''
    tgGroupTitle.value = telegram.group_title || ''
    tgBotUsername.value = (telegram.bot_username || '').replace(/^@+/, '')
    tgTopics.value = Array.isArray(telegram.topics) ? telegram.topics : []
}

function applyMailAddress(mail: { glitchtip_email_url?: string; glitchtip_email_url_masked?: string }) {
    mailUrl.value = mail.glitchtip_email_url || 'consolemail://'
    mailUrlMasked.value = mail.glitchtip_email_url_masked || mailUrl.value
}

async function copyMailUrl() {
    if (!mailUrl.value) return
    try {
        await navigator.clipboard.writeText(mailUrl.value)
        noteTab.value = 'email'
        integrationNote.value = 'GlitchTip address copied.'
    } catch {
        noteTab.value = 'email'
        integrationNote.value = 'Could not copy the address.'
    }
}

async function applyGlitchtip() {
    glitchtipApplying.value = true
    integrationNote.value = ''
    noteTab.value = 'email'
    try {
        const response = await fetchAdmin('/settings/mail/apply-glitchtip', { method: 'POST' })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) throw new Error(json?.error?.message || 'GlitchTip was not restarted')
        integrationNote.value = 'GlitchTip restarted with the saved SMTP address.'
    } catch (err) {
        integrationNote.value = err instanceof Error ? err.message : 'GlitchTip was not restarted'
    } finally {
        glitchtipApplying.value = false
    }
}

async function saveTelegram() {
    integrationSaving.value = true
    integrationNote.value = ''
    noteTab.value = 'telegram'
    try {
        const response = await fetchAdmin('/settings/telegram', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ token: tgToken.value }),
        })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) throw new Error(json?.error?.message || 'Could not save the bot')
        tgToken.value = ''
        tgHint.value = json?.result?.token_hint || tgHint.value
        applyTelegram(json?.result ?? {})
        integrationNote.value = 'Telegram settings saved. The bot picks them up within half a minute.'
    } catch (err) {
        integrationNote.value = err instanceof Error ? err.message : 'Could not save the bot'
    } finally {
        integrationSaving.value = false
    }
}

async function issuePairing() {
    integrationSaving.value = true
    integrationNote.value = ''
    noteTab.value = 'telegram'
    try {
        const response = await fetchAdmin('/settings/telegram/pairing-code', { method: 'POST' })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) throw new Error(json?.error?.message || 'Could not create a pairing code')
        pairingCode.value = json?.result?.code || ''
        pairingExpires.value = json?.result?.expires_at || ''
        pairingCommand.value = json?.result?.command || ''
        if (json?.result?.bot_username) tgBotUsername.value = String(json.result.bot_username).replace(/^@+/, '')
        integrationNote.value = 'Pairing code created. It works once, for 10 minutes. Address this bot by name in the group.'
    } catch (err) {
        integrationNote.value = err instanceof Error ? err.message : 'Could not create a pairing code'
    } finally {
        integrationSaving.value = false
    }
}

async function unbindGroup() {
    if (!confirm('Unbind the Telegram group? The panel stops posting there.')) return
    integrationSaving.value = true
    integrationNote.value = ''
    noteTab.value = 'telegram'
    try {
        const response = await fetchAdmin('/settings/telegram/unbind', { method: 'POST' })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) throw new Error(json?.error?.message || 'Could not unbind the group')
        applyTelegram(json?.result ?? {})
        pairingCode.value = ''
        integrationNote.value = 'The group is unbound.'
    } catch (err) {
        integrationNote.value = err instanceof Error ? err.message : 'Could not unbind the group'
    } finally {
        integrationSaving.value = false
    }
}

async function saveMail() {
    integrationSaving.value = true
    integrationNote.value = ''
    noteTab.value = 'email'
    try {
        const response = await fetchAdmin('/settings/mail', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                host: mailHost.value.trim(),
                port: mailPort.value.trim(),
                username: mailUser.value.trim(),
                password: mailPassword.value,
                from: mailFrom.value.trim(),
                tls: mailTls.value,
            }),
        })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) throw new Error(json?.error?.message || 'Could not save SMTP')
        mailPassword.value = ''
        applyMailAddress(json?.result ?? {})
        integrationNote.value = 'SMTP settings saved.'
    } catch (err) {
        integrationNote.value = err instanceof Error ? err.message : 'Could not save SMTP'
    } finally {
        integrationSaving.value = false
    }
}

async function sendTestMail() {
    integrationSaving.value = true
    integrationNote.value = ''
    noteTab.value = 'email'
    try {
        const response = await fetchAdmin('/settings/mail/test', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ to: mailTestTo.value.trim() }),
        })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) throw new Error(json?.error?.message || 'Test message was not sent')
        const authNote = json?.result?.auth === false
            ? ' The server does not support SMTP login, so the message was sent without it.'
            : ''
        integrationNote.value = `Test message sent to ${mailTestTo.value.trim()}.${authNote}`
    } catch (err) {
        integrationNote.value = err instanceof Error ? err.message : 'Test message was not sent'
    } finally {
        integrationSaving.value = false
    }
}

async function loadServiceSettings() {
    if (!can('user_cu')) return
    const response = await fetchAdmin('/settings/service')
    const json = await response.json().catch(() => ({}))
    if (!response.ok || json?.error) return
    const row = json?.result ?? {}
    checkIntervalMin.value = Number(row.check_interval_min ?? 5)
    pageRefreshSec.value = Number(row.page_refresh_sec ?? 10)
    ignoreDevDeploys.value = row.ignore_dev_deploys !== false
    ignoreDevMachines.value = row.ignore_dev_machines !== false
    serverLimitSec.value = Number(row.server_response_max_time_sec ?? 6)
    externalLimitSec.value = Number(row.external_urls_response_max_time_sec ?? 10)
    portLimitSec.value = Number(row.port_max_latency_seconds ?? 10)
    lateToleranceMin.value = Number(row.checklist_late_tolerance_min ?? 10)
    cpuUsedPercent.value = Number(row.cpu_used_percent ?? 98)
    diskUsedPercent.value = Number(row.disk_used_percent ?? 80)
    ramUsedPercent.value = Number(row.ram_used_percent ?? 90)
    loggerIdleChecks.value = row.logger_idle_checks !== false
}

async function applyServiceSettings() {
    serviceApplying.value = true
    serviceNote.value = ''
    serviceError.value = ''
    try {
        const response = await fetchAdmin('/settings/service', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                check_interval_min: Number(checkIntervalMin.value),
                page_refresh_sec: Number(pageRefreshSec.value),
                ignore_dev_deploys: ignoreDevDeploys.value,
                ignore_dev_machines: ignoreDevMachines.value,
                server_response_max_time_sec: Number(serverLimitSec.value),
                external_urls_response_max_time_sec: Number(externalLimitSec.value),
                port_max_latency_seconds: Number(portLimitSec.value),
                checklist_late_tolerance_min: Number(lateToleranceMin.value),
                cpu_used_percent: Number(cpuUsedPercent.value),
                disk_used_percent: Number(diskUsedPercent.value),
                ram_used_percent: Number(ramUsedPercent.value),
                logger_idle_checks: loggerIdleChecks.value,
            }),
        })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) {
            serviceError.value = json?.error?.message || 'Could not apply service settings'
            return
        }
        serviceNote.value = 'Applied. The next check and the next visit to Health use these values.'
    } finally {
        serviceApplying.value = false
    }
}

const reportUsers = computed(() => users.value.filter((user) => user.username !== 'greeny'))

function applyReports(row: {
    send_time_utc?: string
    recipient_ids?: number[]
    enabled?: boolean
    formats?: string[]
    sections?: string[]
    last_sent_at?: string | null
    last_error?: string
}) {
    reportTime.value = row.send_time_utc || ''
    reportRecipientIds.value = Array.isArray(row.recipient_ids) ? row.recipient_ids.map(Number) : []
    reportEnabled.value = !!row.enabled
    reportFormats.value = Array.isArray(row.formats) && row.formats.length ? [...row.formats] : ['pdf']
    reportSections.value = Array.isArray(row.sections) && row.sections.length
        ? [...row.sections]
        : REPORT_SECTIONS.map((item) => item.id)
    reportLastSentAt.value = row.last_sent_at || null
    reportLastError.value = row.last_error || ''
}

function formatReportTime(value: string | null) {
    if (!value) return ''
    const date = new Date(value)
    if (Number.isNaN(date.getTime())) return value
    return `${date.toISOString().slice(0, 16).replace('T', ' ')} UTC`
}

function toggleRecipient(id: number, checked: boolean) {
    if (checked) reportRecipientIds.value = [...new Set([...reportRecipientIds.value, id])]
    else reportRecipientIds.value = reportRecipientIds.value.filter((item) => item !== id)
}

function toggleReportChoice(kind: 'formats' | 'sections', id: string, checked: boolean) {
    const list = kind === 'formats' ? reportFormats : reportSections
    if (checked) list.value = [...new Set([...list.value, id])]
    else list.value = list.value.filter((item) => item !== id)
}

async function loadReports() {
    if (!can('user_cu') || reportsLoading.value) return
    reportsLoading.value = true
    reportError.value = ''
    try {
        const response = await fetchAdmin('/settings/reports')
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) throw new Error(json?.error?.message || 'Could not load report settings')
        applyReports(json?.result ?? {})
        reportsLoaded.value = true
    } catch (err) {
        reportError.value = err instanceof Error ? err.message : 'Could not load report settings'
    } finally {
        reportsLoading.value = false
    }
}

async function saveReports() {
    reportSaving.value = true
    reportNote.value = ''
    reportError.value = ''
    try {
        const response = await fetchAdmin('/settings/reports', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                send_time_utc: reportTime.value,
                recipient_ids: reportRecipientIds.value,
                enabled: reportEnabled.value,
                formats: reportFormats.value,
                sections: reportSections.value,
            }),
        })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) throw new Error(json?.error?.message || 'Could not save report settings')
        if (json?.result) applyReports(json.result)
        reportsLoaded.value = true
        reportNote.value = 'Report settings saved.'
    } catch (err) {
        reportError.value = err instanceof Error ? err.message : 'Could not save report settings'
    } finally {
        reportSaving.value = false
    }
}

async function sendReportNow() {
    reportSending.value = true
    reportNote.value = ''
    reportError.value = ''
    try {
        const response = await fetchAdmin('/settings/reports/send', { method: 'POST' })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) throw new Error(json?.error?.message || 'The report was not sent')
        const result = json?.result && typeof json.result === 'object' ? json.result : {}
        const emailed = Number(result.emailed || 0)
        const telegram = Number(result.telegram || 0)
        const failed = Array.isArray(result.failed) ? result.failed : []
        await loadReports()
        if (!emailed && !telegram) {
            throw new Error(failed[0]?.error || 'The report was not sent')
        }
        reportNote.value = `Report sent: ${emailed} email, ${telegram} Telegram.`
        if (failed.length) {
            reportError.value = failed.map((item: { name?: string; channel?: string; error?: string }) => {
                const who = item.name || item.channel || 'recipient'
                return `${who}: ${item.error || 'failed'}`
            }).join('; ')
        }
    } catch (err) {
        reportError.value = err instanceof Error ? err.message : 'The report was not sent'
    } finally {
        reportSending.value = false
    }
}

watch(() => route.query.tab, (value) => {
    tab.value = tabFromQuery(value)
})

watch([tab, permissions], () => {
    if (tab.value === 'reports' && can('user_cu') && !reportsLoaded.value) loadReports()
}, { immediate: true })

watch(permissions, () => {
    if (can('user_cu')) {
        loadIntegrations()
        loadServiceSettings()
    }
}, { immediate: true })

function onSettingsKey(event: KeyboardEvent) {
    if (event.key !== 'Escape') return
    event.preventDefault()
    navigateTo('/')
}

onMounted(() => {
    appearanceTimezone.value = myTimezone.value || ''
    loadMachines()
    reload()
    window.addEventListener('keydown', onSettingsKey)
})

watch(myTimezone, (value) => {
    appearanceTimezone.value = value || ''
})

onUnmounted(() => {
    window.removeEventListener('keydown', onSettingsKey)
})
</script>

<template>
    <section class="settings">
        <header class="settings-head">
            <h1>Settings</h1>
        </header>

        <div class="settings-shell">
            <nav class="settings-tabs" aria-label="Settings sections">
                <button type="button" class="settings-tab" :class="{ 'settings-tab--current': tab === 'appearance' }" @click="openTab('appearance')">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="3"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M18.4 5.6 17 7M7 17l-1.4 1.4"/></svg>
                    Appearance
                </button>
                <button type="button" class="settings-tab" :class="{ 'settings-tab--current': tab === 'email' }" @click="openTab('email')">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M4 7l8 6 8-6"/></svg>
                    Email
                </button>
                <button type="button" class="settings-tab" :class="{ 'settings-tab--current': tab === 'telegram' }" @click="openTab('telegram')">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M21 4L3 11l7 2 2 7 9-16z"/><path d="M10 13l11-9"/></svg>
                    Telegram
                </button>
                <button type="button" class="settings-tab" :class="{ 'settings-tab--current': tab === 'users' }" @click="openTab('users')">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="9" cy="8" r="3"/><path d="M3.5 19a5.5 5.5 0 0 1 11 0"/><circle cx="17" cy="9" r="2.2"/><path d="M16 19a4.5 4.5 0 0 1 4.5-4"/></svg>
                    Users
                </button>
                <button type="button" class="settings-tab" :class="{ 'settings-tab--current': tab === 'machines' }" @click="openTab('machines')">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="6" rx="1.5"/><rect x="3" y="14" width="18" height="6" rx="1.5"/><path d="M7 7h.01M7 17h.01"/></svg>
                    Machines
                </button>
                <button type="button" class="settings-tab" :class="{ 'settings-tab--current': tab === 'service' }" @click="openTab('service')">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 13a8 8 0 1 0 16 0"/><path d="M12 13V7"/><path d="M12 13l4 2"/></svg>
                    Health
                </button>
                <button type="button" class="settings-tab" :class="{ 'settings-tab--current': tab === 'reports' }" @click="openTab('reports')">
                    <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 3h9l4 4v14H6z"/><path d="M15 3v4h4"/><path d="M9 17v-3M12 17v-6M15 17v-4"/></svg>
                    Reports
                </button>
                <button type="button" class="settings-close" @click="navigateTo('/')">Close</button>
            </nav>

            <div class="settings-pane">
                <div v-if="tab === 'appearance'" class="settings-stack">
                    <h2>Appearance</h2>
                    <p class="settings-note">Show or hide the page decorations. This choice is saved in this browser.</p>
                    <label class="decor-toggle">
                        <input v-model="topDecor" type="checkbox" />
                        Top decoration
                    </label>
                    <label class="decor-toggle">
                        <input v-model="bottomDecor" type="checkbox" />
                        Bottom decoration
                    </label>

                    <h2 class="settings-subhead">Timezone</h2>
                    <p class="settings-note">
                        Clocks and checklist countdowns use this zone. Leave as browser default to follow this device
                        ({{ browserTimezone() }}). Active zone: {{ resolvedTimezone }}.
                    </p>
                    <label>
                        Your timezone
                        <select v-model="appearanceTimezone">
                            <option
                                v-for="item in timezoneOptions"
                                :key="item.value || 'auto'"
                                :value="item.value"
                            >
                                {{ item.label }}
                            </option>
                        </select>
                    </label>
                    <p v-if="timezoneError" class="settings-error">{{ timezoneError }}</p>
                    <p v-if="timezoneNote" class="settings-note">{{ timezoneNote }}</p>
                    <div class="settings-actions">
                        <button type="button" :disabled="timezoneSaving" @click="saveAppearanceTimezone">
                            {{ timezoneSaving ? 'Saving…' : 'Save timezone' }}
                        </button>
                    </div>
                </div>
                <div v-else-if="tab === 'email'" class="settings-stack">
                    <p v-if="!can('user_cu')" class="settings-note">You need permission to edit mail settings.</p>
                    <template v-else>
                        <form class="settings-form" @submit.prevent="saveMail">
                            <h2>Email SMTP</h2>
                            <p class="settings-note">Allgreen sends its own mail with these values. GlitchTip uses the same server when its container is started with the address below.</p>
                            <label>
                                Host
                                <input v-model="mailHost" autocomplete="off" placeholder="smtp.example.com" />
                            </label>
                            <label>
                                Port
                                <input v-model="mailPort" autocomplete="off" />
                            </label>
                            <label>
                                Username
                                <input v-model="mailUser" autocomplete="off" />
                            </label>
                            <label>
                                Password
                                <input v-model="mailPassword" type="password" autocomplete="off" placeholder="leave blank to keep" />
                            </label>
                            <label>
                                From
                                <input v-model="mailFrom" autocomplete="off" placeholder="allgreen@example.com" />
                            </label>
                            <label class="check">
                                <input v-model="mailTls" type="checkbox" />
                                <span>STARTTLS</span>
                            </label>
                            <p class="settings-note address-row">
                                GlitchTip address: <code>{{ mailUrlMasked }}</code>
                                <button type="button" class="icon-button" title="Copy" :disabled="!mailUrl" @click="copyMailUrl">
                                    <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="8" y="8" width="12" height="12" rx="2"/><path d="M4 16V6a2 2 0 0 1 2-2h10"/></svg>
                                    <span class="visually-hidden">Copy</span>
                                </button>
                            </p>
                            <div class="form-actions">
                                <button type="button" class="settings-button" :disabled="glitchtipApplying" @click="applyGlitchtip">
                                    {{ glitchtipApplying ? 'Restarting GlitchTip...' : 'docker compose up -d glitchtip' }}
                                </button>
                                <button type="submit" class="settings-button" :disabled="integrationSaving">Save SMTP</button>
                            </div>
                            <div class="form-actions">
                                <input v-model="mailTestTo" placeholder="test recipient" />
                                <button type="button" :disabled="integrationSaving || !mailTestTo.trim()" @click="sendTestMail">Send test</button>
                            </div>
                        </form>
                        <p v-if="noteTab === 'email' && integrationNote" class="settings-note">{{ integrationNote }}</p>
                    </template>
                </div>

                <div v-else-if="tab === 'telegram'" class="settings-stack">
                    <p v-if="!can('user_cu')" class="settings-note">You need permission to edit the Telegram bot.</p>
                    <template v-else>
                    <form class="settings-form" @submit.prevent="saveTelegram">
                        <h2>Telegram bot</h2>
                        <p class="settings-note">The token is stored here. Alerts reads it and starts the bot. Leave the token blank to keep the current one. The group is not chosen here.</p>
                        <label>
                            Bot token
                            <input v-model="tgToken" type="password" autocomplete="off" :placeholder="tgHint ? `saved, ends with ${tgHint}` : '123456:ABC'" />
                        </label>
                        <button type="submit" class="settings-button" :disabled="integrationSaving">Save bot</button>
                    </form>
                    <div class="settings-form">
                        <h2>Control group</h2>
                        <p class="settings-note">Several Allgreen installs may share one forum group (for example one bot per country). Generate a code, then send it addressed to <strong>this</strong> bot. A group admin who has already written to this bot in private can do it. The code works once and expires in 10 minutes.</p>
                        <p v-if="tgBotUsername" class="settings-note">This bot is <code>@{{ tgBotUsername }}</code>.</p>
                        <p v-else class="settings-note">Save the bot token so Allgreen can learn the @username for /claim.</p>
                        <p v-if="tgGroupId" class="settings-note">Bound to {{ tgGroupTitle || 'the group' }} ({{ tgGroupId }}).</p>
                        <p v-else class="settings-note">No group is bound.</p>
                        <p v-if="tgTopics.length" class="settings-note">Topics follow the category code exactly:</p>
                        <ul v-if="tgTopics.length">
                            <li v-for="topic in tgTopics" :key="topic.category">{{ topic.title }} is {{ topic.category }}</li>
                        </ul>
                        <p v-else-if="tgGroupId" class="settings-note">No topic is bound yet. Create or rename a topic so its title equals a category code.</p>
                        <p v-if="pairingCommand" class="settings-note">
                            Send this exact line in the group
                            <span v-if="pairingExpires"> (until {{ pairingExpires }})</span>:
                            <br>
                            <code>{{ pairingCommand }}</code>
                        </p>
                        <p v-else-if="pairingCode" class="settings-note">Code <code>{{ pairingCode }}</code><span v-if="pairingExpires"> until {{ pairingExpires }}</span>.</p>
                        <div class="form-actions">
                            <button type="button" class="settings-button" :disabled="integrationSaving" @click="issuePairing">New pairing code</button>
                            <button v-if="tgGroupId" type="button" class="settings-button settings-button--danger" :disabled="integrationSaving" @click="unbindGroup">Unbind</button>
                        </div>
                        <p v-if="noteTab === 'telegram' && integrationNote" class="settings-note">{{ integrationNote }}</p>
                    </div>
                    </template>
                </div>

                <div v-else-if="tab === 'users'">
                    <p class="settings-note settings-lead">People sign in with a PIN. Email and Telegram are required. The bot sends the PIN after the person writes to it.</p>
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
                    class="user-row user-row--person"
                    :class="{ 'user-row--current': userId === user.id }"
                    @click="edit(user)"
                >
                    <UserAvatar :user-id="user.id" :has-avatar="!!user.has_avatar" />
                    <span class="user-row-copy">
                        <strong>{{ user.username }}</strong>
                        <span>{{ user.telegram_username || 'no telegram' }}</span>
                        <span>{{ user.verified ? 'verified' : 'waiting for Telegram' }}</span>
                    </span>
                </button>
                <p v-if="users.length === 0" class="settings-note">No users yet.</p>
            </div>

            <form v-if="editing" class="settings-form" @submit.prevent="save">
                <h2>{{ userId ? username : 'New user' }}</h2>
                <div v-if="userId" class="avatar-edit">
                    <img v-if="avatarPreview" :src="avatarPreview" class="avatar-large" alt="" />
                    <UserAvatar v-else :user-id="userId" :has-avatar="formHasAvatar" large />
                    <div v-if="canSetAvatar" class="avatar-actions">
                        <label class="settings-button">
                            {{ avatarUploading ? 'Saving...' : 'Choose image' }}
                            <input type="file" accept="image/jpeg,image/png,image/webp" :disabled="avatarUploading" @change="onAvatarFile" />
                        </label>
                        <button v-if="formHasAvatar" type="button" :disabled="avatarUploading" @click="clearAvatar">Remove</button>
                        <p class="settings-note">JPEG, PNG, or WebP, up to 2 MB. The picture is shown as a circle.</p>
                    </div>
                </div>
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
                <label>
                    Timezone
                    <select v-model="userTimezone">
                        <option
                            v-for="item in userTimezoneOptions"
                            :key="item.value || 'auto'"
                            :value="item.value"
                        >
                            {{ item.label }}
                        </option>
                    </select>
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
                </div>

                <div v-else-if="tab === 'machines'">
                    <p class="settings-note settings-lead">Machines are the hosts the agent runs on.</p>
                    <p v-if="machineError" class="settings-error">{{ machineError }}</p>
                    <p v-if="machinesLoading" class="settings-note">Loading machines...</p>
                    <div v-else class="settings-grid">
                        <div class="settings-list">
                            <div class="settings-list-head">
                                <h2>Machines</h2>
                                <button v-if="can('user_cu')" type="button" class="settings-button" @click="blankMachine">New machine</button>
                            </div>
                            <button
                                v-for="machine in machines"
                                :key="machine.ip"
                                type="button"
                                class="user-row machine-row"
                                :class="{ 'user-row--current': machineOriginalIp === machine.ip && machineEditing }"
                                @click="editMachine(machine)"
                            >
                                <strong>{{ machine.name || machine.ip }}</strong>
                                <span>{{ machine.ip }}<template v-if="machine.healthcheck_enabled === false"> · inactive</template></span>
                                <span v-if="machine.description" class="machine-desc">{{ machine.description }}</span>
                            </button>
                            <p v-if="machines.length === 0" class="settings-note">No machines yet.</p>
                        </div>

                        <form v-if="machineEditing" class="settings-form" @submit.prevent="saveMachine">
                            <h2>{{ machineOriginalIp || 'New machine' }}</h2>
                            <label>
                                IP
                                <input v-model="machineIp" required autocomplete="off" placeholder="192.168.0.10" />
                            </label>
                            <label>
                                Name
                                <input v-model="machineName" autocomplete="off" />
                            </label>
                            <label>
                                Description
                                <input v-model="machineDescription" autocomplete="off" />
                            </label>
                            <label>
                                Environment
                                <input v-model="machineEnv" autocomplete="off" placeholder="prod" />
                            </label>
                            <label>
                                Category
                                <input v-model="machineCategory" autocomplete="off" placeholder="kg" />
                            </label>
                            <label>
                                Agent port
                                <input v-model="machinePort" autocomplete="off" />
                            </label>
                            <label>
                                Agent login
                                <input v-model="machineAgentUser" autocomplete="username" placeholder="agent" />
                            </label>
                            <label>
                                Agent password
                                <input
                                    v-model="machineAgentPassword"
                                    type="password"
                                    autocomplete="new-password"
                                    :disabled="machineClearAgentPassword"
                                    :placeholder="machines.find((item) => item.ip === machineOriginalIp)?.agent_password_set ? 'leave blank to keep' : 'default from control plane'"
                                    @input="machineClearAgentPassword = false"
                                />
                            </label>
                            <label class="check">
                                <input v-model="machineHealthcheck" type="checkbox">
                                <span>Health checks. Off hides the machine from Health and stops contacting it.</span>
                            </label>
                            <label v-if="machines.find((item) => item.ip === machineOriginalIp)?.agent_password_set" class="check">
                                <input v-model="machineClearAgentPassword" type="checkbox" @change="machineAgentPassword = ''">
                                <span>Use the control-plane default password</span>
                            </label>
                            <div class="form-actions">
                                <button v-if="can('user_cu')" type="submit" class="settings-button" :disabled="machineSaving">
                                    {{ machineSaving ? 'Saving...' : 'Save' }}
                                </button>
                                <button
                                    v-if="machineOriginalIp && can('user_delete')"
                                    type="button"
                                    class="settings-button settings-button--danger"
                                    @click="removeMachine(machines.find((item) => item.ip === machineOriginalIp)!)"
                                >
                                    Delete
                                </button>
                                <button type="button" @click="machineEditing = false">Close</button>
                            </div>
                        </form>
                    </div>
                </div>
                <div v-else-if="tab === 'service'" class="settings-stack">
                    <p v-if="!can('user_cu')" class="settings-note">You need permission to edit service checks.</p>
                    <form v-else class="settings-form" @submit.prevent="applyServiceSettings">
                        <h2>Health</h2>
                        <p class="settings-note">These are the defaults. Open a service card on Health to set different limits for that service.</p>
                        <h3>How often</h3>
                        <label>
                            Check services every (minutes)
                            <input v-model.number="checkIntervalMin" type="number" min="1" max="1440" step="1" required>
                        </label>
                        <p class="settings-note">How often each service is called and the result is stored.</p>
                        <label>
                            Refresh the Health page every (seconds)
                            <input v-model.number="pageRefreshSec" type="number" min="5" max="3600" step="1" required>
                        </label>
                        <p class="settings-note">How often the Health page asks for the latest stored checks.</p>
                        <h3>Machine load</h3>
                        <p class="settings-note">A machine card turns red when use stays above these percents.</p>
                        <label>
                            CPU above (%)
                            <input v-model.number="cpuUsedPercent" type="number" min="1" max="100" step="1" required>
                        </label>
                        <label>
                            Disk above (%)
                            <input v-model.number="diskUsedPercent" type="number" min="1" max="100" step="1" required>
                        </label>
                        <label>
                            Memory above (%)
                            <input v-model.number="ramUsedPercent" type="number" min="1" max="100" step="1" required>
                        </label>
                        <h3>When something looks unhealthy</h3>
                        <label class="check">
                            <input v-model="ignoreDevDeploys" type="checkbox">
                            Skip services that are not in production
                        </label>
                        <label class="check">
                            <input v-model="ignoreDevMachines" type="checkbox">
                            Skip machines that are not in production
                        </label>
                        <label>
                            The service responds slowly after (seconds)
                            <input v-model.number="serverLimitSec" type="number" min="0.1" max="600" step="0.1" required>
                        </label>
                        <label>
                            Calls to other systems are slow after (seconds)
                            <input v-model.number="externalLimitSec" type="number" min="0.1" max="600" step="0.1" required>
                        </label>
                        <label>
                            A port answers slowly after (seconds)
                            <input v-model.number="portLimitSec" type="number" min="0.1" max="600" step="0.1" required>
                        </label>
                        <h3>Loggers</h3>
                        <label class="check">
                            <input v-model="loggerIdleChecks" type="checkbox">
                            Check loggers that stopped writing
                        </label>
                        <p class="settings-note">When this is off, a logger that stopped writing is ignored on Health, in alerts, and in duty messages.</p>
                        <h3>Checklists</h3>
                        <label>
                            A step is late after (minutes)
                            <input v-model.number="lateToleranceMin" type="number" min="0" max="1440" step="1" required>
                        </label>
                        <p class="settings-note">A waiting step stays on time until this long after the moment it was expected. The default is 10 minutes. A service can use its own value from its Health card.</p>
                        <p v-if="serviceError" class="settings-note">{{ serviceError }}</p>
                        <p v-if="serviceNote" class="settings-note">{{ serviceNote }}</p>
                        <div class="settings-actions">
                            <button type="submit" :disabled="serviceApplying">{{ serviceApplying ? 'Applying…' : 'Apply' }}</button>
                        </div>
                    </form>
                </div>

                <div v-else-if="tab === 'reports'" class="settings-stack">
                    <p v-if="!can('user_cu')" class="settings-note">You need permission to edit the daily report.</p>
                    <form v-else class="settings-form" @submit.prevent="saveReports">
                        <h2>Daily report</h2>
                        <p class="settings-note">
                            The report covers the 24 hours before the send time. With every section on, it includes checklist color counts and the Problems list,
                            plus the Health History of every service and Machines and the service restarts, stops, and starts for the same 24 hours.
                            It is emailed to every selected user. Telegram is used when the bot can reach that person.
                        </p>
                        <p v-if="reportsLoading" class="settings-note">Loading report settings...</p>
                        <fieldset>
                            <legend>Recipients</legend>
                            <p v-if="loading" class="settings-note">Loading users...</p>
                            <p v-else-if="reportUsers.length === 0" class="settings-note">No users yet.</p>
                            <label v-for="user in reportUsers" :key="user.id" class="check">
                                <input
                                    type="checkbox"
                                    :checked="reportRecipientIds.includes(user.id)"
                                    @change="toggleRecipient(user.id, ($event.target as HTMLInputElement).checked)"
                                />
                                <span class="report-recipient">
                                    <strong>{{ user.name || user.username }}</strong>
                                    <span>{{ user.username }}<template v-if="user.email"> · {{ user.email }}</template></span>
                                    <span>{{ user.verified ? 'Telegram verified' : 'Telegram not verified' }}</span>
                                </span>
                            </label>
                        </fieldset>
                        <fieldset>
                            <legend>Format</legend>
                            <label v-for="item in REPORT_FORMATS" :key="item.id" class="check">
                                <input
                                    type="checkbox"
                                    :checked="reportFormats.includes(item.id)"
                                    @change="toggleReportChoice('formats', item.id, ($event.target as HTMLInputElement).checked)"
                                />
                                <span>{{ item.label }}</span>
                            </label>
                            <p class="settings-note">With both on, every recipient gets both files.</p>
                        </fieldset>
                        <fieldset>
                            <legend>Sections</legend>
                            <label v-for="item in REPORT_SECTIONS" :key="item.id" class="check">
                                <input
                                    type="checkbox"
                                    :checked="reportSections.includes(item.id)"
                                    @change="toggleReportChoice('sections', item.id, ($event.target as HTMLInputElement).checked)"
                                />
                                <span>{{ item.label }}</span>
                            </label>
                        </fieldset>
                        <label>
                            Send time (UTC)
                            <input v-model="reportTime" type="time" />
                        </label>
                        <label class="check">
                            <input v-model="reportEnabled" type="checkbox" />
                            <span>Send this report every day</span>
                        </label>
                        <p v-if="reportLastSentAt" class="settings-note">Last sent: {{ formatReportTime(reportLastSentAt) }}</p>
                        <p v-if="reportLastError" class="settings-error">Last error: {{ reportLastError }}</p>
                        <p v-if="reportError" class="settings-error">{{ reportError }}</p>
                        <p v-if="reportNote" class="settings-note">{{ reportNote }}</p>
                        <div class="form-actions">
                            <button type="submit" class="settings-button" :disabled="reportSaving || reportsLoading">
                                {{ reportSaving ? 'Saving...' : 'Save' }}
                            </button>
                            <button type="button" class="settings-button" :disabled="reportSending" @click="sendReportNow">
                                {{ reportSending ? 'Sending...' : 'Send now' }}
                            </button>
                        </div>
                    </form>
                </div>
            </div>
        </div>
    </section>
</template>

<style scoped>
.settings {
    min-height: calc(100vh - 8rem);
    padding: 1.5rem 2rem 3rem;
    background: transparent;
}

.decor-toggle {
    display: flex;
    align-items: center;
    gap: 0.55rem;
    font-size: 0.95rem;
}

.settings-subhead {
    margin: 1.5rem 0 0.35rem;
    font-size: 1.15rem;
    font-weight: 400;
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

.settings-shell {
    display: grid;
    grid-template-columns: 12.5rem minmax(0, 1fr);
    gap: 1.5rem;
    align-items: start;
    margin-top: 1.5rem;
}

.settings-tabs {
    display: flex;
    flex-direction: column;
    gap: 0.35rem;
}

.settings-tab,
.settings-close {
    display: flex;
    align-items: center;
    gap: 0.5rem;
    padding: 0.65rem 0.85rem;
    text-align: left;
    border: 1px solid transparent;
    border-radius: 12px;
    background: transparent;
    font: inherit;
    cursor: pointer;
}

.settings-tab svg {
    width: 1rem;
    height: 1rem;
    flex: none;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.8;
    stroke-linecap: round;
    stroke-linejoin: round;
}

.settings-close {
    margin-top: 0.85rem;
    color: #8a5a12;
    background: #f8f1e4;
    border-color: #ead9b8;
}

.settings-tab--current {
    border-color: #3d9a4a;
    background: #f4fbf3;
}

.settings-stack {
    display: grid;
    gap: 1rem;
}

.settings-stack label {
    display: grid;
    gap: 0.25rem;
    font-size: 0.85rem;
}

.settings-stack select {
    max-width: 28rem;
    padding: 0.55rem 0.7rem;
    border: 1px solid #e8e8ea;
    border-radius: 10px;
    font: inherit;
}

.settings-lead {
    margin-bottom: 1rem;
}

.settings-grid {
    display: grid;
    grid-template-columns: minmax(16rem, 22rem) minmax(0, 1fr);
    gap: 1.5rem;
}

.settings-list,
.settings-form {
    border: 1px solid #e8e8ea;
    border-radius: 16px;
    padding: 1rem;
}

.settings-form ul {
    margin: 0 0 0.75rem;
    padding-left: 1.2rem;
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

.user-row-copy {
    display: flex;
    flex-direction: column;
    min-width: 0;
    text-align: left;
}

.report-recipient {
    display: flex;
    flex-direction: column;
    min-width: 0;
}

.report-recipient span {
    color: #6b6b70;
    font-size: 0.8rem;
}

.avatar-edit {
    display: flex;
    align-items: center;
    gap: 1rem;
    margin-bottom: 0.5rem;
}

.avatar-large {
    width: 4.5rem;
    height: 4.5rem;
}

.avatar-large {
    border-radius: 50%;
    object-fit: cover;
    display: block;
}

.avatar-actions {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 0.5rem;
}

.avatar-actions input {
    display: none;
}

.avatar-actions .settings-note {
    flex-basis: 100%;
    margin: 0;
}

.user-row.user-row--person {
    grid-template-columns: auto 1fr;
    align-items: center;
    justify-items: start;
    gap: 0.75rem;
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

.machine-row .machine-desc {
    grid-column: 1 / -1;
    color: #1a1a1c;
    font-size: 0.9rem;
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

.settings-form h3 {
    margin: 0.4rem 0 0;
    font-size: 0.95rem;
    font-weight: 500;
}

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

.address-row {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    flex-wrap: wrap;
}

.address-row code {
    word-break: break-all;
}

.icon-button {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 2rem;
    height: 2rem;
    padding: 0;
    border: 1px solid #e8e8ea;
    border-radius: 8px;
    background: #fff;
    color: #1a1a1c;
    cursor: pointer;
}

.icon-button svg {
    width: 1rem;
    height: 1rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.8;
    stroke-linecap: round;
    stroke-linejoin: round;
}

.visually-hidden {
    position: absolute;
    width: 1px;
    height: 1px;
    overflow: hidden;
    clip: rect(0 0 0 0);
}

@media (max-width: 800px) {
    .settings-shell,
    .settings-grid {
        grid-template-columns: 1fr;
    }
}
</style>
