export type LinkEndpoint = {
    url: string
    name?: string
    success_count?: number
    fail_count?: number
    error_response_count?: number
    response_statuses?: Record<string, number>
    avg_time?: number
    max_time?: number
    ago_sec?: number
    problem?: boolean
    detail?: string
}

export type LinkContact = {
    name?: string
    username?: string
    role?: string
    email?: string
    additional_contact?: string
    telegram_username?: string
}

export type LinkNode = {
    id: string
    title: string
    address: string
    kind: 'service' | 'external' | 'database' | 'redis' | string
    service_name?: string
    author?: string
    description?: string
    category_code?: string
    category_name?: string
    env?: string
    contact?: LinkContact
    available?: boolean
    /** A saved row in public.nodes. */
    manual?: boolean
    manual_title?: string
    manual_env?: string
    manual_author_id?: number
}

export type LinkEdge = {
    id: string
    source: string
    target: string
    endpoints: LinkEndpoint[]
}

export type ServiceLinks = {
    nodes: LinkNode[]
    edges: LinkEdge[]
}
