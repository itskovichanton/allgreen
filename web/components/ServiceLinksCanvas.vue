<script setup lang="ts">
import { BaseEdge, EdgeLabelRenderer, getSmoothStepPath, getStraightPath, Handle, MarkerType, Position, useVueFlow, VueFlow } from '@vue-flow/core'
import '@vue-flow/core/dist/style.css'
import '@vue-flow/core/dist/theme-default.css'
import type { LinkEdge, LinkEndpoint, LinkNode } from '~/types/links'
import { arrangeNodesInCircle, layoutLinkNodes } from '~/composables/useServiceLinks'

const props = defineProps<{
    nodes: LinkNode[]
    edges: LinkEdge[]
    selectedIds: string[]
    positions: Record<string, { x: number; y: number }>
    relayout: number
    arrange: number
    edgeStyle: 'angular' | 'straight'
}>()

const emit = defineEmits<{
    positions: [value: Record<string, { x: number; y: number }>]
}>()

const router = useRouter()
const { can } = useAccess()
const { fetchAdmin } = useAdminApi()
const { showServerError } = useToast()
const { known: knownEnvs } = useEnvironmentFilter()
const { load: reloadLinks } = useServiceLinks()
const { fitView } = useVueFlow({ id: 'service-links' })
const canEdit = computed(() => can('edit_link_nodes'))

type Tip =
    | { kind: 'node'; x: number; y: number; node: LinkNode }
    | { kind: 'edge'; x: number; y: number; edge: LinkEdge }

const tip = ref<Tip | null>(null)
const flowNodes = ref<Array<Record<string, unknown>>>([])
const flowEdges = ref<Array<Record<string, unknown>>>([])
const seenRelayout = ref(props.relayout)
const seenArrange = ref(props.arrange)

function currentPositions(): Record<string, { x: number; y: number }> {
    const next: Record<string, { x: number; y: number }> = {}
    for (const node of flowNodes.value) {
        if (typeof node.id !== 'string' || !node.position) continue
        next[node.id] = node.position as { x: number; y: number }
    }
    return next
}

watch(() => [props.nodes, props.edges, props.relayout, props.arrange] as const, async () => {
    const arrangeNow = props.arrange !== seenArrange.value
    seenArrange.value = props.arrange
    const force = props.relayout !== seenRelayout.value
    seenRelayout.value = props.relayout
    const known = new Map<string, { x: number; y: number }>()
    if (!force && !arrangeNow) {
        for (const [id, position] of Object.entries(currentPositions())) known.set(id, position)
        for (const [id, position] of Object.entries(props.positions)) {
            if (!known.has(id)) known.set(id, position)
        }
    }
    const circle = arrangeNow
        ? arrangeNodesInCircle(props.nodes, props.edges)
        : layoutLinkNodes(props.nodes, props.edges, props.selectedIds)
    const firstPaint = flowNodes.value.length === 0 && props.nodes.length > 0
    flowNodes.value = props.nodes.map((node) => ({
        id: node.id,
        type: 'box',
        position: known.get(node.id) ?? circle.get(node.id) ?? { x: 0, y: 0 },
        data: node,
        draggable: true,
    }))
    flowEdges.value = props.edges.map((edge) => {
        const problem = edgeHasProblem(edge)
        return {
            id: edge.id,
            source: edge.source,
            target: edge.target,
            data: edge,
            type: 'labeled',
            markerEnd: problem
                ? { type: MarkerType.ArrowClosed, color: '#d1242f' }
                : MarkerType.ArrowClosed,
            style: problem ? { stroke: '#d1242f' } : undefined,
            interactionWidth: 22,
        }
    })
    if (force || arrangeNow) emit('positions', currentPositions())
    if (!firstPaint && !force && !arrangeNow) return
    await nextTick()
    fitView({ padding: 0.2 })
}, { immediate: true })

function arrowGeometry(edge: {
    sourceX: number
    sourceY: number
    targetX: number
    targetY: number
    sourcePosition: Position
    targetPosition: Position
}) {
    const points = {
        sourceX: edge.sourceX,
        sourceY: edge.sourceY,
        targetX: edge.targetX,
        targetY: edge.targetY,
        sourcePosition: edge.sourcePosition,
        targetPosition: edge.targetPosition,
    }
    const [d, labelX, labelY] = props.edgeStyle === 'straight'
        ? getStraightPath(points)
        : getSmoothStepPath(points)
    return { d, labelX, labelY }
}

function edgeHasProblem(edge: LinkEdge | undefined): boolean {
    return (edge?.endpoints ?? []).some((endpoint) => endpoint.problem === true)
}

function edgeNames(edge: LinkEdge | undefined): string[] {
    const names: string[] = []
    const seen = new Set<string>()
    for (const endpoint of edge?.endpoints ?? []) {
        const name = endpoint.name?.trim()
        if (!name || seen.has(name)) continue
        seen.add(name)
        names.push(name)
    }
    return names
}

function onDragStop() {
    emit('positions', currentPositions())
}

function onNodeEnter(payload: { node: { data: LinkNode }; event: MouseEvent }) {
    cancelHide()
    tip.value = { kind: 'node', x: payload.event.clientX, y: payload.event.clientY, node: payload.node.data }
}

function onEdgeEnter(payload: { edge: { data: LinkEdge }; event: MouseEvent }) {
    cancelHide()
    tip.value = { kind: 'edge', x: payload.event.clientX, y: payload.event.clientY, edge: payload.edge.data }
}

function hideTip() {
    scheduleHide()
}

function openService(payload: { event?: MouseEvent; node: { data: LinkNode } }) {
    const target = payload.event?.target
    if (target instanceof Element && target.closest('.box-edit')) return
    const name = payload.node.data.service_name?.trim()
    if (!name || payload.node.data.kind !== 'service') return
    const host = payload.node.data.address.split(':')[0]?.trim() ?? ''
    const machine = /^\d{1,3}(?:\.\d{1,3}){3}$/.test(host) ? host : ''
    router.push({
        path: `/service-info/${encodeURIComponent(name)}`,
        query: machine ? { machine } : {},
    })
}

type LinkAuthor = {
    id: number
    username: string
    name: string
    email?: string
    telegram_username?: string
    role?: string
}

const authors = ref<LinkAuthor[]>([])
const authorsLoaded = ref(false)
const editorSaving = ref(false)
const editorError = ref('')
const editor = ref<{
    node: LinkNode
    title: string
    env: string
    authorId: number | null
    authorLabel: string
    query: string
    left: number
    top: number
} | null>(null)

const envChoices = computed(() => {
    const values = new Set(knownEnvs.value.map((item) => item.trim().toLowerCase()).filter(Boolean))
    for (const node of props.nodes) {
        const env = (node.env || '').trim().toLowerCase()
        if (env) values.add(env)
    }
    const current = editor.value?.env
    if (current) values.add(current)
    if (!values.size) values.add('prod')
    return [...values].sort()
})

const authorMatches = computed(() => {
    const query = (editor.value?.query || '').trim().toLowerCase()
    const rows = authors.value
    if (!query) return rows.slice(0, 8)
    return rows.filter((user) => `${user.name} ${user.username}`.toLowerCase().includes(query)).slice(0, 8)
})

async function ensureAuthors() {
    if (authorsLoaded.value) return
    const response = await fetchAdmin('/links/node/authors')
    const json = await response.json().catch(() => ({}))
    if (!response.ok || json?.error) {
        showServerError(json?.error?.message, json?.error?.reason ?? `Error ${response.status}`)
        return
    }
    const rows = json?.result
    authors.value = Array.isArray(rows) ? rows.filter((row) => row && typeof row.id === 'number') : []
    authorsLoaded.value = true
}

function openEditor(node: LinkNode, event: MouseEvent) {
    event.stopPropagation()
    const width = 300
    const height = 420
    const left = Math.min(window.innerWidth - width - 12, Math.max(12, event.clientX + 8))
    const top = Math.min(window.innerHeight - height - 12, Math.max(12, event.clientY + 8))
    const address = node.address?.trim() || ''
    const storedTitle = (node.manual_title || '').trim()
    const visibleTitle = (node.title || '').trim()
    editorError.value = ''
    editor.value = {
        node,
        title: storedTitle || (visibleTitle && visibleTitle !== address ? visibleTitle : ''),
        env: ((node.manual_env || node.env) || '').trim().toLowerCase(),
        authorId: node.manual_author_id ?? null,
        authorLabel: node.author || '',
        query: '',
        left,
        top,
    }
    void ensureAuthors()
}

function closeEditor() {
    if (editorSaving.value) return
    editor.value = null
}

function pickAuthor(user: LinkAuthor) {
    if (!editor.value) return
    editor.value.authorId = user.id
    editor.value.authorLabel = user.name || user.username
    editor.value.query = ''
}

function clearAuthor() {
    if (!editor.value) return
    editor.value.authorId = null
    editor.value.authorLabel = ''
}

function onEditorKeydown(event: KeyboardEvent) {
    if (event.key === 'Escape') closeEditor()
}

watch(editor, (open) => {
    if (!import.meta.client) return
    if (open) window.addEventListener('keydown', onEditorKeydown)
    else window.removeEventListener('keydown', onEditorKeydown)
})

onUnmounted(() => {
    if (import.meta.client) window.removeEventListener('keydown', onEditorKeydown)
})

async function saveEditor() {
    const draft = editor.value
    if (!draft || editorSaving.value) return
    editorSaving.value = true
    editorError.value = ''
    try {
        const response = await fetchAdmin('/links/node', {
            method: 'PUT',
            headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({
                place: draft.node.address || draft.node.id,
                title: draft.title.trim(),
                env: draft.env.trim().toLowerCase(),
                author_id: draft.authorId,
            }),
        })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) {
            editorError.value = json?.error?.message || `Error ${response.status}`
            return
        }
        editor.value = null
        await reloadLinks()
    } catch (err) {
        editorError.value = err instanceof Error ? err.message : 'Could not save the card'
    } finally {
        editorSaving.value = false
    }
}

async function clearEditor() {
    const draft = editor.value
    if (!draft || editorSaving.value) return
    editorSaving.value = true
    editorError.value = ''
    try {
        const place = draft.node.address || draft.node.id
        const response = await fetchAdmin(`/links/node?${new URLSearchParams({ place })}`, { method: 'DELETE' })
        const json = await response.json().catch(() => ({}))
        if (!response.ok || json?.error) {
            editorError.value = json?.error?.message || `Error ${response.status}`
            return
        }
        editor.value = null
        await reloadLinks()
    } catch (err) {
        editorError.value = err instanceof Error ? err.message : 'Could not clear the card'
    } finally {
        editorSaving.value = false
    }
}

function availabilityText(node: LinkNode): string {
    if (node.available == null) return ''
    const up = node.available
    if (node.kind === 'database') return up ? 'available' : 'unavailable'
    return up ? 'available' : 'unavailable'
}

function statuses(endpoint: LinkEndpoint): string {
    const pairs = Object.entries(endpoint.response_statuses ?? {})
    if (!pairs.length) return ''
    return pairs.map(([code, count]) => `${code}: ${count}`).join(', ')
}

function seconds(value: number | undefined): string {
    if (value == null || Number.isNaN(value)) return '—'
    return `${value.toFixed(2)} s`
}

function nodeNote(node: LinkNode): string {
    const description = node.description?.trim() ?? ''
    const title = node.title?.trim() ?? ''
    if (!description || description === title) return ''
    return description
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

const tipHold = ref(false)
let hideTimer: ReturnType<typeof setTimeout> | null = null

function cancelHide() {
    if (hideTimer !== null) clearTimeout(hideTimer)
}

function scheduleHide() {
    cancelHide()
    hideTimer = setTimeout(() => {
        if (!tipHold.value) tip.value = null
    }, 280)
}

function holdTip() {
    tipHold.value = true
    cancelHide()
}

function releaseTip() {
    tipHold.value = false
    tip.value = null
}
</script>

<template>
    <div class="canvas">
        <VueFlow
            id="service-links"
            v-model:nodes="flowNodes"
            v-model:edges="flowEdges"
            :nodes-connectable="false"
            :fit-view-on-init="false"
            :min-zoom="0.2"
            :max-zoom="1.6"
            @node-mouse-enter="onNodeEnter"
            @node-mouse-leave="hideTip"
            @edge-mouse-enter="onEdgeEnter"
            @edge-mouse-leave="hideTip"
            @node-click="openService"
            @node-drag-stop="onDragStop"
        >
            <template #node-box="{ data }">
                <Handle type="target" :position="Position.Left" />
                <div
                    class="box"
                    :class="{
                        'box--external': data.kind === 'external',
                        'box--database': data.kind === 'database',
                        'box--redis': data.kind === 'redis',
                    }"
                >
                    <div class="box-title">
                        <MetaIcon v-if="data.kind === 'database'" name="database" />
                        <MetaIcon v-else-if="data.kind === 'redis'" name="redis" />
                        <span
                            v-if="data.available === true || data.available === false"
                            class="box-dot"
                            :class="data.available ? 'box-dot--up' : 'box-dot--down'"
                        />
                        <span>{{ data.title }}</span>
                        <span v-if="data.env" class="box-env">{{ data.env }}</span>
                        <button
                            v-if="canEdit"
                            type="button"
                            class="box-edit"
                            :class="{ 'box-edit--on': data.manual }"
                            aria-label="Edit card"
                            title="Edit card"
                            @click.stop="openEditor(data, $event)"
                        >
                            <MetaIcon name="pencil" />
                        </button>
                    </div>
                    <div class="box-address">{{ data.address }}</div>
                    <div
                        v-if="availabilityText(data)"
                        class="box-status"
                        :class="data.available ? 'box-status--up' : 'box-status--down'"
                    >
                        {{ availabilityText(data) }}
                    </div>
                </div>
                <Handle type="source" :position="Position.Right" />
            </template>
            <template #edge-labeled="edgeProps">
                <BaseEdge
                    :id="edgeProps.id"
                    :path="arrowGeometry(edgeProps).d"
                    :marker-end="edgeProps.markerEnd"
                    :style="edgeProps.style"
                    :interaction-width="22"
                />
                <EdgeLabelRenderer>
                    <div
                        v-if="edgeNames(edgeProps.data).length"
                        class="edge-label"
                        :style="{
                            transform: `translate(-50%, -50%) translate(${arrowGeometry(edgeProps).labelX}px, ${arrowGeometry(edgeProps).labelY}px)`,
                        }"
                    >
                        <div v-for="name in edgeNames(edgeProps.data)" :key="name">{{ name }}</div>
                    </div>
                </EdgeLabelRenderer>
            </template>
        </VueFlow>

        <div
            v-if="tip"
            class="tip"
            :style="{ left: `${tip.x + 14}px`, top: `${tip.y + 14}px` }"
            @mouseenter="holdTip"
            @mouseleave="releaseTip"
        >
            <template v-if="tip.kind === 'node'">
                <div class="tip-title">{{ tip.node.title }}</div>
                <div class="tip-line">{{ tip.node.address }}</div>
                <div v-if="availabilityText(tip.node)" class="tip-line">availability: {{ availabilityText(tip.node) }}</div>
                <template v-if="tip.node.kind === 'database' || tip.node.kind === 'redis'"></template>
                <template v-else-if="tip.node.contact">
                    <p class="member-name">
                        <MetaIcon name="user" />
                        <span>{{ tip.node.contact.name || tip.node.contact.username || '—' }}</span>
                    </p>
                    <p v-if="tip.node.contact.role" class="member-line">role: {{ tip.node.contact.role }}</p>
                    <p v-if="tip.node.contact.email" class="member-line">
                        <MetaIcon name="mail" />
                        <a class="text-link" :href="mailHref(tip.node.contact.email)">{{ tip.node.contact.email }}</a>
                    </p>
                    <p v-if="tip.node.contact.additional_contact && phoneHref(tip.node.contact.additional_contact)" class="member-line">
                        <MetaIcon name="phone" />
                        <a class="text-link" :href="phoneHref(tip.node.contact.additional_contact)">{{ tip.node.contact.additional_contact }}</a>
                    </p>
                    <p v-if="tip.node.contact.telegram_username && telegramHref(tip.node.contact.telegram_username)" class="member-line">
                        <MetaIcon name="telegram" />
                        <a
                            class="text-link"
                            :href="telegramHref(tip.node.contact.telegram_username)"
                            target="_blank"
                            rel="noopener noreferrer"
                        >{{ tip.node.contact.telegram_username }}</a>
                    </p>
                </template>
                <div v-else class="tip-line">author: {{ tip.node.author || '—' }}</div>
                <div v-if="nodeNote(tip.node)" class="tip-line">{{ nodeNote(tip.node) }}</div>
            </template>
            <template v-else>
                <div class="tip-title">Requests</div>
                <div v-for="(endpoint, index) in tip.edge.endpoints" :key="`${endpoint.url}-${index}`" class="endpoint">
                    <div v-if="endpoint.name" class="tip-title">{{ endpoint.name }}</div>
                    <div class="tip-url">{{ endpoint.url }}</div>
                    <div v-if="endpoint.detail" class="tip-line">{{ endpoint.detail }}</div>
                    <template v-if="!endpoint.detail">
                    <div class="tip-line">successful connections: {{ endpoint.success_count ?? 0 }}</div>
                    <div class="tip-line">connection failures: {{ endpoint.fail_count ?? 0 }}</div>
                    <div class="tip-line">error responses: {{ endpoint.error_response_count ?? 0 }}</div>
                    <div v-if="statuses(endpoint)" class="tip-line">codes: {{ statuses(endpoint) }}</div>
                    <div class="tip-line">avg: {{ seconds(endpoint.avg_time) }}, max: {{ seconds(endpoint.max_time) }}</div>
                    </template>
                </div>
            </template>
        </div>

        <form
            v-if="editor"
            class="card-editor"
            :style="{ left: `${editor.left}px`, top: `${editor.top}px` }"
            @submit.prevent="saveEditor"
            @click.stop
        >
            <div class="card-editor-header">
                <h2 class="card-editor-title">Edit card</h2>
                <button type="button" class="card-editor-close" aria-label="Close" @click="closeEditor">
                    <MetaIcon name="x" />
                </button>
            </div>
            <p class="card-editor-address">{{ editor.node.address }}</p>
            <label class="card-editor-field">
                Title
                <input v-model="editor.title" type="text" maxlength="200" placeholder="Name this card" />
            </label>
            <div class="card-editor-field">
                <span>Environment</span>
                <div class="card-editor-envs" role="group" aria-label="Environment">
                    <button
                        v-for="env in envChoices"
                        :key="env"
                        type="button"
                        class="env-chip"
                        :class="{ 'env-chip--on': editor.env === env }"
                        @click="editor.env = editor.env === env ? '' : env"
                    >
                        {{ env }}
                    </button>
                </div>
            </div>
            <div class="card-editor-field">
                <span>Author</span>
                <p v-if="editor.authorId" class="author-picked">
                    <span>{{ editor.authorLabel }}</span>
                    <button type="button" class="author-clear" @click="clearAuthor">Clear</button>
                </p>
                <input v-model="editor.query" type="search" placeholder="Search a user..." aria-label="Search a user" />
                <ul v-if="authorMatches.length" class="author-list">
                    <li v-for="user in authorMatches" :key="user.id">
                        <button type="button" class="author-option" @click="pickAuthor(user)">
                            <span>{{ user.name || user.username }}</span>
                            <span class="author-username">{{ user.username }}</span>
                        </button>
                    </li>
                </ul>
            </div>
            <p v-if="editorError" class="card-editor-error">{{ editorError }}</p>
            <div class="card-editor-actions">
                <button type="submit" class="editor-save" :disabled="editorSaving">{{ editorSaving ? 'Saving…' : 'Save' }}</button>
                <button v-if="editor.node.manual" type="button" class="editor-clear" :disabled="editorSaving" @click="clearEditor">
                    Clear
                </button>
            </div>
        </form>
    </div>
</template>

<style scoped>
.canvas {
    position: relative;
    height: calc(100vh - 11rem);
    min-height: 28rem;
    border: 1px solid rgba(0, 0, 0, 0.08);
    border-radius: 12px;
    background-color: #f7f7f8;
    background-image:
        linear-gradient(rgba(0, 0, 0, 0.04) 1px, transparent 1px),
        linear-gradient(90deg, rgba(0, 0, 0, 0.04) 1px, transparent 1px);
    background-size: 24px 24px;
    overflow: hidden;
}

.canvas :deep(.vue-flow) {
    background: transparent;
}

.canvas :deep(.vue-flow__handle) {
    width: 7px;
    height: 7px;
    background: #b7b7be;
    border: none;
}

.box {
    min-width: 11rem;
    max-width: 16rem;
    padding: 0.55rem 0.75rem;
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.16);
    border-radius: 12px;
    box-shadow: 0 1px 0 rgba(0, 0, 0, 0.06);
}

.box--external {
    background: #f3f7ff;
}

.box--database {
    background: #fbf6ea;
}

.box--redis {
    background: #fdeeee;
}

.box-dot {
    width: 0.45rem;
    height: 0.45rem;
    border-radius: 50%;
    flex: 0 0 auto;
}

.box-dot--up {
    background: #1f9d55;
}

.box-dot--down {
    background: #d1242f;
}

.box-status {
    margin-top: 0.2rem;
    font-size: 0.72rem;
    font-weight: 400;
}

.box-status--up {
    color: #1f9d55;
}

.box-status--down {
    color: #d1242f;
}

.box-title {
    display: flex;
    align-items: center;
    gap: 0.35rem;
    font-size: 0.84rem;
    font-weight: 400;
    color: var(--dark);
}

.box-edit {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    margin-left: auto;
    width: 1.25rem;
    height: 1.25rem;
    padding: 0;
    border: none;
    border-radius: 6px;
    background: transparent;
    color: var(--gray);
    cursor: pointer;
    opacity: 0;
    pointer-events: none;
}

.box:hover .box-edit,
.box:focus-within .box-edit {
    opacity: 1;
    pointer-events: auto;
}

.box-edit:hover,
.box-edit--on {
    background: rgba(0, 0, 0, 0.06);
    color: var(--dark);
}

.card-editor {
    position: fixed;
    z-index: 30;
    width: 18.5rem;
    padding: 0.85rem 0.9rem 0.75rem;
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.12);
    border-radius: 12px;
    box-shadow: 0 12px 32px rgba(0, 0, 0, 0.16);
}

.card-editor-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 0.5rem;
}

.card-editor-title {
    margin: 0;
    font-size: 0.95rem;
    font-weight: 400;
}

.card-editor-close {
    display: inline-flex;
    border: none;
    background: transparent;
    color: var(--gray);
    cursor: pointer;
}

.card-editor-address {
    margin: 0.35rem 0 0.7rem;
    font-size: 0.75rem;
    font-weight: 300;
    color: #2a6fdb;
    word-break: break-all;
}

.card-editor-field {
    display: flex;
    flex-direction: column;
    gap: 0.3rem;
    margin-top: 0.65rem;
    font-size: 0.75rem;
    font-weight: 400;
    color: var(--gray);
}

.card-editor-field input {
    width: 100%;
    box-sizing: border-box;
    padding: 0.4rem 0.55rem;
    border: 1px solid rgba(0, 0, 0, 0.14);
    border-radius: 8px;
    font: inherit;
    font-size: 0.84rem;
    font-weight: 300;
    color: var(--dark);
}

.card-editor-envs {
    display: flex;
    flex-wrap: wrap;
    gap: 0.3rem;
}

.env-chip,
.editor-save,
.editor-clear,
.author-option,
.author-clear {
    font: inherit;
    cursor: pointer;
}

.env-chip {
    padding: 0.22rem 0.5rem;
    border: 1px solid rgba(0, 0, 0, 0.14);
    border-radius: 8px;
    background: #fff;
    font-size: 0.75rem;
    text-transform: lowercase;
    color: var(--dark);
}

.env-chip--on {
    background: rgba(0, 0, 0, 0.06);
    box-shadow: inset 0 2px 4px rgba(0, 0, 0, 0.16);
}

.author-picked {
    display: flex;
    align-items: center;
    justify-content: space-between;
    margin: 0;
    color: var(--dark);
}

.author-clear {
    border: none;
    background: transparent;
    color: #2a6fdb;
    font-size: 0.75rem;
}

.author-list {
    list-style: none;
    margin: 0;
    padding: 0;
    max-height: 8.5rem;
    overflow: auto;
    border: 1px solid rgba(0, 0, 0, 0.08);
    border-radius: 8px;
}

.author-option {
    display: flex;
    width: 100%;
    justify-content: space-between;
    gap: 0.5rem;
    padding: 0.35rem 0.5rem;
    border: none;
    background: #fff;
    text-align: left;
    font-size: 0.78rem;
    color: var(--dark);
}

.author-option:hover {
    background: rgba(0, 0, 0, 0.04);
}

.author-username {
    color: var(--gray);
}

.card-editor-error {
    margin: 0.55rem 0 0;
    font-size: 0.75rem;
    color: #d1242f;
}

.card-editor-actions {
    display: flex;
    gap: 0.4rem;
    margin-top: 0.75rem;
}

.editor-save,
.editor-clear {
    padding: 0.35rem 0.7rem;
    border-radius: 8px;
    border: 1px solid rgba(0, 0, 0, 0.14);
    background: #fff;
    font-size: 0.8rem;
}

.editor-save {
    background: #eef6ee;
    border-color: #cfe3cf;
}

.box-env {
    flex: 0 0 auto;
    font-size: 0.65rem;
    font-weight: 400;
    letter-spacing: 0.02em;
    color: var(--gray);
}

.box-address {
    margin-top: 0.2rem;
    font-size: 0.75rem;
    font-weight: 300;
    color: #2a6fdb;
    word-break: break-all;
}

.edge-label {
    position: absolute;
    z-index: 1;
    max-width: 16rem;
    padding: 0.12rem 0.4rem;
    font-size: 0.68rem;
    font-weight: 400;
    line-height: 1.3;
    color: #1a1a1c;
    text-align: center;
    background: rgba(255, 255, 255, 0.94);
    border: 1px solid rgba(0, 0, 0, 0.1);
    border-radius: 6px;
    pointer-events: none;
    word-break: break-word;
}

.tip {
    position: fixed;
    z-index: 20;
    width: max-content;
    max-width: 22rem;
    padding: 0.65rem 0.75rem;
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.12);
    border-radius: 10px;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.12);
}

.member-name,
.member-line {
    display: flex;
    align-items: center;
    gap: 0.35rem;
    margin: 0.35rem 0 0;
    font-size: 0.75rem;
    font-weight: 300;
    color: var(--dark);
}

.member-name {
    font-weight: 400;
}

.text-link {
    color: #2a6fdb;
    text-decoration: none;
}

.text-link:hover {
    color: #1d4fa8;
}

.tip-title {
    font-size: 0.84rem;
    font-weight: 400;
}

.tip-line,
.tip-url {
    margin-top: 0.2rem;
    font-size: 0.75rem;
    font-weight: 300;
    color: var(--dark);
}

.tip-url {
    color: #2a6fdb;
    word-break: break-all;
}

.endpoint + .endpoint {
    margin-top: 0.55rem;
    padding-top: 0.45rem;
    border-top: 1px solid rgba(0, 0, 0, 0.08);
}
</style>
