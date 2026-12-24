<script setup lang="ts">
import { barWidth, cpuStateLabel, formatBytes, formatCpu, formatKb, formatLoad, formatUptime, rememberMachine, usedPercent, type MachineCard, type MachinePerson, type MachineVolume } from '~/composables/useMachines'

const route = useRoute()
const router = useRouter()
const { fetchAdmin } = useAdminApi()
const { can, accountId } = useAccess()
const { machines, loadMachines, reboot, saveMachine, showRequestFailed } = useMachines()

const FLAG_SRC: Record<string, string> = {
    az: '/flags/az.svg',
    kg: '/flags/kg.webp',
    kz: '/flags/kz.png',
    ru: '/flags/ru.png',
}

function machineFromCache(address: string): MachineCard | null {
    return machines.value.find((item) => item.ip === address) ?? null
}

const machine = ref<MachineCard | null>(machineFromCache(decodeURIComponent(String(route.params.ip || ''))))
const isLoading = ref(!machine.value)
const hasLoadError = ref(false)
const rebooting = ref(false)
const dutyBusy = ref(false)
const dutyTarget = ref<MachinePerson | null>(null)
const actionNote = ref('')
const teamEditing = ref(false)
const editing = ref(false)
const saving = ref(false)
const processesOpen = ref(false)
const memoryOpen = ref(false)
const networkOpen = ref(false)
const togglingChecks = ref(false)
const draftChecks = ref(true)
const draftIp = ref('')
const draftName = ref('')
const draftDescription = ref('')
const draftEnv = ref('')
const draftCategory = ref('')
const draftPort = ref('')
const draftAgentUser = ref('')
const draftAgentPassword = ref('')
const clearAgentPassword = ref(false)
type DutyChoice = { label: string; action: 'primary' | 'backup' | 'leave' }

const dialog = ref<{
    title: string
    body: string
    confirmLabel: string
    danger: boolean
    busy: boolean
    onConfirm: () => void | Promise<void>
    choices?: DutyChoice[]
} | null>(null)
let refreshTimer: ReturnType<typeof setInterval> | null = null

const ip = computed(() => decodeURIComponent(String(route.params.ip || '')))
const title = computed(() => machine.value?.name || machine.value?.hostname || ip.value)
const flag = computed(() => FLAG_SRC[(machine.value?.category || '').trim().toLowerCase()] || '')

useHead({ title: computed(() => title.value || 'Machine') })

function barClass(percent: number | null, cpu = false) {
    if (percent == null) return ''
    if (cpu) {
        if (percent >= 100) return 'meter-fill--hot'
        if (percent >= 70) return 'meter-fill--warm'
        return ''
    }
    if (percent >= 90) return 'meter-fill--hot'
    if (percent >= 75) return 'meter-fill--warm'
    return ''
}

function volumeLabel(volume: MachineVolume | null | undefined) {
    return `${formatKb(volume?.used ?? null)} / ${formatKb(volume?.total ?? null)}`
}

function swapLabel(volume: MachineVolume | null | undefined) {
    if (!volume || volume.total == null) return '—'
    if (volume.total <= 0) return 'none'
    return volumeLabel(volume)
}

function cpuMeterLabel(card: MachineCard) {
    const state = card.reachable ? cpuStateLabel(card.cpu?.state) : ''
    return state ? `CPU · ${state}` : 'CPU'
}

function telegramHref(name: string) {
    const handle = name.trim().replace(/^@/, '')
    return handle ? `https://t.me/${handle}` : ''
}

function middleEllipsis(text: string, max = 200): string {
    if (text.length <= max) return text
    const keep = max - 1
    const head = Math.ceil(keep / 2)
    const tail = Math.floor(keep / 2)
    return `${text.slice(0, head)}…${text.slice(text.length - tail)}`
}

async function load() {
    try {
        const rows = await loadMachines(ip.value)
        if (rows[0]) {
            machine.value = rows[0]
            hasLoadError.value = false
        } else if (!machine.value) {
            hasLoadError.value = true
        }
    } catch {
        if (!machine.value) hasLoadError.value = true
    } finally {
        isLoading.value = false
    }
}

function closeDialog() {
    if (dialog.value?.busy) return
    dialog.value = null
}

function isMe(member: MachinePerson) {
    return accountId.value != null && member.id === accountId.value
}

const dutyOfficers = computed(() => machine.value?.team.filter((member) => member.on_duty) ?? [])
const dutyPrimary = computed(() => dutyOfficers.value.find((member) => member.duty_role === 'primary') ?? null)

function personName(member: MachinePerson) {
    return member.name || member.username || 'someone'
}

function dutyChoices(member: MachinePerson): DutyChoice[] {
    if (member.id == null) return []
    const me = isMe(member)
    const assigner = can('assign_machine_duty')
    const selfTake = me && can('take_machine_duty')
    const choices: DutyChoice[] = []
    if (!member.on_duty) {
        if (!member.can_take_duty) return []
        if (assigner) {
            choices.push({ label: 'Primary', action: 'primary' }, { label: 'Backup', action: 'backup' })
        } else if (selfTake) {
            if (dutyPrimary.value) choices.push({ label: 'Join as backup', action: 'backup' })
            choices.push({ label: 'Take primary duty', action: 'primary' })
        }
        return choices
    }
    if (member.duty_role === 'backup' && member.can_take_duty && (assigner || selfTake)) {
        choices.push({ label: me ? 'Take primary duty' : 'Make primary', action: 'primary' })
    }
    if (member.duty_role === 'primary' && assigner && dutyOfficers.value.length > 1) {
        choices.push({ label: 'Make backup', action: 'backup' })
    }
    if (assigner || me) choices.push({ label: me ? 'Leave duty' : 'Take off duty', action: 'leave' })
    return choices
}

function dutyOfficer(member: MachinePerson) {
    return machine.value?.duty?.officers.find((item) => item.user_id === member.id) ?? null
}

function dutyIconTitle(member: MachinePerson) {
    if (!member.on_duty) return 'Duty'
    return member.duty_role === 'primary' ? 'Primary duty' : 'Backup duty'
}

function askDuty(member: MachinePerson) {
    const current = machine.value
    const choices = dutyChoices(member)
    if (!current || dutyBusy.value || !choices.length) return
    dutyTarget.value = member
    const label = current.name || current.ip
    const primary = dutyPrimary.value
    const backups = dutyOfficers.value.filter((item) => item.duty_role === 'backup').map(personName)
    const now = primary || backups.length
        ? [
            primary ? `Primary: ${personName(primary)}.` : 'Nobody is primary.',
            backups.length ? `Backup: ${backups.join(', ')}.` : '',
        ].filter(Boolean).join(' ')
        : 'Nobody is on duty now.'
    const state = member.on_duty
        ? `${isMe(member) ? 'You are' : `${personName(member)} is`} on ${member.duty_role} duty for ${label}.`
        : `Choose duty for ${isMe(member) ? 'yourself' : personName(member)} on ${label}.`
    dialog.value = {
        title: isMe(member) ? 'Your duty' : `Duty for ${personName(member)}`,
        body: `${state} ${now} A new primary moves the current primary to backup.`,
        confirmLabel: '',
        danger: false,
        busy: false,
        onConfirm: () => {},
        choices,
    }
}

async function confirmDuty(choice: DutyChoice) {
    const current = machine.value
    const target = dutyTarget.value
    const pending = dialog.value
    if (!current || !target || target.id == null || !pending || dutyBusy.value) return
    pending.busy = true
    dutyBusy.value = true
    actionNote.value = ''
    const leaving = choice.action === 'leave'
    try {
        const response = await fetchAdmin(leaving ? '/machine/duty/clear' : '/machine/duty', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(leaving
                ? { ip: current.ip, user_id: target.id }
                : { ip: current.ip, user_id: target.id, role: choice.action }),
        })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) {
            throw new Error(json?.error?.message || `Error ${response.status}`)
        }
        const who = target.name || target.username || 'This person'
        const result = json?.result ?? {}
        const sent = result.notified ? 'A Telegram message was sent.' : 'No Telegram message was sent.'
        const promotedPerson = typeof result.promoted === 'number'
            ? current.team.find((item) => item.id === result.promoted)
            : undefined
        const promoted = typeof result.promoted === 'number' ? (promotedPerson ? personName(promotedPerson) : 'A backup') : ''
        actionNote.value = leaving
            ? (result.cleared === false
                ? `${who} was not on duty.`
                : `${who} is off duty. ${sent}${promoted ? ` ${promoted} is primary now.` : ''}`)
            : result.already
                ? `${who} is already on ${choice.action} duty.`
                : `${who} is on ${choice.action} duty. ${sent}`
        dialog.value = null
        dutyTarget.value = null
        await load()
    } catch (error) {
        dialog.value = null
        const message = error instanceof Error ? error.message : ''
        if (message) actionNote.value = message
        else showRequestFailed(leaving ? 'Could not leave duty' : 'Could not assign duty', error)
    } finally {
        dutyBusy.value = false
    }
}

function askReboot() {
    const current = machine.value
    if (!current || rebooting.value) return
    const label = current.name || current.ip
    dialog.value = {
        title: `Reboot ${label}?`,
        body: 'Services on this machine will stop until it comes back.',
        confirmLabel: 'Reboot',
        danger: true,
        busy: false,
        onConfirm: confirmReboot,
    }
}

async function confirmReboot() {
    const current = machine.value
    const pending = dialog.value
    if (!current || !pending || rebooting.value) return
    pending.busy = true
    rebooting.value = true
    actionNote.value = ''
    try {
        actionNote.value = await reboot(current.ip)
        dialog.value = null
    } catch (error) {
        dialog.value = null
        if (!(error instanceof Error) || !error.message) showRequestFailed('Failed to reboot machine', error)
    } finally {
        rebooting.value = false
    }
}

function startEdit() {
    const current = machine.value
    if (!current) return
    draftIp.value = current.ip
    draftName.value = current.name
    draftDescription.value = current.description
    draftEnv.value = current.env
    draftCategory.value = current.category
    draftPort.value = current.agent_port == null ? '' : String(current.agent_port)
    draftAgentUser.value = current.agent_username || ''
    draftAgentPassword.value = ''
    clearAgentPassword.value = false
    draftChecks.value = current.healthcheck_enabled !== false
    editing.value = true
}

function cancelEdit() {
    editing.value = false
    draftAgentPassword.value = ''
    clearAgentPassword.value = false
}

function statusLabel(card: MachineCard) {
    if (card.healthcheck_enabled === false) return 'Inactive'
    return card.reachable ? 'Online' : 'Unreachable'
}

function statusClass(card: MachineCard) {
    if (card.healthcheck_enabled === false) return 'badge--idle'
    return card.reachable ? 'badge--up' : 'badge--down'
}

async function toggleChecks() {
    const current = machine.value
    if (!current || togglingChecks.value) return
    const next = current.healthcheck_enabled === false
    togglingChecks.value = true
    actionNote.value = ''
    try {
        await saveMachine({
            original_ip: current.ip,
            ip: current.ip,
            name: current.name,
            description: current.description,
            env: current.env,
            category: current.category,
            agent_port: current.agent_port == null ? '' : String(current.agent_port),
            agent_username: current.agent_username,
            agent_password: '',
            healthcheck_enabled: next,
        })
        await load()
    } catch (error) {
        if (!(error instanceof Error) || !error.message) showRequestFailed('Could not update health checks', error)
    } finally {
        togglingChecks.value = false
    }
}

async function commitSave() {
    const current = machine.value
    if (!current || saving.value) return
    const nextIp = draftIp.value.trim()
    const port = Number(draftPort.value.trim())
    const previous = { ...current }
    const optimistic: MachineCard = {
        ...current,
        ip: nextIp,
        name: draftName.value.trim(),
        description: draftDescription.value.trim(),
        env: draftEnv.value.trim(),
        category: draftCategory.value.trim(),
        agent_port: Number.isFinite(port) ? port : null,
        agent_username: draftAgentUser.value.trim(),
        agent_password_set: clearAgentPassword.value
            ? false
            : (Boolean(draftAgentPassword.value) || current.agent_password_set),
        healthcheck_enabled: draftChecks.value,
    }
    rememberMachine(optimistic, current.ip)
    machine.value = optimistic
    saving.value = true
    if (dialog.value) dialog.value.busy = true
    try {
        await saveMachine({
            original_ip: current.ip,
            ip: nextIp,
            name: draftName.value.trim(),
            description: draftDescription.value.trim(),
            env: draftEnv.value.trim(),
            category: draftCategory.value.trim(),
            agent_port: draftPort.value.trim(),
            agent_username: draftAgentUser.value.trim(),
            agent_password: draftAgentPassword.value,
            clear_agent_password: clearAgentPassword.value,
            healthcheck_enabled: draftChecks.value,
        })
        editing.value = false
        draftAgentPassword.value = ''
        clearAgentPassword.value = false
        dialog.value = null
        if (nextIp !== previous.ip) {
            await router.push(`/machines/${encodeURIComponent(nextIp)}`)
            return
        }
        await load()
    } catch (error) {
        rememberMachine(previous, optimistic.ip)
        machine.value = previous
        dialog.value = null
        if (!(error instanceof Error) || !error.message) showRequestFailed('Failed to save machine', error)
    } finally {
        saving.value = false
    }
}

function requestSave() {
    const current = machine.value
    if (!current || saving.value) return
    const nextIp = draftIp.value.trim()
    if (!nextIp) return
    if (nextIp === current.ip) {
        void commitSave()
        return
    }
    dialog.value = {
        title: 'Change the address?',
        body: `Watching ${current.ip} will stop. This page will follow ${nextIp}.`,
        confirmLabel: 'Change address',
        danger: false,
        busy: false,
        onConfirm: commitSave,
    }
}

watch(ip, () => {
    teamEditing.value = false
    editing.value = false
    processesOpen.value = false
    memoryOpen.value = false
    networkOpen.value = false
    dialog.value = null
    const known = machineFromCache(ip.value)
    machine.value = known
    isLoading.value = !known
    hasLoadError.value = false
    load()
})

function onEscapeBack(event: KeyboardEvent) {
    if (event.key !== 'Escape' || editing.value || teamEditing.value) return
    if (dialog.value) {
        if (!dialog.value.busy) closeDialog()
        return
    }
    const target = event.target
    if (target instanceof HTMLElement) {
        const tag = target.tagName
        if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT' || target.isContentEditable) return
    }
    event.preventDefault()
    if (window.history.length > 1) router.back()
    else void navigateTo('/')
}

onMounted(() => {
    load()
    refreshTimer = setInterval(load, 60_000)
    window.addEventListener('keydown', onEscapeBack)
})

onBeforeUnmount(() => {
    if (refreshTimer) clearInterval(refreshTimer)
    window.removeEventListener('keydown', onEscapeBack)
})
</script>

<template>
    <div class="page">
        <div class="toolbar">
            <NuxtLink to="/machines" class="back">
                <MetaIcon name="arrow-left" />
                All machines
            </NuxtLink>
            <div v-if="machine" class="toolbar-actions">
                <template v-if="editing">
                    <button type="button" class="tool-btn tool-btn--save" :disabled="saving" @click="requestSave">
                        <MetaIcon name="check" />
                        save
                    </button>
                    <button type="button" class="tool-btn" :disabled="saving" @click="cancelEdit">
                        <MetaIcon name="x" />
                        cancel
                    </button>
                </template>
                <button v-else-if="can('user_cu')" type="button" class="tool-btn" @click="startEdit">
                    <MetaIcon name="pencil" />
                    edit
                </button>
            </div>
        </div>
        <p v-if="isLoading && !machine" class="note">Loading machine…</p>
        <p v-else-if="hasLoadError || !machine" class="note">This machine is not in the catalog.</p>
        <div v-else class="layout">
            <section class="main">
                <form v-if="editing" class="edit-form" @submit.prevent="requestSave">
                    <label class="field"><span>Name</span><input v-model="draftName" type="text" maxlength="200"></label>
                    <label class="field"><span>Address</span><input v-model="draftIp" type="text" required maxlength="200"></label>
                    <label class="field"><span>Description</span><textarea v-model="draftDescription" rows="3" maxlength="2000" /></label>
                    <label class="field"><span>Environment</span><input v-model="draftEnv" type="text" maxlength="40"></label>
                    <label class="field"><span>Category</span><input v-model="draftCategory" type="text" maxlength="40"></label>
                    <label class="field"><span>Agent port</span><input v-model="draftPort" type="text" inputmode="numeric" maxlength="5"></label>
                    <label class="field"><span>Agent login</span><input v-model="draftAgentUser" type="text" autocomplete="username" maxlength="200" placeholder="agent"></label>
                    <label class="field">
                        <span>Agent password</span>
                        <input
                            v-model="draftAgentPassword"
                            type="password"
                            autocomplete="new-password"
                            maxlength="500"
                            :disabled="clearAgentPassword"
                            :placeholder="machine.agent_password_set ? 'leave blank to keep' : 'default from control plane'"
                            @input="clearAgentPassword = false"
                        >
                    </label>
                    <label v-if="machine.agent_password_set" class="field field--check">
                        <input v-model="clearAgentPassword" type="checkbox" @change="draftAgentPassword = ''">
                        <span>Use the control-plane default password</span>
                    </label>
                    <label class="field field--check">
                        <input v-model="draftChecks" type="checkbox">
                        <span>Health checks. Off hides this machine from Health and stops contacting it.</span>
                    </label>
                </form>
                <template v-else>
                <div class="title-row">
                    <img v-if="flag" class="flag" :src="flag" alt="">
                    <h1>{{ title }}</h1>
                    <span class="badge" :class="statusClass(machine)">
                        {{ statusLabel(machine) }}
                    </span>
                </div>
                <p class="address">{{ machine.ip }}<template v-if="machine.hostname"> · {{ machine.hostname }}</template><template v-if="machine.sampled_at"> · sampled {{ machine.sampled_at.replace('T', ' ').slice(0, 16) }}</template></p>
                <p class="desc">{{ machine.description || 'No description yet.' }}</p>
                </template>
                <p v-if="machine.healthcheck_enabled === false" class="idle-note">
                    Health checks are off. This machine is not contacted and does not appear on Health.
                </p>
                <p v-else-if="!machine.reachable && machine.connection_error" class="error">{{ machine.connection_error }}</p>

                <template v-if="machine.healthcheck_enabled !== false">
                <div class="meters">
                    <div>
                        <div class="meter-label">
                            <span>Memory</span>
                            <span>{{ volumeLabel(machine.ram) }}</span>
                        </div>
                        <div class="meter-track">
                            <div class="meter-fill" :class="barClass(usedPercent(machine.ram))" :style="{ width: `${barWidth(usedPercent(machine.ram))}%` }" />
                        </div>
                    </div>
                    <div>
                        <div class="meter-label">
                            <span>Disk</span>
                            <span>{{ volumeLabel(machine.disk) }}</span>
                        </div>
                        <div class="meter-track">
                            <div class="meter-fill" :class="barClass(usedPercent(machine.disk))" :style="{ width: `${barWidth(usedPercent(machine.disk))}%` }" />
                        </div>
                    </div>
                    <div>
                        <div class="meter-label">
                            <span>{{ cpuMeterLabel(machine) }}</span>
                            <span>{{ machine.reachable ? formatCpu(machine.cpu?.percent) : '—' }}</span>
                        </div>
                        <div class="meter-track">
                            <div class="meter-fill" :class="barClass(machine.cpu?.percent ?? null, true)" :style="{ width: `${machine.reachable ? barWidth(machine.cpu?.percent ?? null) : 0}%` }" />
                        </div>
                    </div>
                    <div>
                        <div class="meter-label">
                            <span>Swap</span>
                            <span>{{ machine.reachable ? swapLabel(machine.swap) : '—' }}</span>
                        </div>
                        <div class="meter-track">
                            <div class="meter-fill" :class="barClass(usedPercent(machine.swap))" :style="{ width: `${machine.reachable ? barWidth(usedPercent(machine.swap)) : 0}%` }" />
                        </div>
                    </div>
                </div>

                <button type="button" class="fold" :aria-expanded="processesOpen" @click="processesOpen = !processesOpen">
                    <MetaIcon :name="processesOpen ? 'chevron-down' : 'chevron-right'" />
                    Busy processes
                    <span class="fold-count">{{ machine.processes.length }}</span>
                </button>
                <p v-if="processesOpen && !machine.processes.length" class="note">The agent did not report process load.</p>
                <table v-else-if="processesOpen" class="procs">
                    <thead>
                        <tr>
                            <th>Process</th>
                            <th>CPU</th>
                            <th>Memory</th>
                        </tr>
                    </thead>
                    <tbody>
                        <tr v-for="proc in machine.processes" :key="`${proc.pid}-${proc.command}`">
                            <td>
                                <strong class="proc-cmd" :title="proc.command">{{ middleEllipsis(proc.command) }}</strong>
                                <span>{{ proc.user }}<template v-if="proc.pid != null"> · {{ proc.pid }}</template></span>
                            </td>
                            <td>{{ proc.cpu_percent == null ? '—' : `${proc.cpu_percent}%` }}</td>
                            <td>{{ proc.mem_percent == null ? '—' : `${proc.mem_percent}%` }}</td>
                        </tr>
                    </tbody>
                </table>

                <button type="button" class="fold" :aria-expanded="memoryOpen" @click="memoryOpen = !memoryOpen">
                    <MetaIcon :name="memoryOpen ? 'chevron-down' : 'chevron-right'" />
                    Memory hogs
                    <span class="fold-count">{{ machine.memory_hogs?.length ?? 0 }}</span>
                </button>
                <p v-if="memoryOpen && !(machine.memory_hogs?.length)" class="note">The agent did not report memory use.</p>
                <table v-else-if="memoryOpen" class="procs">
                    <thead>
                        <tr>
                            <th>Process</th>
                            <th>Memory</th>
                            <th>CPU</th>
                        </tr>
                    </thead>
                    <tbody>
                        <tr v-for="proc in machine.memory_hogs || []" :key="`mem-${proc.pid}-${proc.command}`">
                            <td>
                                <strong class="proc-cmd" :title="proc.command">{{ middleEllipsis(proc.command) }}</strong>
                                <span>{{ proc.user }}<template v-if="proc.pid != null"> · {{ proc.pid }}</template></span>
                            </td>
                            <td>{{ proc.mem_percent == null ? '—' : `${proc.mem_percent}%` }}</td>
                            <td>{{ proc.cpu_percent == null ? '—' : `${proc.cpu_percent}%` }}</td>
                        </tr>
                    </tbody>
                </table>

                <button type="button" class="fold" :aria-expanded="networkOpen" @click="networkOpen = !networkOpen">
                    <MetaIcon :name="networkOpen ? 'chevron-down' : 'chevron-right'" />
                    Network
                    <span class="fold-count">{{ machine.connections?.length ?? 0 }}</span>
                </button>
                <p v-if="networkOpen" class="note net-line">
                    Since boot · {{ formatBytes(machine.network?.rx_bytes ?? null) }} in · {{ formatBytes(machine.network?.tx_bytes ?? null) }} out
                </p>
                <p v-if="networkOpen && !(machine.connections?.length)" class="note">The agent did not report open connections.</p>
                <table v-else-if="networkOpen" class="procs">
                    <thead>
                        <tr>
                            <th>Process</th>
                            <th>Connections</th>
                        </tr>
                    </thead>
                    <tbody>
                        <tr v-for="link in machine.connections || []" :key="`net-${link.pid}-${link.command}`">
                            <td>
                                <strong class="proc-cmd" :title="link.command">{{ link.command }}</strong>
                                <span v-if="link.pid != null">{{ link.pid }}</span>
                            </td>
                            <td>{{ link.connections ?? '—' }}</td>
                        </tr>
                    </tbody>
                </table>
                </template>
            </section>

            <aside class="side">
                <h2>Machine</h2>
                <dl>
                    <div><dt>Environment</dt><dd>{{ machine.env || '—' }}</dd></div>
                    <div><dt>Category</dt><dd>{{ machine.category || '—' }}</dd></div>
                    <div><dt>Agent port</dt><dd>{{ machine.agent_port ?? '—' }}</dd></div>
                    <div><dt>Agent login</dt><dd>{{ machine.agent_username || 'default' }}</dd></div>
                    <div><dt>Agent password</dt><dd>{{ machine.agent_password_set ? 'custom' : 'default' }}</dd></div>
                    <div><dt>Uptime</dt><dd>{{ formatUptime(machine.cpu?.uptime_seconds ?? null) }}</dd></div>
                    <div><dt>CPU</dt><dd>{{ machine.cpu?.model || '—' }}</dd></div>
                    <div><dt>Cores</dt><dd>{{ machine.cpu?.cores ?? '—' }}</dd></div>
                    <div><dt>CPU load</dt><dd>{{ machine.reachable ? formatCpu(machine.cpu?.percent) : '—' }}</dd></div>
                    <div><dt>Load 1 / 5 / 15</dt><dd>{{ formatLoad(machine.cpu?.load) }}</dd></div>
                    <div><dt>State</dt><dd>{{ cpuStateLabel(machine.cpu?.state) || machine.cpu?.state || '—' }}</dd></div>
                    <div><dt>Temperature</dt><dd>{{ machine.cpu?.temperature_c && machine.cpu.temperature_c !== 'unknown' ? `${machine.cpu.temperature_c} °C` : '—' }}</dd></div>
                    <div><dt>Processes</dt><dd>{{ machine.cpu?.processes ?? '—' }}</dd></div>
                </dl>

                <h2>Actions</h2>
                <button
                    v-if="can('user_cu')"
                    type="button"
                    class="checks"
                    :disabled="togglingChecks"
                    @click="toggleChecks"
                >
                    {{ togglingChecks ? 'Saving…' : (machine.healthcheck_enabled === false ? 'Resume health checks' : 'Stop health checks') }}
                </button>
                <button
                    v-if="can('machine_operator')"
                    type="button"
                    class="reboot"
                    :disabled="rebooting"
                    @click="askReboot"
                >
                    {{ rebooting ? 'Rebooting…' : 'Reboot' }}
                </button>
                <p v-else class="note">Reboot needs the machine operator permission.</p>
                <p v-if="actionNote" class="note">{{ actionNote }}</p>
            </aside>

            <section class="team">
                <h2 class="team-heading">
                    <span>Team</span>
                    <button
                        v-if="can('edit_service_teams')"
                        type="button"
                        class="team-edit"
                        @click="teamEditing = !teamEditing"
                    >
                        <MetaIcon :name="teamEditing ? 'check' : 'pencil'" />
                        {{ teamEditing ? 'done' : 'edit' }}
                    </button>
                </h2>
                <MachineTeamEditor
                    v-if="teamEditing && can('edit_service_teams')"
                    :ip="machine.ip"
                    @changed="load()"
                />
                <template v-else>
                    <p v-if="!machine.team.length" class="note">No one is assigned to this machine.</p>
                    <p v-else-if="!dutyOfficers.length && !machine.duty?.officers?.length" class="note">Nobody is on duty.</p>
                    <article v-for="member in machine.team" :key="`${member.id}-${member.username}`" class="member">
                        <button
                            v-if="dutyChoices(member).length"
                            type="button"
                            class="duty"
                            :class="{ 'duty--on': member.on_duty, 'duty--backup': member.duty_role === 'backup' }"
                            :title="dutyIconTitle(member)"
                            :aria-label="isMe(member) ? 'Your duty' : `Duty for ${personName(member)}`"
                            @click="askDuty(member)"
                        >
                            <MetaIcon name="duty" />
                        </button>
                        <span
                            v-else-if="member.on_duty"
                            class="duty duty--on duty--static"
                            :class="{ 'duty--backup': member.duty_role === 'backup' }"
                            :title="dutyIconTitle(member)"
                            :aria-label="dutyIconTitle(member)"
                        >
                            <MetaIcon name="duty" />
                        </span>
                        <div class="member-head">
                            <UserAvatar v-if="member.id != null" :user-id="member.id" :has-avatar="member.has_avatar" />
                            <div>
                                <p class="member-name">
                                    {{ member.name || member.username || '—' }}
                                    <span v-if="member.duty_role === 'primary'" class="duty-crown" title="Primary duty" aria-label="Primary duty">👑</span>
                                </p>
                                <p v-if="member.username" class="member-line">{{ member.username }}</p>
                            </div>
                        </div>
                        <p v-if="member.on_duty" class="member-line">
                            <MetaIcon name="clock" />
                            <span>
                                {{ member.duty_role === 'backup' ? 'backup duty' : 'primary duty' }}<span v-if="dutyOfficer(member)?.since"> since {{ dutyOfficer(member)?.since }}</span><span v-if="dutyOfficer(member)?.assigned_by"> · {{ dutyOfficer(member)?.assigned_by }}</span>
                            </span>
                        </p>
                        <p v-if="member.role" class="member-line">
                            <MetaIcon name="user" />
                            {{ member.role }}
                        </p>
                        <p v-if="member.email" class="member-line">
                            <MetaIcon name="mail" />
                            <a :href="`mailto:${member.email}`">{{ member.email }}</a>
                        </p>
                        <p v-if="telegramHref(member.telegram_username)" class="member-line">
                            <MetaIcon name="telegram" />
                            <a :href="telegramHref(member.telegram_username)" target="_blank" rel="noopener">{{ member.telegram_username }}</a>
                        </p>
                    </article>
                </template>
            </section>
        </div>
        <div v-if="dialog" class="modal-overlay" @click.self="closeDialog">
            <div class="modal" role="dialog" aria-modal="true" :aria-label="dialog.title">
                <h2>{{ dialog.title }}</h2>
                <p>{{ dialog.body }}</p>
                <div class="modal-actions">
                    <button type="button" class="tool-btn" :disabled="dialog.busy" @click="closeDialog">Cancel</button>
                    <template v-if="dialog.choices">
                        <button
                            v-for="choice in dialog.choices"
                            :key="choice.action"
                            type="button"
                            class="tool-btn"
                            :class="choice.action === 'leave' ? 'tool-btn--danger' : 'tool-btn--save'"
                            :disabled="dialog.busy"
                            @click="confirmDuty(choice)"
                        >
                            <template v-if="choice.action === 'primary'">👑 </template>{{ choice.label }}
                        </button>
                    </template>
                    <button
                        v-else
                        type="button"
                        class="tool-btn"
                        :class="dialog.danger ? 'tool-btn--danger' : 'tool-btn--save'"
                        :disabled="dialog.busy"
                        @click="dialog.onConfirm()"
                    >
                        {{ dialog.confirmLabel }}
                    </button>
                </div>
            </div>
        </div>
    </div>
</template>

<style scoped>
.page {
    max-width: 1080px;
    margin: 0 auto;
    padding: 2rem;
}

.toolbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 0.8rem;
}

.toolbar-actions {
    display: flex;
    align-items: center;
    gap: 0.45rem;
}

.back {
    display: inline-flex;
    align-items: center;
    gap: 0.35rem;
    color: var(--gray);
    font-size: 0.85rem;
    text-decoration: none;
}

.tool-btn {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    padding: 0.35rem 0.7rem;
    font-family: inherit;
    font-size: 0.8125rem;
    font-weight: 300;
    color: var(--dark);
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.16);
    border-radius: 8px;
    cursor: pointer;
}

.tool-btn:hover:not(:disabled) {
    background: #f4fbf3;
    border-color: #b7dfb4;
}

.tool-btn:disabled {
    opacity: 0.55;
    cursor: default;
}

.tool-btn--save:hover:not(:disabled) {
    background: #1f63c9;
    border-color: #1f63c9;
}

.tool-btn--danger:hover:not(:disabled) {
    background: #c04e3e;
    border-color: #c04e3e;
}

.tool-btn--save {
    color: #fff;
    background: #2a6fdb;
    border-color: #2a6fdb;
}

.tool-btn--danger {
    color: #fff;
    background: #d15b4a;
    border-color: #d15b4a;
}

.edit-form {
    display: grid;
    gap: 0.65rem;
    max-width: 36rem;
}

.field {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    font-size: 0.75rem;
    font-weight: 300;
    color: var(--gray);
}

.field--check {
    flex-direction: row;
    align-items: center;
    gap: 0.45rem;
}

.field--check input {
    width: auto;
}

.field input,
.field textarea {
    width: 100%;
    box-sizing: border-box;
    padding: 0.4rem 0.55rem;
    font-family: inherit;
    font-size: 0.875rem;
    font-weight: 300;
    color: var(--dark);
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.16);
    border-radius: 8px;
}

.fold {
    display: flex;
    align-items: center;
    gap: 0.35rem;
    width: 100%;
    margin: 1.3rem 0 0.55rem;
    padding: 0;
    font-family: inherit;
    font-size: 0.95rem;
    font-weight: 500;
    color: var(--dark);
    background: transparent;
    border: 0;
    cursor: pointer;
    text-align: left;
}

.fold-count {
    margin-left: 0.15rem;
    color: var(--gray);
    font-size: 0.8rem;
    font-weight: 300;
}

.title-row {
    display: flex;
    align-items: center;
    gap: 0.6rem;
}

h1 {
    margin: 0;
    font-size: 1.7rem;
    font-weight: 400;
}

h2 {
    margin: 1.3rem 0 0.55rem;
    font-size: 0.95rem;
    font-weight: 500;
}

.flag {
    width: 1.4rem;
    height: 1rem;
    object-fit: cover;
    border-radius: 2px;
}

.address,
.desc,
.note,
.error,
.member-line,
dd {
    color: var(--gray);
    font-weight: 200;
}

.address {
    margin: 0.25rem 0 0;
    font-size: 0.85rem;
}

.desc {
    margin: 0.7rem 0 0;
    max-width: 42rem;
    line-height: 1.45;
}

.error {
    margin: 0.6rem 0 0;
    color: #a33b2e;
    font-size: 0.85rem;
}

.layout {
    display: grid;
    grid-template-columns: minmax(0, 1.4fr) minmax(14rem, 0.75fr) minmax(14rem, 0.8fr);
    gap: 1.5rem;
    align-items: start;
}

.badge {
    margin-left: auto;
    padding: 0.18rem 0.5rem;
    border-radius: 999px;
    font-size: 0.75rem;
}

.badge--up {
    background: #e7f7e4;
    color: #217a22;
}

.badge--down {
    background: #f8ecea;
    color: #a33b2e;
}

.badge--idle {
    background: #f1f1f1;
    color: #6b6b6b;
}

.idle-note {
    margin: 0.7rem 0 0;
    max-width: 42rem;
    color: var(--gray);
}

.checks {
    display: block;
    width: 100%;
    margin-bottom: 0.55rem;
    border: 1px solid rgba(0, 0, 0, 0.14);
    border-radius: 10px;
    background: #fff;
    color: inherit;
    padding: 0.55rem 0.9rem;
    font: inherit;
    cursor: pointer;
}

.checks:hover:not(:disabled) {
    background: #f4fbf3;
    border-color: #b7dfb4;
}

.checks:disabled {
    opacity: 0.6;
    cursor: default;
}

.meters {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 0.75rem 1.25rem;
    margin-top: 1.1rem;
}

.net-line {
    margin: 0 0 0.7rem;
}

.meter-label {
    display: flex;
    justify-content: space-between;
    font-size: 0.78rem;
    color: var(--gray);
}

.meter-track {
    height: 0.45rem;
    margin-top: 0.28rem;
    border-radius: 999px;
    background: rgba(0, 0, 0, 0.06);
    overflow: hidden;
}

.meter-fill {
    height: 100%;
    background: #3cae3a;
}

.meter-fill--warm { background: #d39a2d; }
.meter-fill--hot { background: #d15b4a; }

.procs {
    width: 100%;
    border-collapse: collapse;
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.1);
    border-radius: 12px;
    overflow: hidden;
}

.procs th,
.procs td {
    padding: 0.55rem 0.7rem;
    text-align: left;
    vertical-align: top;
    border-bottom: 1px solid rgba(0, 0, 0, 0.06);
    font-size: 0.82rem;
}

.procs th {
    font-weight: 400;
    color: var(--gray);
}

.procs td strong,
.procs td span {
    display: block;
}

.proc-cmd {
    overflow-wrap: anywhere;
    font-weight: 500;
}

.procs td span {
    color: var(--gray);
    font-weight: 200;
}

.side,
.team {
    min-width: 0;
}

dl {
    margin: 0;
}

dl div {
    display: flex;
    align-items: baseline;
    justify-content: space-between;
    gap: 0.75rem;
    padding: 0.4rem 0;
    border-bottom: 1px solid rgba(0, 0, 0, 0.06);
}

dt {
    flex: 0 1 auto;
    font-size: 0.72rem;
    text-transform: uppercase;
    letter-spacing: 0.02em;
    color: var(--gray);
    font-weight: 300;
}

dd {
    margin: 0;
    min-width: 0;
    font-size: 0.88rem;
    text-align: right;
    overflow-wrap: anywhere;
}

.team-heading {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
}

.team-edit {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    padding: 0.15rem 0.55rem;
    font-family: inherit;
    font-size: 0.75rem;
    font-weight: 300;
    color: var(--dark);
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.16);
    border-radius: 8px;
    cursor: pointer;
}

.team-edit:hover {
    background: #f4fbf3;
    border-color: #b7dfb4;
}

.reboot {
    border: 0;
    border-radius: 10px;
    background: #d15b4a;
    color: #fff;
    padding: 0.55rem 0.9rem;
    font: inherit;
    cursor: pointer;
}

.reboot:disabled {
    opacity: 0.6;
    cursor: default;
}

.member-head {
    display: flex;
    align-items: center;
    gap: 0.65rem;
    padding-right: 1.8rem;
}

.member {
    position: relative;
    margin-top: 0.7rem;
    padding: 0.8rem 0.85rem;
    border: 1px solid rgba(0, 0, 0, 0.12);
    border-radius: 12px;
    background: #fff;
}

.duty {
    position: absolute;
    top: 0.55rem;
    right: 0.55rem;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 1.7rem;
    height: 1.7rem;
    padding: 0;
    color: #9aa0a6;
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.16);
    border-radius: 999px;
    cursor: pointer;
}

.duty--on {
    color: #c4840a;
    background: #fff6df;
    border-color: #e0b15a;
    box-shadow: 0 0 0 3px rgba(224, 177, 90, 0.45);
}

.duty--static {
    cursor: default;
}

.duty--on.duty--backup {
    box-shadow: none;
}

.duty-crown {
    margin-left: 0.3rem;
    font-size: 0.95em;
}

.member-name {
    margin: 0;
    font-weight: 500;
}

.member-line {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    margin: 0.28rem 0 0;
    font-size: 0.82rem;
}

.member a {
    color: inherit;
}

.modal-overlay {
    position: fixed;
    inset: 0;
    z-index: 40;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 1.5rem;
    background: rgba(20, 24, 20, 0.35);
}

.modal {
    width: min(26rem, 100%);
    padding: 1.15rem 1.2rem 1rem;
    background: #fff;
    border-radius: 16px;
    box-shadow: 0 18px 50px rgba(0, 0, 0, 0.18);
}

.modal h2 {
    margin: 0;
    font-size: 1.05rem;
    font-weight: 500;
}

.modal p {
    margin: 0.55rem 0 0;
    color: var(--gray);
    font-size: 0.9rem;
    font-weight: 300;
    line-height: 1.45;
}

.modal-actions {
    display: flex;
    justify-content: flex-end;
    gap: 0.45rem;
    margin-top: 1rem;
}

@media (max-width: 1000px) {
    .layout {
        grid-template-columns: 1fr;
    }
}
</style>
