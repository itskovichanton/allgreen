/** One step of a service checklist, as returned by get_items and history. */
export interface ChecklistStep {
    name: string
    action: string
    kind: string
    expected_at?: string
    gap_hours?: number | null
    /** Minutes past the deadline still on time. Missing means the service setting. */
    late_tolerance_min?: number | null
    schedule?: string
    /** Five-field cron when ``schedule`` is ``cron``. */
    cron?: string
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
    /** Minutes after the expected time before a waiting step becomes overdue. */
    late_tolerance_min?: number
    checklists: ChecklistCard[]
}
