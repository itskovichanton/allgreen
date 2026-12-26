<script setup lang="ts">
import { isPlaceholderRepo, type InfoSyncMode, type ServiceAction, type ServiceContact, type ServiceDetail, type ServiceWorkgroup, type TeamMemberCard } from '~/composables/useServiceDetail'

const route = useRoute()
const router = useRouter()
const serviceName = computed(() => decodeURIComponent(String(route.params.name ?? '')))
const machine = computed(() => {
    const raw = route.query.machine
    const value = Array.isArray(raw) ? raw[0] : raw
    return decodeURIComponent(String(value ?? '')).trim()
})
const { detail, files, links, contacts, workgroups, downloading, syncing, isLoading, isRefreshing, hasLoadError, notFound, pendingAction, load, runAction, downloadFile, saveInfo, saveLinks, saveContacts, saveWorkgroups, syncInfo, setHealthcheck, ensureCatalog } = useServiceDetail(serviceName, machine)
const headerChrome = useHeaderChrome()
const { can, accountId } = useAccess()
const { fetchAdmin } = useAdminApi()
const { showRequestFailed } = useToast()

const editing = ref(false)
const teamEditing = ref(false)
const openingTeam = ref(false)
const saving = ref(false)
const togglingChecks = ref(false)
const draftTitle = ref('')
const draftDescription = ref('')
const draftRepo = ref('')
const draftTags = ref('')
const draftLongread = ref('')
const draftLinks = ref<{ title: string; url: string }[]>([])
const linksModal = ref(false)
const modalLinks = ref<{ title: string; url: string }[]>([])
const linksError = ref('')
const draftContacts = ref<ServiceContact[]>([])
const contactsModal = ref(false)
const modalContacts = ref<ServiceContact[]>([])
const contactsError = ref('')
const draftWorkgroups = ref<ServiceWorkgroup[]>([])
const workgroupsModal = ref(false)
const modalWorkgroups = ref<ServiceWorkgroup[]>([])
const workgroupsError = ref('')
const syncDialog = ref(false)
const syncNote = ref('')
const { formatDateTime } = useFormatTime()
const lastSynced = computed(() => {
    const raw = detail.value?.infoSyncedAt ?? ''
    const date = raw ? new Date(raw) : null
    return date && !Number.isNaN(date.getTime()) ? formatDateTime(date) : ''
})
type DutyChoice = { label: string; action: 'primary' | 'backup' | 'leave' }

const dutyBusy = ref(false)
const dutyNote = ref('')
const dutyTarget = ref<TeamMemberCard | null>(null)
const dutyDialog = ref<{ title: string; body: string; choices: DutyChoice[]; busy: boolean } | null>(null)
const actionDialog = ref<ServiceAction | null>(null)

const ACTION_COPY: Record<ServiceAction, { title: string; confirm: string }> = {
    restart: { title: 'Restart this service?', confirm: 'Restart' },
    stop: { title: 'Stop this service?', confirm: 'Stop' },
    start: { title: 'Start this service?', confirm: 'Start' },
}

const actionDialogBody = computed(() => {
    const action = actionDialog.value
    const current = detail.value
    if (!action || !current) return ''
    const where = current.machine ? ` on ${current.machine}` : ''
    if (action === 'restart') return `${current.title}${where} will stop and start again. It will be briefly unavailable.`
    if (action === 'stop') return `${current.title}${where} will stay stopped until it is started again.`
    return `${current.title}${where} will start.`
})

function cloneLinks(items: { title: string; url: string }[]) {
    return items.map((item) => ({ title: item.title, url: item.url }))
}

function cloneContacts(items: ServiceContact[]) {
    return items.map((item) => ({ name: item.name, description: item.description, telegram: item.telegram }))
}

function cloneWorkgroups(items: ServiceWorkgroup[]) {
    return items.map((item) => ({ title: item.title, telegram: item.telegram }))
}

function startEdit() {
    const current = detail.value
    if (!current) return
    draftTitle.value = current.title
    draftDescription.value = current.description
    draftRepo.value = isPlaceholderRepo(current.repoUrl) ? '' : current.repoUrl
    draftTags.value = current.tags
    draftLongread.value = current.longread
    draftLinks.value = cloneLinks(links.value)
    draftContacts.value = cloneContacts(contacts.value)
    draftWorkgroups.value = cloneWorkgroups(workgroups.value)
    linksModal.value = false
    contactsModal.value = false
    workgroupsModal.value = false
    editing.value = true
}

function openLinksModal() {
    modalLinks.value = cloneLinks(draftLinks.value)
    linksError.value = ''
    linksModal.value = true
}

function closeLinksModal() {
    linksModal.value = false
    linksError.value = ''
}

function addLink() {
    modalLinks.value.push({ title: '', url: '' })
}

function removeLink(index: number) {
    modalLinks.value.splice(index, 1)
}

function applyLinksModal() {
    const cleaned = modalLinks.value
        .map((item) => ({ title: item.title.trim(), url: item.url.trim() }))
        .filter((item) => item.title || item.url)
    if (cleaned.some((item) => !item.title || !item.url)) {
        linksError.value = 'Each link needs a title and a URL'
        return
    }
    if (cleaned.some((item) => !/^https?:\/\//i.test(item.url))) {
        linksError.value = 'A link URL must start with http:// or https://'
        return
    }
    draftLinks.value = cleaned
    closeLinksModal()
}

function openContactsModal() {
    modalContacts.value = cloneContacts(draftContacts.value)
    contactsError.value = ''
    contactsModal.value = true
}

function closeContactsModal() {
    contactsModal.value = false
    contactsError.value = ''
}

function addContact() {
    modalContacts.value.push({ name: '', description: '', telegram: '' })
}

function removeContact(index: number) {
    modalContacts.value.splice(index, 1)
}

function applyContactsModal() {
    const cleaned = modalContacts.value
        .map((item) => ({
            name: item.name.trim(),
            description: item.description.trim(),
            telegram: item.telegram.trim().replace(/^@+/, ''),
        }))
        .filter((item) => item.name || item.description || item.telegram)
    if (cleaned.some((item) => !item.name)) {
        contactsError.value = 'Each contact needs a name'
        return
    }
    draftContacts.value = cleaned
    closeContactsModal()
}

function openWorkgroupsModal() {
    modalWorkgroups.value = cloneWorkgroups(draftWorkgroups.value)
    workgroupsError.value = ''
    workgroupsModal.value = true
}

function closeWorkgroupsModal() {
    workgroupsModal.value = false
    workgroupsError.value = ''
}

function addWorkgroup() {
    modalWorkgroups.value.push({ title: '', telegram: '' })
}

function removeWorkgroup(index: number) {
    modalWorkgroups.value.splice(index, 1)
}

function applyWorkgroupsModal() {
    const cleaned = modalWorkgroups.value
        .map((item) => ({ title: item.title.trim(), telegram: item.telegram.trim() }))
        .filter((item) => item.title || item.telegram)
    if (cleaned.some((item) => !item.title)) {
        workgroupsError.value = 'Each workgroup needs a title'
        return
    }
    draftWorkgroups.value = cleaned
    closeWorkgroupsModal()
}

function cancelEdit() {
    linksModal.value = false
    contactsModal.value = false
    workgroupsModal.value = false
    editing.value = false
}

function openSyncDialog() {
    if (!detail.value || syncing.value) return
    syncNote.value = ''
    syncDialog.value = true
}

function closeSyncDialog() {
    if (syncing.value) return
    syncDialog.value = false
}

function syncSummary(result: Record<string, unknown>): string {
    const parts: string[] = []
    const updated = Array.isArray(result.updated) ? result.updated.map(String) : []
    const skipped = Array.isArray(result.skipped) ? result.skipped.map(String) : []
    if (result.created === true) parts.push('The card was created.')
    parts.push(updated.length ? `Updated: ${updated.join(', ')}.` : 'No card fields changed.')
    if (skipped.length) parts.push(`Kept because another service uses the value: ${skipped.join(', ')}.`)
    for (const label of ['links', 'contacts', 'workgroups']) {
        const row = result[label] as { added?: number; removed?: number } | undefined
        if (!row || (!row.added && !row.removed)) continue
        parts.push(`${label}: ${row.added ?? 0} added, ${row.removed ?? 0} removed.`)
    }
    const filesRow = result.files as { listed?: boolean; copied?: number; removed?: number; failed?: number } | undefined
    if (filesRow?.listed === false) parts.push('The service publishes no file list.')
    else if (filesRow) {
        parts.push(`Files: ${filesRow.copied ?? 0} copied, ${filesRow.removed ?? 0} removed${filesRow.failed ? `, ${filesRow.failed} failed` : ''}.`)
    }
    return parts.join(' ')
}

async function confirmSync(mode: InfoSyncMode) {
    if (syncing.value) return
    const result = await syncInfo(mode)
    if (!result) return
    syncDialog.value = false
    syncNote.value = syncSummary(result)
}

function askAction(action: ServiceAction) {
    if (!detail.value || pendingAction.value) return
    actionDialog.value = action
}

function closeActionDialog() {
    if (pendingAction.value) return
    actionDialog.value = null
}

async function confirmAction() {
    const action = actionDialog.value
    if (!action || pendingAction.value) return
    await runAction(action)
    actionDialog.value = null
}

async function toggleChecks() {
    const current = detail.value
    if (!current || togglingChecks.value) return
    togglingChecks.value = true
    try {
        await setHealthcheck(current.healthcheckEnabled === false)
    } catch (e) {
        if (e instanceof Error && (e.message === 'access-denied' || e.name === 'HandledApiError')) return
    } finally {
        togglingChecks.value = false
    }
}

function isMe(member: TeamMemberCard) {
    return accountId.value != null && member.userId === accountId.value
}

const dutyOfficers = computed(() => detail.value?.team.filter((member) => member.onDuty) ?? [])
const dutyPrimary = computed(() => dutyOfficers.value.find((member) => member.dutyRole === 'primary') ?? null)

function dutyChoices(member: TeamMemberCard): DutyChoice[] {
    if (member.userId == null) return []
    const me = isMe(member)
    const assigner = can('assign_service_duty')
    const selfTake = me && can('take_service_duty')
    const choices: DutyChoice[] = []
    if (!member.onDuty) {
        if (!member.canTakeDuty) return []
        if (assigner) {
            choices.push({ label: 'Primary', action: 'primary' }, { label: 'Backup', action: 'backup' })
        } else if (selfTake) {
            if (dutyPrimary.value) choices.push({ label: 'Join as backup', action: 'backup' })
            choices.push({ label: 'Take primary duty', action: 'primary' })
        }
        return choices
    }
    if (member.dutyRole === 'backup' && member.canTakeDuty && (assigner || selfTake)) {
        choices.push({ label: me ? 'Take primary duty' : 'Make primary', action: 'primary' })
    }
    if (member.dutyRole === 'primary' && assigner && dutyOfficers.value.length > 1) {
        choices.push({ label: 'Make backup', action: 'backup' })
    }
    if (assigner || me) choices.push({ label: me ? 'Leave duty' : 'Take off duty', action: 'leave' })
    return choices
}

function dutyOfficer(member: TeamMemberCard) {
    return detail.value?.duty?.officers.find((item) => item.userId === member.userId) ?? null
}

function dutyIconTitle(member: TeamMemberCard) {
    if (!member.onDuty) return 'Duty'
    return member.dutyRole === 'primary' ? 'Primary duty' : 'Backup duty'
}

function closeDutyDialog() {
    if (dutyDialog.value?.busy) return
    dutyDialog.value = null
}

function askDuty(member: TeamMemberCard) {
    const current = detail.value
    const choices = dutyChoices(member)
    if (!current || dutyBusy.value || !choices.length) return
    dutyTarget.value = member
    const who = isMe(member) ? 'You' : (member.name || 'This person')
    const primary = dutyPrimary.value
    const backups = dutyOfficers.value.filter((item) => item.dutyRole === 'backup').map((item) => item.name || 'someone')
    const now = primary || backups.length
        ? [
            primary ? `Primary: ${primary.name || 'someone'}.` : 'Nobody is primary.',
            backups.length ? `Backup: ${backups.join(', ')}.` : '',
        ].filter(Boolean).join(' ')
        : 'Nobody is on duty now.'
    const state = member.onDuty
        ? `${who} ${isMe(member) ? 'are' : 'is'} on ${member.dutyRole} duty for ${current.title}.`
        : `Choose duty for ${isMe(member) ? 'yourself' : (member.name || 'this person')} on ${current.title}.`
    dutyDialog.value = {
        title: isMe(member) ? 'Your duty' : `Duty for ${member.name || 'this person'}`,
        body: `${state} ${now} A new primary moves the current primary to backup.`,
        choices,
        busy: false,
    }
}

async function confirmDuty(choice: DutyChoice) {
    const current = detail.value
    const target = dutyTarget.value
    const pending = dutyDialog.value
    if (!current?.serviceId || !target || target.userId == null || !pending || dutyBusy.value) return
    pending.busy = true
    dutyBusy.value = true
    dutyNote.value = ''
    const leaving = choice.action === 'leave'
    try {
        const response = await fetchAdmin(leaving ? '/service/duty/clear' : '/service/duty', {
            method: 'POST',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify(leaving
                ? { service_id: current.serviceId, user_id: target.userId }
                : { service_id: current.serviceId, user_id: target.userId, role: choice.action }),
        })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) {
            throw new Error(json?.error?.message || `Error ${response.status}`)
        }
        const who = target.name || 'This person'
        const result = json?.result ?? {}
        const sent = result.notified ? 'A Telegram message was sent.' : 'No Telegram message was sent.'
        const promoted = typeof result.promoted === 'number'
            ? current.team.find((item) => item.userId === result.promoted)?.name || 'A backup'
            : ''
        dutyNote.value = leaving
            ? (result.cleared === false
                ? `${who} was not on duty.`
                : `${who} is off duty. ${sent}${promoted ? ` ${promoted} is primary now.` : ''}`)
            : result.already
                ? `${who} is already on ${choice.action} duty.`
                : `${who} is on ${choice.action} duty. ${sent}`
        dutyDialog.value = null
        dutyTarget.value = null
        await load()
    } catch (error) {
        dutyDialog.value = null
        const message = error instanceof Error ? error.message : ''
        if (message) dutyNote.value = message
        else showRequestFailed(leaving ? 'Could not leave duty' : 'Could not assign duty', error)
    } finally {
        dutyBusy.value = false
    }
}

async function toggleTeam() {
    if (teamEditing.value) {
        teamEditing.value = false
        return
    }
    if (!detail.value || openingTeam.value) return
    openingTeam.value = true
    try {
        if (!detail.value.serviceId) await ensureCatalog()
        if (detail.value?.serviceId) teamEditing.value = true
    } catch (e) {
        if (e instanceof Error && (e.message === 'access-denied' || e.name === 'HandledApiError')) return
    } finally {
        openingTeam.value = false
    }
}

async function saveEdit() {
    if (saving.value) return
    saving.value = true
    try {
        const keptRepo = detail.value && isPlaceholderRepo(detail.value.repoUrl) ? detail.value.repoUrl : ''
        await saveInfo({
            title: draftTitle.value,
            description: draftDescription.value,
            repoUrl: draftRepo.value.trim() || keptRepo,
            longread: draftLongread.value,
            tags: draftTags.value,
        })
        await saveLinks(draftLinks.value)
        await saveContacts(draftContacts.value)
        await saveWorkgroups(draftWorkgroups.value)
        editing.value = false
    } catch (e) {
        if (e instanceof Error && (e.message === 'access-denied' || e.name === 'HandledApiError')) return
    } finally {
        saving.value = false
    }
}

useHead(computed(() => ({
    title: detail.value?.title || serviceName.value || 'Service',
})))

watch([serviceName, machine], () => {
    editing.value = false
    syncNote.value = ''
    load()
}, { immediate: true })

watchEffect(() => {
    const refreshing = isLoading.value || isRefreshing.value
    headerChrome.showStatus = true
    headerChrome.isLoading = refreshing
    headerChrome.hasLoadError = hasLoadError.value
    headerChrome.statusText = refreshing ? 'Refreshing...' : '—'
})

const teamScrollEl = ref<HTMLElement | null>(null)
const readmeEl = ref<HTMLElement | null>(null)

function fitTeamScroll() {
    const el = teamScrollEl.value
    if (!el) return
    if (window.matchMedia('(max-width: 1100px)').matches) {
        el.style.maxHeight = '70dvh'
        return
    }
    const top = el.getBoundingClientRect().top + window.scrollY
    const height = Math.max(160, Math.floor(window.innerHeight - top - 16))
    el.style.maxHeight = `${height}px`
}

function fitReadme() {
    const el = readmeEl.value
    if (!el) return
    const top = el.getBoundingClientRect().top
    const side = el.closest('.layout')?.querySelector('.side')
    const sideBottom = side?.getBoundingClientRect().bottom ?? window.innerHeight - 16
    const bottom = Math.min(window.innerHeight - 16, Math.max(sideBottom, top + 220))
    el.style.height = `${Math.max(220, Math.floor(bottom - top))}px`
}

function scheduleFit() {
    nextTick(() => requestAnimationFrame(() => {
        fitTeamScroll()
        fitReadme()
    }))
}

watch([detail, editing], scheduleFit)

function onEscapeBack(event: KeyboardEvent) {
    if (event.key !== 'Escape') return
    if (linksModal.value) {
        event.preventDefault()
        closeLinksModal()
        return
    }
    if (contactsModal.value) {
        event.preventDefault()
        closeContactsModal()
        return
    }
    if (workgroupsModal.value) {
        event.preventDefault()
        closeWorkgroupsModal()
        return
    }
    if (syncDialog.value) {
        event.preventDefault()
        closeSyncDialog()
        return
    }
    if (editing.value || teamEditing.value) return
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
    scheduleFit()
    window.addEventListener('resize', scheduleFit)
    window.addEventListener('keydown', onEscapeBack)
})
onUnmounted(() => {
    headerChrome.showStatus = false
    window.removeEventListener('resize', scheduleFit)
    window.removeEventListener('keydown', onEscapeBack)
})

const flag = computed(() => flagEmoji(detail.value?.categoryCode ?? ''))
const statusKind = computed(() => {
    if (detail.value?.listening === true) return 'listen'
    if (detail.value?.listening === false) return 'down'
    return 'unknown'
})

function hrefOf(url: string): string {
    return /^https?:\/\//i.test(url) ? url : ''
}

function mailHref(email: string): string {
    return `mailto:${email.trim()}`
}

function phoneHref(contact: string): string {
    const number = contact.replace(/[^\d+]/g, '')
    return number ? `tel:${number}` : ''
}

function telegramHref(username: string): string {
    const handle = username.trim().replace(/^@+/, '')
    return handle ? `https://t.me/${encodeURIComponent(handle)}` : ''
}

function flagEmoji(code: string): string {
    const normalized = code.trim().toUpperCase()
    if (!/^[A-Z]{2}$/.test(normalized)) return ''
    return String.fromCodePoint(...[...normalized].map((char) => 0x1f1e6 + char.charCodeAt(0) - 65))
}

function show(item: ServiceDetail | null): item is ServiceDetail {
    return Boolean(item)
}
</script>

<template>
    <main class="page">
        <div class="toolbar">
            <NuxtLink to="/service-info" class="back">← back to list</NuxtLink>
            <div class="toolbar-actions">
                <template v-if="editing">
                    <button type="button" class="refresh-btn refresh-btn--save" :disabled="saving" @click="saveEdit">
                        <span v-if="saving" class="spinner" aria-hidden="true" />
                        <MetaIcon v-else name="check" />
                        save
                    </button>
                    <button type="button" class="refresh-btn" :disabled="saving" @click="cancelEdit">
                        <MetaIcon name="x" />
                        cancel
                    </button>
                </template>
                <button
                    v-else-if="can('service_edit') && detail"
                    type="button"
                    class="refresh-btn"
                    @click="startEdit"
                >
                    <MetaIcon name="pencil" />
                    edit
                </button>
                <button
                    v-if="!editing && can('service_edit') && detail"
                    type="button"
                    class="refresh-btn sync-btn"
                    :disabled="!!syncing"
                    @click="openSyncDialog"
                >
                    <span v-if="syncing" class="spinner" aria-hidden="true" />
                    <MetaIcon v-else name="sync" />
                    sync
                </button>
                <button
                    type="button"
                    class="refresh-btn"
                    :disabled="isLoading || isRefreshing"
                    @click="load()"
                >
                    <span v-if="isRefreshing" class="spinner" aria-hidden="true" />
                    <MetaIcon v-else name="restart" />
                    refresh
                </button>
            </div>
        </div>

        <p v-if="isLoading && !detail" class="state">Loading...</p>
        <p v-else-if="notFound" class="state">Service not found</p>
        <p v-else-if="hasLoadError && !detail" class="state">Failed to load service</p>

        <div v-else-if="show(detail)" class="layout">
            <section class="main">
                <template v-if="editing">
                    <label class="field">
                        <span>Title</span>
                        <input v-model="draftTitle" type="text" maxlength="200">
                    </label>
                    <label class="field">
                        <span>Short description</span>
                        <textarea v-model="draftDescription" rows="3" maxlength="2000" />
                    </label>
                    <label class="field">
                        <span>Repository</span>
                        <input v-model="draftRepo" type="text" maxlength="500">
                    </label>
                    <label class="field">
                        <span>Tags</span>
                        <input v-model="draftTags" type="text" placeholder="example, python, counter">
                    </label>
                </template>
                <template v-else>
                <div class="title-row">
                    <span v-if="flag" class="flag" aria-hidden="true">{{ flag }}</span>
                    <h1 class="title">
                        {{ detail.title }}
                        <span v-if="detail.displayName" class="tech-name">({{ detail.displayName }})</span>
                    </h1>
                    <span v-if="detail.healthcheckEnabled === false" class="badge badge--idle">Inactive</span>
                </div>

                <p v-if="detail.healthcheckEnabled === false" class="idle-note">
                    Health checks are off. This service is not checked and does not appear on Health.
                </p>
                <p v-if="detail.description" class="line">
                    <MetaIcon name="doc" />
                    <span>{{ detail.description }}</span>
                </p>
                </template>
                <p v-if="!editing && detail.repoUrl && !isPlaceholderRepo(detail.repoUrl)" class="line">
                    <MetaIcon name="git" />
                    <a
                        v-if="hrefOf(detail.repoUrl)"
                        class="text-link"
                        :href="detail.repoUrl"
                        target="_blank"
                        rel="noopener noreferrer"
                    >{{ detail.repoUrl }}</a>
                    <span v-else>{{ detail.repoUrl }}</span>
                </p>

                <p v-if="syncNote && !editing" class="line sync-note">
                    <MetaIcon name="sync" />
                    <span>{{ syncNote }}</span>
                </p>

                <div v-if="files.length || editing || links.length || contacts.length || workgroups.length" class="materials">
                    <div v-if="files.length" class="files">
                        <h2 class="side-title">Files</h2>
                        <p v-for="file in files" :key="file.name" class="line">
                            <MetaIcon name="doc" />
                            <button
                                type="button"
                                class="text-link file-link"
                                :title="file.title ? file.name : undefined"
                                :disabled="downloading === file.name"
                                @click="downloadFile(file.name)"
                            >
                                {{ file.title || file.name }}
                            </button>
                        </p>
                    </div>

                    <div v-if="editing || links.length" class="service-links">
                        <h2 class="side-title">Links</h2>
                        <button v-if="editing" type="button" class="link-open" @click="openLinksModal">Edit</button>
                        <template v-else>
                            <p v-for="item in links" :key="item.url + item.title" class="line">
                                <MetaIcon name="link" />
                                <a
                                    class="text-link"
                                    :href="item.url"
                                    target="_blank"
                                    rel="noopener noreferrer"
                                >{{ item.title }}</a>
                            </p>
                        </template>
                    </div>

                    <div v-if="editing || contacts.length" class="service-contacts">
                        <h2 class="side-title">Contacts</h2>
                        <button v-if="editing" type="button" class="link-open" @click="openContactsModal">Edit</button>
                        <template v-else>
                            <div v-for="(item, index) in contacts" :key="`${item.name}-${item.telegram}-${index}`" class="contact">
                                <p class="line">
                                    <MetaIcon name="user" />
                                    <span class="contact-name">{{ item.name }}</span>
                                </p>
                                <p v-if="item.description" class="line contact-line contact-indent">{{ item.description }}</p>
                                <p v-if="item.telegram && telegramHref(item.telegram)" class="line contact-line">
                                    <MetaIcon name="telegram" />
                                    <a
                                        class="text-link"
                                        :href="telegramHref(item.telegram)"
                                        target="_blank"
                                        rel="noopener noreferrer"
                                    >@{{ item.telegram.replace(/^@+/, '') }}</a>
                                </p>
                            </div>
                        </template>
                    </div>

                    <div v-if="editing || workgroups.length" class="service-workgroups">
                        <h2 class="side-title">Workgroups</h2>
                        <button v-if="editing" type="button" class="link-open" @click="openWorkgroupsModal">Edit</button>
                        <template v-else>
                            <div v-for="(item, index) in workgroups" :key="`${item.title}-${index}`" class="contact">
                                <p class="line">
                                    <MetaIcon name="users" />
                                    <span class="contact-name">{{ item.title }}</span>
                                </p>
                                <p v-if="item.telegram" class="line contact-line">
                                    <MetaIcon name="telegram" />
                                    <span>{{ item.telegram }}</span>
                                </p>
                            </div>
                        </template>
                    </div>
                </div>

                <div v-if="editing || detail.longread" ref="readmeEl" class="readme">
                    <template v-if="editing">
                        <p class="editor-hint">Markdown. <code>**bold**</code>, lists, tables, <code>![caption](/media/picture.png)</code>, and a <code>mermaid</code> block for diagrams.</p>
                        <textarea v-model="draftLongread" class="editor-input" spellcheck="false" />
                        <ServiceArticle :source="draftLongread" />
                    </template>
                    <ServiceArticle v-else :source="detail.longread" />
                </div>
            </section>

            <aside class="side">
                <h2 class="side-title">Info</h2>
                <p v-if="detail.env" class="line">
                    <MetaIcon name="layers" />
                    <span>environment: {{ detail.env }}</span>
                </p>
                <p v-if="detail.serviceType" class="line">
                    <MetaIcon name="box" />
                    <span>deployed as: {{ detail.serviceType }}</span>
                </p>
                <p v-if="detail.author" class="line">
                    <MetaIcon name="user" />
                    <span>author: {{ detail.author }}</span>
                </p>
                <p v-if="detail.group" class="line">
                    <MetaIcon name="tag" />
                    <span>group: {{ detail.group }}</span>
                </p>
                <p v-if="detail.category" class="line">
                    <MetaIcon name="tag" />
                    <span>category: {{ detail.category }}</span>
                </p>
                <p v-if="!editing && detail.tags" class="line">
                    <MetaIcon name="tag" />
                    <span>tags: {{ detail.tags }}</span>
                </p>
                <p v-if="detail.createdAt" class="line">
                    <MetaIcon name="calendar" />
                    <span>created: {{ detail.createdAt }}</span>
                </p>
                <p v-if="detail.systemdName" class="line">
                    <MetaIcon name="gear" />
                    <span class="break">OS unit: {{ detail.systemdName }}</span>
                </p>
                <p v-if="detail.machine || detail.machineName" class="line">
                    <MetaIcon name="server" />
                    <span>
                        machine:
                        <template v-if="detail.machineName && detail.machineName !== detail.machine">{{ detail.machineName }}</template>
                        <template v-if="detail.machineName && detail.machineName !== detail.machine && detail.machine"> · </template>
                        <NuxtLink v-if="detail.machine" class="text-link" :to="`/machines/${encodeURIComponent(detail.machine)}`">{{ detail.machine }}</NuxtLink>
                    </span>
                </p>
                <p v-if="detail.adminUrl" class="line">
                    <MetaIcon name="link" />
                    <span>
                        admin:
                        <a
                            v-if="hrefOf(detail.adminUrl)"
                            class="text-link"
                            :href="detail.adminUrl"
                            target="_blank"
                            rel="noopener noreferrer"
                        >{{ detail.adminUrl }}</a>
                        <template v-else>{{ detail.adminUrl }}</template>
                    </span>
                </p>
                <p v-if="detail.sentryUrl" class="line">
                    <MetaIcon name="sentry" />
                    <a class="text-link" :href="detail.sentryUrl" target="_blank" rel="noopener noreferrer">sentry</a>
                </p>

                <template v-if="can('user_cu')">
                <h2 class="side-title">Health</h2>
                <button
                    type="button"
                    class="action-btn checks"
                    :class="detail.healthcheckEnabled === false ? 'action-btn--restart' : 'action-btn--pause'"
                    :disabled="togglingChecks || !detail.systemdName"
                    @click="toggleChecks"
                >
                    <span v-if="togglingChecks" class="spinner" aria-hidden="true" />
                    {{ togglingChecks ? 'Saving…' : (detail.healthcheckEnabled === false ? 'Resume health checks' : 'Stop health checks') }}
                </button>
                </template>

                <template v-if="can('service_actions')">
                <h2 class="side-title">Actions</h2>
                <div class="action-buttons">
                    <button
                        type="button"
                        class="action-btn action-btn--restart"
                        :disabled="!!pendingAction"
                        @click="askAction('restart')"
                    >
                        <span v-if="pendingAction === 'restart'" class="spinner" aria-hidden="true" />
                        <MetaIcon v-else name="restart" />
                        restart
                    </button>
                    <button
                        type="button"
                        class="action-btn action-btn--stop"
                        :disabled="!!pendingAction"
                        @click="askAction('stop')"
                    >
                        <span v-if="pendingAction === 'stop'" class="spinner" aria-hidden="true" />
                        <MetaIcon v-else name="stop" />
                        stop
                    </button>
                    <button
                        type="button"
                        class="action-btn action-btn--start"
                        :disabled="!!pendingAction"
                        @click="askAction('start')"
                    >
                        <span v-if="pendingAction === 'start'" class="spinner" aria-hidden="true" />
                        <MetaIcon v-else name="play" />
                        start
                    </button>
                </div>
                </template>

                <h2 class="side-title">Runtime</h2>
                <p class="line">
                    <MetaIcon name="hash" />
                    <span>pid: {{ detail.pid || '—' }}</span>
                </p>
                <p class="line">
                    <MetaIcon name="clock" />
                    <span>started: {{ detail.lastStart || '—' }}</span>
                </p>
                <p class="line">
                    <MetaIcon name="activity" />
                    <span>status: {{ detail.runStatus || '—' }}</span>
                </p>
                <p class="line">
                    <MetaIcon name="play" />
                    <span>active: {{ detail.runActive || '—' }}</span>
                </p>
                <p class="line">
                    <MetaIcon name="gauge" />
                    <span>load: {{ detail.runLoad || '—' }}</span>
                </p>
                <p class="line">
                    <MetaIcon name="plug" />
                    <span>port: {{ detail.port || '—' }}</span>
                    <span class="port-dot" :class="`port-dot--${statusKind}`" />
                    <span class="port-status" :class="`port-status--${statusKind}`">{{ detail.portStatus || '—' }}</span>
                </p>
            </aside>

            <aside class="team">
                <h2 class="side-title team-heading">
                    <span>Team</span>
                    <button
                        v-if="can('edit_service_teams')"
                        type="button"
                        class="team-edit"
                        :disabled="openingTeam"
                        @click="toggleTeam"
                    >
                        <MetaIcon :name="teamEditing ? 'check' : 'pencil'" />
                        {{ openingTeam ? 'saving' : (teamEditing ? 'done' : 'edit') }}
                    </button>
                </h2>
                <div ref="teamScrollEl" class="team-scroll">
                <ServiceTeamEditor
                    v-if="teamEditing && can('edit_service_teams') && detail.serviceId"
                    :service-id="detail.serviceId"
                    @changed="load()"
                />
                <template v-else>
                <p v-if="detail.teamLoaded && !detail.team.length" class="team-empty">No members. Machine duty covers this service.</p>
                <p v-else-if="detail.teamLoaded && !dutyOfficers.length && !detail.duty?.officers?.length" class="team-empty">Nobody is on duty. Until someone takes it, the machine duty officers receive these alerts.</p>
                <p v-if="dutyNote" class="team-empty">{{ dutyNote }}</p>
                <article
                    v-for="(member, index) in detail.team"
                    :key="`${member.userId}-${member.name}-${index}`"
                    class="member"
                >
                    <button
                        v-if="dutyChoices(member).length"
                        type="button"
                        class="duty"
                        :class="{ 'duty--on': member.onDuty, 'duty--backup': member.dutyRole === 'backup' }"
                        :title="dutyIconTitle(member)"
                        :aria-label="isMe(member) ? 'Your duty' : `Duty for ${member.name}`"
                        @click="askDuty(member)"
                    >
                        <MetaIcon name="duty" />
                    </button>
                    <span
                        v-else-if="member.onDuty"
                        class="duty duty--on duty--static"
                        :class="{ 'duty--backup': member.dutyRole === 'backup' }"
                        :title="dutyIconTitle(member)"
                        :aria-label="dutyIconTitle(member)"
                    >
                        <MetaIcon name="duty" />
                    </span>
                    <div class="member-head">
                        <UserAvatar v-if="member.userId != null" :user-id="member.userId" :has-avatar="member.hasAvatar" />
                        <p class="member-name">
                            <span>{{ member.name || '—' }}</span>
                            <span v-if="member.dutyRole === 'primary'" class="duty-crown" title="Primary duty" aria-label="Primary duty">👑</span>
                        </p>
                    </div>
                    <p v-if="member.onDuty" class="member-line">
                        <MetaIcon name="clock" />
                        <span>
                            {{ member.dutyRole === 'backup' ? 'backup duty' : 'primary duty' }}<span v-if="dutyOfficer(member)?.since"> since {{ dutyOfficer(member)?.since }}</span><span v-if="dutyOfficer(member)?.assignedBy"> · {{ dutyOfficer(member)?.assignedBy }}</span>
                        </span>
                    </p>
                    <p v-if="member.role" class="member-line">
                        <MetaIcon name="user" />
                        {{ member.role }}
                    </p>
                    <p v-if="member.serviceRole" class="member-line">
                        <MetaIcon name="gear" />
                        {{ member.serviceRole }}
                    </p>
                    <p v-if="member.email" class="member-line">
                        <MetaIcon name="mail" />
                        <a class="text-link" :href="mailHref(member.email)">{{ member.email }}</a>
                    </p>
                    <p v-if="member.additionalContact && phoneHref(member.additionalContact)" class="member-line">
                        <MetaIcon name="phone" />
                        <a class="text-link" :href="phoneHref(member.additionalContact)">{{ member.additionalContact }}</a>
                    </p>
                    <p v-if="member.telegramUsername && telegramHref(member.telegramUsername)" class="member-line">
                        <MetaIcon name="telegram" />
                        <a
                            class="text-link"
                            :href="telegramHref(member.telegramUsername)"
                            target="_blank"
                            rel="noopener noreferrer"
                        >{{ member.telegramUsername }}</a>
                    </p>
                </article>
                </template>
                </div>
            </aside>
        </div>

        <div v-if="linksModal" class="links-overlay" @click.self="closeLinksModal">
            <div class="links-modal" role="dialog" aria-modal="true" aria-label="Links">
                <h2>Links</h2>
                <p v-if="!modalLinks.length" class="links-empty">No links yet.</p>
                <div v-for="(item, index) in modalLinks" :key="index" class="link-card">
                    <label>
                        <span>Title</span>
                        <input v-model="item.title" type="text" maxlength="200" placeholder="Discussion">
                    </label>
                    <label>
                        <span>URL</span>
                        <input v-model="item.url" type="text" maxlength="2000" placeholder="https://">
                    </label>
                    <button type="button" class="link-remove" @click="removeLink(index)">Remove</button>
                </div>
                <button type="button" class="link-add" @click="addLink">Add link</button>
                <p v-if="linksError" class="links-error">{{ linksError }}</p>
                <div class="links-actions">
                    <button type="button" class="refresh-btn" @click="closeLinksModal">Cancel</button>
                    <button type="button" class="refresh-btn refresh-btn--save" @click="applyLinksModal">Done</button>
                </div>
            </div>
        </div>
        <div v-if="contactsModal" class="links-overlay" @click.self="closeContactsModal">
            <div class="links-modal" role="dialog" aria-modal="true" aria-label="Contacts">
                <h2>Contacts</h2>
                <p class="links-empty">People to ask about this service. They do not need an Allgreen account.</p>
                <p v-if="!modalContacts.length" class="links-empty">No contacts yet.</p>
                <div v-for="(item, index) in modalContacts" :key="index" class="link-card">
                    <label>
                        <span>Name</span>
                        <input v-model="item.name" type="text" maxlength="200" placeholder="Jane Doe">
                    </label>
                    <label>
                        <span>What to ask them about</span>
                        <input v-model="item.description" type="text" maxlength="2000" placeholder="API questions">
                    </label>
                    <label>
                        <span>Telegram</span>
                        <input v-model="item.telegram" type="text" maxlength="200" placeholder="username">
                    </label>
                    <button type="button" class="link-remove" @click="removeContact(index)">Remove</button>
                </div>
                <button type="button" class="link-add" @click="addContact">Add contact</button>
                <p v-if="contactsError" class="links-error">{{ contactsError }}</p>
                <div class="links-actions">
                    <button type="button" class="refresh-btn" @click="closeContactsModal">Cancel</button>
                    <button type="button" class="refresh-btn refresh-btn--save" @click="applyContactsModal">Done</button>
                </div>
            </div>
        </div>
        <div v-if="workgroupsModal" class="links-overlay" @click.self="closeWorkgroupsModal">
            <div class="links-modal" role="dialog" aria-modal="true" aria-label="Workgroups">
                <h2>Workgroups</h2>
                <p v-if="!modalWorkgroups.length" class="links-empty">No workgroups yet.</p>
                <div v-for="(item, index) in modalWorkgroups" :key="index" class="link-card">
                    <label>
                        <span>Title</span>
                        <input v-model="item.title" type="text" maxlength="200" placeholder="Support chat">
                    </label>
                    <label>
                        <span>Telegram group</span>
                        <input v-model="item.telegram" type="text" maxlength="200" placeholder="Group name">
                    </label>
                    <button type="button" class="link-remove" @click="removeWorkgroup(index)">Remove</button>
                </div>
                <button type="button" class="link-add" @click="addWorkgroup">Add workgroup</button>
                <p v-if="workgroupsError" class="links-error">{{ workgroupsError }}</p>
                <div class="links-actions">
                    <button type="button" class="refresh-btn" @click="closeWorkgroupsModal">Cancel</button>
                    <button type="button" class="refresh-btn refresh-btn--save" @click="applyWorkgroupsModal">Done</button>
                </div>
            </div>
        </div>
        <div v-if="syncDialog" class="modal-overlay" @click.self="closeSyncDialog">
            <div class="modal sync-modal" role="dialog" aria-modal="true" aria-label="Sync from info.yml">
                <h2>Sync from info.yml</h2>
                <p>
                    Allgreen reads <code>allgreen/info.yml</code> from the running service
                    <template v-if="detail">{{ detail.serviceName }}</template>
                    and its published files.
                    <template v-if="lastSynced"> Last synced {{ lastSynced }}.</template>
                    <template v-else> This card was never synced.</template>
                </p>
                <p><strong>Soft sync</strong> fills only empty fields. It adds new links, contacts, and workgroups and keeps the ones missing from info.yml. New or changed files are copied to storage, and extra stored files stay.</p>
                <p><strong>Hard sync</strong> overwrites filled fields with the values in info.yml. Links, contacts, and workgroups are replaced with the ones in info.yml. Files are mirrored, and stored files the service no longer publishes are removed.</p>
                <div class="modal-actions">
                    <button type="button" class="refresh-btn" :disabled="!!syncing" @click="closeSyncDialog">Cancel</button>
                    <button type="button" class="refresh-btn refresh-btn--save" :disabled="!!syncing" @click="confirmSync('soft')">
                        <span v-if="syncing === 'soft'" class="spinner" aria-hidden="true" />
                        Soft sync
                    </button>
                    <button type="button" class="refresh-btn refresh-btn--danger" :disabled="!!syncing" @click="confirmSync('hard')">
                        <span v-if="syncing === 'hard'" class="spinner" aria-hidden="true" />
                        Hard sync
                    </button>
                </div>
            </div>
        </div>
        <div v-if="actionDialog" class="modal-overlay" @click.self="closeActionDialog">
            <div class="modal" role="dialog" aria-modal="true" :aria-label="ACTION_COPY[actionDialog].title">
                <h2>{{ ACTION_COPY[actionDialog].title }}</h2>
                <p>{{ actionDialogBody }}</p>
                <div class="modal-actions">
                    <button type="button" class="refresh-btn" :disabled="!!pendingAction" @click="closeActionDialog">Cancel</button>
                    <button
                        type="button"
                        class="refresh-btn"
                        :class="actionDialog === 'stop' ? 'refresh-btn--danger' : 'refresh-btn--save'"
                        :disabled="!!pendingAction"
                        @click="confirmAction"
                    >
                        {{ pendingAction ? 'Working…' : ACTION_COPY[actionDialog].confirm }}
                    </button>
                </div>
            </div>
        </div>
        <div v-if="dutyDialog" class="modal-overlay" @click.self="closeDutyDialog">
            <div class="modal" role="dialog" aria-modal="true" :aria-label="dutyDialog.title">
                <h2>{{ dutyDialog.title }}</h2>
                <p>{{ dutyDialog.body }}</p>
                <div class="modal-actions">
                    <button type="button" class="refresh-btn" :disabled="dutyDialog.busy" @click="closeDutyDialog">Cancel</button>
                    <button
                        v-for="choice in dutyDialog.choices"
                        :key="choice.action"
                        type="button"
                        class="refresh-btn"
                        :class="choice.action === 'leave' ? 'refresh-btn--danger' : 'refresh-btn--save'"
                        :disabled="dutyDialog.busy"
                        @click="confirmDuty(choice)"
                    >
                        <template v-if="choice.action === 'primary'">👑 </template>{{ choice.label }}
                    </button>
                </div>
            </div>
        </div>
    </main>
</template>

<style scoped>
.page {
    max-width: 1180px;
    margin: 0 auto;
    padding: 1.25rem 2rem 2.5rem;
}

.toolbar {
    position: sticky;
    top: 0;
    z-index: 2;
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 1rem;
    padding-bottom: 0.35rem;
    background: #fff;
}

.toolbar-actions {
    display: flex;
    align-items: center;
    gap: 0.5rem;
}

.back {
    display: inline-block;
    font-size: 0.8125rem;
    font-weight: 300;
    color: #2a6fdb;
    text-decoration: none;
}

.refresh-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 0.35rem;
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

.refresh-btn:hover:not(:disabled) {
    background: #f4fbf3;
    border-color: #b7dfb4;
}

.refresh-btn:disabled {
    opacity: 0.55;
    cursor: default;
}

.refresh-btn--save {
    color: #fff;
    background: #2a6fdb;
    border-color: #2a6fdb;
}

.refresh-btn--save:hover:not(:disabled) {
    background: #1f63c9;
    border-color: #1f63c9;
}

.refresh-btn--danger {
    color: #fff;
    background: #d15b4a;
    border-color: #d15b4a;
}

.refresh-btn--danger:hover:not(:disabled) {
    background: #c04e3e;
    border-color: #c04e3e;
}

.back:hover {
    color: #1d4fa8;
}

.state {
    margin: 2rem 0 0;
    text-align: center;
    font-size: 0.875rem;
    font-weight: 300;
    color: var(--gray);
}

.layout {
    display: grid;
    grid-template-columns: minmax(0, 1.35fr) minmax(15rem, 0.85fr) minmax(14rem, 0.8fr);
    gap: 1.75rem;
    align-items: start;
}

.main {
    min-width: 0;
}

.readme {
    min-width: 0;
    margin-top: 0.85rem;
    overflow: auto;
    border: 1px solid rgba(0, 0, 0, 0.1);
    border-radius: 12px;
    background: #fff;
}

.readme :deep(.longread) {
    border: 0;
    border-radius: 0;
}

.title-row {
    display: flex;
    align-items: center;
    gap: 0.45rem;
}

.badge {
    margin-left: auto;
    padding: 0.12rem 0.45rem;
    border-radius: 999px;
    font-size: 0.72rem;
    white-space: nowrap;
}

.badge--idle {
    background: #f1f1f1;
    color: #6b6b6b;
}

.idle-note {
    margin: 0.7rem 0 0;
    color: var(--gray);
}

.checks {
    display: flex;
    width: 100%;
    margin-top: 0.35rem;
}

.flag {
    font-size: 1.15rem;
    line-height: 1;
}

.title {
    margin: 0;
    font-size: 1.15rem;
    font-weight: 400;
    color: var(--dark);
}

.tech-name {
    margin-left: 0.35rem;
    font-size: 0.8125rem;
    font-weight: 200;
    color: var(--gray);
}

.line {
    display: flex;
    align-items: flex-start;
    gap: 0.45rem;
    margin: 0.55rem 0 0;
    font-size: 0.8125rem;
    font-weight: 200;
    color: var(--gray);
    line-height: 1.4;
}

.text-link {
    color: #2a6fdb;
    font-weight: 300;
    text-decoration: none;
    word-break: break-all;
}

.text-link:hover {
    color: #1d4fa8;
    text-decoration: underline;
}

.materials {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(14rem, 1fr));
    gap: 1.5rem;
    align-items: start;
    margin-top: 1rem;
}

.files,
.service-links,
.service-contacts,
.service-workgroups {
    min-width: 0;
    margin-top: 0;
}

.contact + .contact {
    margin-top: 0.35rem;
}

.contact-name {
    font-weight: 300;
    color: var(--dark);
    overflow-wrap: anywhere;
}

.contact-line {
    margin-top: 0.2rem;
    overflow-wrap: anywhere;
}

.contact-indent {
    padding-left: calc(14px + 0.45rem);
}

.sync-note {
    margin-top: 0.85rem;
}

.sync-modal {
    width: min(32rem, 100%);
}

.sync-modal code {
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 0.8rem;
}

.sync-modal strong {
    font-weight: 500;
    color: var(--dark);
}

.refresh-btn--save .spinner,
.refresh-btn--danger .spinner {
    border-color: rgba(255, 255, 255, 0.35);
    border-top-color: #fff;
}

.link-open {
    margin-top: 0.55rem;
    padding: 0.35rem 0.75rem;
    font-family: inherit;
    font-size: 0.8125rem;
    font-weight: 300;
    color: var(--dark);
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.16);
    border-radius: 8px;
    cursor: pointer;
}

.link-open:hover {
    border-color: rgba(0, 0, 0, 0.32);
}

.links-overlay {
    position: fixed;
    inset: 0;
    z-index: 80;
    display: flex;
    align-items: center;
    justify-content: center;
    padding: 1.5rem;
    background: rgba(20, 24, 20, 0.35);
}

.links-modal {
    box-sizing: border-box;
    width: min(36rem, 100%);
    max-height: min(80vh, 40rem);
    overflow: auto;
    padding: 1.15rem 1.25rem 1rem;
    background: #fff;
    border-radius: 16px;
    box-shadow: 0 18px 50px rgba(0, 0, 0, 0.18);
}

.links-modal h2 {
    margin: 0;
    font-size: 1.05rem;
    font-weight: 500;
}

.links-empty {
    margin: 0.8rem 0 0;
    color: var(--gray);
    font-size: 0.8125rem;
    font-weight: 300;
}

.link-card {
    display: flex;
    flex-direction: column;
    gap: 0.45rem;
    margin-top: 0.85rem;
    padding-top: 0.85rem;
    border-top: 1px solid rgba(0, 0, 0, 0.08);
}

.link-card label {
    display: flex;
    flex-direction: column;
    gap: 0.25rem;
    min-width: 0;
    font-size: 0.75rem;
    font-weight: 300;
    color: var(--gray);
}

.link-card input {
    box-sizing: border-box;
    width: 100%;
    min-width: 0;
    max-width: 100%;
    padding: 0.5rem 0.65rem;
    font-family: inherit;
    font-size: 0.875rem;
    font-weight: 300;
    color: var(--dark);
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.16);
    border-radius: 8px;
}

.link-remove,
.link-add {
    align-self: flex-start;
    padding: 0;
    border: 0;
    background: none;
    font: inherit;
    font-size: 0.8125rem;
    font-weight: 300;
    color: #2a6fdb;
    cursor: pointer;
}

.link-add {
    margin-top: 0.9rem;
}

.link-remove:hover,
.link-add:hover {
    color: #1d4fa8;
    text-decoration: underline;
}

.links-error {
    margin: 0.75rem 0 0;
    color: #e85c4a;
    font-size: 0.8125rem;
    font-weight: 300;
}

.links-actions {
    display: flex;
    justify-content: flex-end;
    gap: 0.5rem;
    margin-top: 1rem;
}

.file-link {
    padding: 0;
    border: 0;
    background: none;
    font: inherit;
    text-align: left;
    cursor: pointer;
}

.file-link:disabled {
    opacity: 0.55;
    cursor: default;
}

.break {
    word-break: break-all;
}


.field {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
    margin-top: 0.7rem;
    font-size: 0.75rem;
    font-weight: 300;
    color: var(--gray);
}

.field input,
.field textarea,
.editor-input {
    width: 100%;
    padding: 0.45rem 0.6rem;
    font-family: inherit;
    font-size: 0.8125rem;
    font-weight: 300;
    color: var(--dark);
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.16);
    border-radius: 8px;
}

.editor-hint {
    margin: 0.85rem 0.9rem 0;
    font-size: 0.75rem;
    font-weight: 200;
    color: var(--gray);
}

.editor-hint code {
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 0.7rem;
}

.editor-input {
    display: block;
    box-sizing: border-box;
    width: calc(100% - 1.8rem);
    min-height: 14rem;
    margin: 0.65rem 0.9rem 0;
    resize: vertical;
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 0.75rem;
    line-height: 1.45;
}

.action-btn--quiet {
    color: var(--gray);
}

.side-title {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    margin: 1.15rem 0 0.15rem;
    padding-bottom: 0.3rem;
    border-bottom: 1px solid rgba(0, 0, 0, 0.12);
    font-size: 0.95rem;
    font-weight: 400;
    color: var(--dark);
}

.side-title:first-child {
    margin-top: 0;
}

.team-heading {
    justify-content: space-between;
}

.team-edit {
    display: inline-flex;
    align-items: center;
    gap: 0.3rem;
    margin-left: auto;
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

.action-buttons {
    display: flex;
    gap: 0.5rem;
    margin-top: 0.65rem;
}

.action-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 0.35rem;
    min-width: 5.5rem;
    padding: 0.4rem 0.75rem;
    font-family: inherit;
    font-size: 0.8125rem;
    font-weight: 300;
    color: var(--dark);
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.16);
    border-radius: 8px;
    cursor: pointer;
}

.action-btn:hover:not(:disabled) {
    background: #f4fbf3;
    border-color: #b7dfb4;
}

.action-btn:disabled {
    opacity: 0.55;
    cursor: default;
}

.action-btn--restart {
    color: #fff;
    background: #3d9a4a;
    border-color: #3d9a4a;
}

.action-btn--restart:hover:not(:disabled) {
    background: #2f7d3b;
    border-color: #2f7d3b;
}

.action-btn--stop {
    color: #fff;
    background: #d15b4a;
    border-color: #d15b4a;
}

.action-btn--stop:hover:not(:disabled) {
    background: #c04e3e;
    border-color: #c04e3e;
}

.action-btn--start {
    color: #fff;
    background: #5d7364;
    border-color: #5d7364;
}

.action-btn--start:hover:not(:disabled) {
    background: #3f5246;
    border-color: #3f5246;
}

.action-btn--pause {
    color: #fff;
    background: #c9892a;
    border-color: #c9892a;
}

.action-btn--pause:hover:not(:disabled) {
    background: #b07620;
    border-color: #b07620;
}

.action-btn--restart .spinner,
.action-btn--stop .spinner,
.action-btn--start .spinner,
.action-btn--pause .spinner {
    border-color: rgba(255, 255, 255, 0.35);
    border-top-color: #fff;
}

.spinner {
    width: 14px;
    height: 14px;
    border: 2px solid rgba(0, 0, 0, 0.15);
    border-top-color: currentColor;
    border-radius: 50%;
    animation: action-spin 0.7s linear infinite;
}

@keyframes action-spin {
    to {
        transform: rotate(360deg);
    }
}

.port-dot {
    flex: 0 0 auto;
    align-self: center;
    width: 0.85rem;
    height: 0.85rem;
    border-radius: 50%;
    background: #c8c8cc;
}

.port-dot--listen {
    background: #6fbf8b;
}

.port-dot--down {
    background: #e85c4a;
}

.port-status {
    margin: 0;
    font-size: 0.75rem;
    font-weight: 300;
    color: var(--gray);
}

.port-status--listen {
    color: #3d8f5c;
}

.port-status--down {
    color: #e85c4a;
}

.team {
    display: flex;
    flex-direction: column;
    min-width: 0;
    max-width: 100%;
    padding-left: 1.25rem;
    border-left: 1px solid rgba(0, 0, 0, 0.12);
    overflow: hidden;
}

.team-scroll {
    min-height: 0;
    max-height: calc(100dvh - 32rem);
    overflow-x: hidden;
    overflow-y: auto;
    overscroll-behavior: contain;
    padding-right: 0.35rem;
}

.team-empty {
    margin: 0.7rem 0 0;
    font-size: 0.8125rem;
    font-weight: 200;
    color: var(--gray);
}

.member {
    position: relative;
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
    padding-right: 1.8rem;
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
    margin-left: 0.35rem;
    font-size: 0.95em;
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

.member-name {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    min-width: 0;
    margin: 0;
    font-size: 0.9rem;
    font-weight: 400;
    color: var(--dark);
}

.member-name span,
.team .text-link {
    min-width: 0;
    overflow-wrap: anywhere;
}

.member-line {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    min-width: 0;
    margin: 0.35rem 0 0;
    font-size: 0.8125rem;
    font-weight: 200;
    color: var(--gray);
    line-height: 1.4;
    overflow-wrap: anywhere;
}

@media (max-width: 1100px) {
    .layout {
        grid-template-columns: minmax(0, 1.4fr) minmax(15rem, 0.9fr);
    }

    .team {
        grid-column: 1 / -1;
        padding-left: 0;
        border-left: none;
        padding-top: 0.25rem;
        border-top: 1px solid rgba(0, 0, 0, 0.12);
    }
}

@media (max-width: 800px) {
    .layout {
        grid-template-columns: 1fr;
    }
}
</style>
