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
const { fitView } = useVueFlow({ id: 'service-links' })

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

function openService(payload: { node: { data: LinkNode } }) {
    const name = payload.node.data.service_name?.trim()
    if (!name || payload.node.data.kind !== 'service') return
    router.push(`/service-info/${encodeURIComponent(name)}`)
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
                <div v-else-if="!tip.node.description" class="tip-line">no description</div>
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
