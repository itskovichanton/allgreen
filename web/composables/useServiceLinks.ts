import type { LinkEdge, LinkNode, ServiceLinks } from '~/types/links'

function asLinks(data: unknown): ServiceLinks {
    const record = data && typeof data === 'object' ? data as Record<string, unknown> : {}
    const nodes = Array.isArray(record.nodes) ? record.nodes as LinkNode[] : []
    const edges = Array.isArray(record.edges) ? record.edges as LinkEdge[] : []
    return {
        nodes,
        edges: edges.map((edge) => ({ ...edge, endpoints: edge.endpoints ?? [] })),
    }
}

function circlePoint(index: number, count: number, radius: number, center: { x: number; y: number }) {
    const angle = (2 * Math.PI * index) / count - Math.PI / 2
    return {
        x: center.x + radius * Math.cos(angle),
        y: center.y + radius * Math.sin(angle),
    }
}

export function layoutLinkNodes(nodes: LinkNode[], edges: LinkEdge[], selectedIds: string[]) {
    const positions = new Map<string, { x: number; y: number }>()
    const present = new Set(nodes.map((node) => node.id))
    const centers = selectedIds.filter((id) => present.has(id))
    if (!centers.length) return positions

    const calls = new Map<string, string[]>()
    for (const edge of edges) {
        const list = calls.get(edge.target) ?? []
        list.push(edge.source)
        calls.set(edge.target, list)
    }
    const callsOthers = (id: string) => (calls.get(id) ?? []).some((next) => present.has(next))
    const centerSet = new Set(centers)
    const groups = new Map<string, string[]>()
    const assigned = new Set(centers)
    for (const center of centers) {
        const satellites: string[] = []
        const seen = new Set<string>([center])
        const stack = [center]
        while (stack.length) {
            const id = stack.pop()
            if (!id) continue
            for (const next of calls.get(id) ?? []) {
                if (seen.has(next) || !present.has(next) || centerSet.has(next)) continue
                seen.add(next)
                stack.push(next)
                if (!assigned.has(next)) {
                    assigned.add(next)
                    satellites.push(next)
                }
            }
        }
        groups.set(center, satellites)
    }

    const leafGap = 280
    const radii = centers.map((id) => {
        const group = groups.get(id) ?? []
        if (!group.length) return 0
        const base = Math.max(220, group.length * 46)
        const hasInner = group.some((nodeId) => callsOthers(nodeId))
        const hasLeaf = group.some((nodeId) => !callsOthers(nodeId))
        return hasInner && hasLeaf ? base + leafGap : base
    })
    const pack = radii.map((radius) => Math.max(radius, 120))
    const widest = Math.max(...pack)
    const meta = centers.length <= 1
        ? 0
        : (widest * 2 + 200) / (2 * Math.sin(Math.PI / centers.length))

    centers.forEach((id, index) => {
        const origin = centers.length === 1
            ? { x: 0, y: 0 }
            : circlePoint(index, centers.length, meta, { x: 0, y: 0 })
        positions.set(id, origin)
        const satellites = groups.get(id) ?? []
        if (!satellites.length) return
        const base = Math.max(220, satellites.length * 46)
        const inner = satellites.filter((nodeId) => callsOthers(nodeId))
        const outer = satellites.filter((nodeId) => !callsOthers(nodeId))
        inner.forEach((nodeId, nodeIndex) => {
            positions.set(nodeId, circlePoint(nodeIndex, inner.length, base, origin))
        })
        if (!outer.length) return
        const outerRadius = inner.length ? base + leafGap : base
        outer.forEach((nodeId, nodeIndex) => {
            positions.set(nodeId, circlePoint(nodeIndex, outer.length, outerRadius, origin))
        })
    })
    return positions
}

/** All visible nodes on one circle; linked nodes nearby so edges cross less. */
export function arrangeNodesInCircle(nodes: LinkNode[], edges: LinkEdge[]) {
    const ids = nodes.map((node) => node.id)
    const positions = new Map<string, { x: number; y: number }>()
    if (!ids.length) return positions
    if (ids.length === 1) {
        positions.set(ids[0], { x: 0, y: 0 })
        return positions
    }

    const neighbors = new Map<string, Set<string>>()
    for (const id of ids) neighbors.set(id, new Set())
    const present = new Set(ids)
    for (const edge of edges) {
        if (!present.has(edge.source) || !present.has(edge.target) || edge.source === edge.target) continue
        neighbors.get(edge.source)?.add(edge.target)
        neighbors.get(edge.target)?.add(edge.source)
    }

    const start = [...ids].sort((a, b) => (neighbors.get(b)?.size ?? 0) - (neighbors.get(a)?.size ?? 0))[0]
    const order: string[] = []
    const seen = new Set<string>()
    const queue = [start]
    seen.add(start)
    while (queue.length) {
        const id = queue.shift()
        if (!id) continue
        order.push(id)
        const next = [...(neighbors.get(id) ?? [])]
            .filter((nodeId) => !seen.has(nodeId))
            .sort((a, b) => (neighbors.get(b)?.size ?? 0) - (neighbors.get(a)?.size ?? 0))
        for (const nodeId of next) {
            seen.add(nodeId)
            queue.push(nodeId)
        }
    }
    for (const id of ids) {
        if (!seen.has(id)) order.push(id)
    }

    const index = new Map(order.map((id, i) => [id, i]))
    for (let pass = 0; pass < 8; pass++) {
        const scored = order.map((id) => {
            const linked = [...(neighbors.get(id) ?? [])]
            if (!linked.length) return { id, score: index.get(id) ?? 0 }
            const here = index.get(id) ?? 0
            let sum = 0
            for (const nodeId of linked) {
                let at = index.get(nodeId) ?? 0
                while (at - here > order.length / 2) at -= order.length
                while (here - at > order.length / 2) at += order.length
                sum += at
            }
            return { id, score: sum / linked.length }
        })
        scored.sort((a, b) => a.score - b.score || a.id.localeCompare(b.id))
        order.splice(0, order.length, ...scored.map((item) => item.id))
        order.forEach((id, i) => index.set(id, i))
    }

    const gap = 300
    const radius = gap / (2 * Math.sin(Math.PI / order.length))
    order.forEach((id, i) => {
        positions.set(id, circlePoint(i, order.length, radius, { x: 0, y: 0 }))
    })
    return positions
}

/** Selected deploy and everything it calls until the chain ends at a leaf. */
export function linksFromSelected(graph: ServiceLinks, selectedIds: string[]): ServiceLinks {
    if (!selectedIds.length) return { nodes: [], edges: [] }
    const calls = new Map<string, LinkEdge[]>()
    for (const edge of graph.edges) {
        const list = calls.get(edge.target) ?? []
        list.push(edge)
        calls.set(edge.target, list)
    }
    const keepNodes = new Set<string>()
    const keepEdgeIds = new Set<string>()
    const walked = new Set<string>()
    const stack = [...selectedIds]
    while (stack.length) {
        const id = stack.pop()
        if (!id || walked.has(id)) continue
        walked.add(id)
        keepNodes.add(id)
        for (const edge of calls.get(id) ?? []) {
            keepEdgeIds.add(edge.id)
            keepNodes.add(edge.source)
            stack.push(edge.source)
        }
    }
    const byId = new Map(graph.nodes.map((node) => [node.id, node]))
    return {
        nodes: [...keepNodes].flatMap((id) => {
            const node = byId.get(id)
            return node ? [node] : []
        }),
        edges: graph.edges.filter((edge) => keepEdgeIds.has(edge.id)),
    }
}

const LINKS_CACHE_KEY = 'allgreen-service-links'

type LinkPositions = Record<string, { x: number; y: number }>

type LinksCache = {
    graph: ServiceLinks
    selectedIds: string[]
    positions: LinkPositions
}

function readLinksCache(): LinksCache | null {
    if (!import.meta.client) return null
    try {
        const raw = sessionStorage.getItem(LINKS_CACHE_KEY)
        if (!raw) return null
        const parsed = JSON.parse(raw) as LinksCache
        if (!parsed?.graph || !Array.isArray(parsed.graph.nodes) || parsed.graph.nodes.length === 0) return null
        return {
            graph: {
                nodes: parsed.graph.nodes,
                edges: Array.isArray(parsed.graph.edges) ? parsed.graph.edges : [],
            },
            selectedIds: Array.isArray(parsed.selectedIds) ? parsed.selectedIds : [],
            positions: parsed.positions && typeof parsed.positions === 'object' ? parsed.positions : {},
        }
    } catch {
        return null
    }
}

function writeLinksCache(cache: LinksCache) {
    if (!import.meta.client || cache.graph.nodes.length === 0) return
    try {
        sessionStorage.setItem(LINKS_CACHE_KEY, JSON.stringify(cache))
    } catch {
        /* quota or private mode — graph stays in memory */
    }
}

const storedLinks = readLinksCache()
const graph = ref<ServiceLinks>(storedLinks?.graph ?? { nodes: [], edges: [] })
const selectedIds = ref<string[]>(storedLinks?.selectedIds ?? [])
const positions = ref<LinkPositions>(storedLinks?.positions ?? {})
const isLoading = ref(false)
const hasLoadError = ref(false)
let pending = false

function rememberLinks() {
    writeLinksCache({
        graph: graph.value,
        selectedIds: selectedIds.value,
        positions: positions.value,
    })
}

export function useServiceLinks() {
    const { fetchWithFailover } = useApiBaseUrl()
    const { fetchAdmin } = useAdminApi()
    const { token, sessionRejected } = useAuth()
    const { showServerError, showRequestFailed } = useToast()

    function applyCatalog(services: unknown) {
        if (!Array.isArray(services)) return
        const byName = new Map<string, { title: string; description: string; categoryCode: string; categoryName: string }>()
        for (const item of services) {
            if (!item || typeof item !== 'object') continue
            const record = item as Record<string, unknown>
            const name = typeof record.name === 'string' ? record.name.trim() : ''
            const alias = typeof record.deploy_name === 'string' ? record.deploy_name.trim() : ''
            if (!name && !alias) continue
            const category = record.category && typeof record.category === 'object'
                ? record.category as Record<string, unknown>
                : {}
            const info = {
                title: typeof record.title === 'string' ? record.title.trim() : '',
                description: typeof record.description === 'string' ? record.description.trim() : '',
                categoryCode: typeof category.strid === 'string' ? category.strid.trim().toLowerCase() : '',
                categoryName: typeof category.name === 'string' ? category.name.trim() : '',
            }
            for (const key of [name, alias]) {
                if (key) byName.set(key.toLowerCase(), info)
            }
        }
        graph.value = {
            ...graph.value,
            nodes: graph.value.nodes.map((node) => {
                const key = node.service_name?.trim().toLowerCase() ?? ''
                const info = key ? byName.get(key) : undefined
                if (!info) return node
                const keepLabel = Boolean(node.manual_title)
                return {
                    ...node,
                    title: keepLabel ? node.title : (info.title || node.title),
                    description: keepLabel ? node.description : (info.description || node.description),
                    category_code: info.categoryCode || node.category_code,
                    category_name: info.categoryName || node.category_name,
                }
            }),
        }
    }

    async function load() {
        if (pending) return
        pending = true
        const silent = graph.value.nodes.length > 0
        if (!silent) isLoading.value = true
        hasLoadError.value = false
        try {
            const headers: HeadersInit = {
                ...(token.value ? { Authorization: `Bearer ${token.value}` } : {}),
            }
            const [linksResponse, servicesResponse] = await Promise.all([
                fetchWithFailover('/links', { cache: 'no-store', headers }),
                fetchAdmin('/service/search', {
                    method: 'POST',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ short: true }),
                }),
            ])
            const linksJson = await linksResponse.json().catch(() => ({}))
            if (linksResponse.status === 403 || linksJson?.error?.reason === 'ERRCODE_ACCESS_DENIED') {
                showServerError(linksJson?.error?.message, linksJson?.error?.reason ?? 'Access denied')
                sessionRejected(linksResponse, linksJson)
                return
            }
            if (!linksResponse.ok || linksJson?.error) {
                showServerError(linksJson?.error?.message, linksJson?.error?.reason ?? `Error ${linksResponse.status}`)
                if (!silent) hasLoadError.value = true
                return
            }
            graph.value = asLinks(linksJson?.result ?? linksJson)
            if (servicesResponse.ok) {
                const servicesJson = await servicesResponse.json().catch(() => ({}))
                applyCatalog(servicesJson?.result ?? servicesJson)
            }
            rememberLinks()
        } catch (e) {
            if (!silent) hasLoadError.value = true
            showRequestFailed('Failed to load links', e)
        } finally {
            pending = false
            isLoading.value = false
        }
    }

    function setSelectedIds(ids: string[]) {
        selectedIds.value = ids
        rememberLinks()
    }

    function setPositions(next: LinkPositions) {
        positions.value = next
        rememberLinks()
    }

    function patchNode(id: string, patch: Partial<LinkNode>) {
        graph.value = {
            ...graph.value,
            nodes: graph.value.nodes.map((node) => (node.id === id ? { ...node, ...patch } : node)),
        }
        rememberLinks()
    }

    return { graph, selectedIds, positions, isLoading, hasLoadError, load, setSelectedIds, setPositions, patchNode }
}
