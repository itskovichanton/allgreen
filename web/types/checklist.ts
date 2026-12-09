/** One step of a service checklist, as returned by get_items and history. */
export interface ChecklistStep {
    name: string
    action: string
    kind: string
    expected_at?: string
    gap_hours?: number | null
    schedule?: string
    due_weekday?: number
    due_day?: number
    due_month?: number
    actual_at?: string | null
    result?: string
    status: string
    sort?: number
}

export interface ChecklistCard {
    id: string
    title: string
    status: string
    started_at?: string | null
    steps: ChecklistStep[]
}

export interface ServiceChecklists {
    service: string
    service_name: string
    description?: string
    /** IANA zone or ``+HH:MM``. Checklist clocks are wall time here, not in the viewer's zone. */
    timezone?: string
    checklists: ChecklistCard[]
}
