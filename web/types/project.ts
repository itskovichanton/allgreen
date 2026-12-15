/** id from server. Per healthcheck card id is string `${id}::checker::n`. */
export type ProjectId = number | string

/**
 * Project model: data from server (checklistapp/get_items).
 * A healthcheck report with a results array expands into one card per check.
 */
export interface Project {
    id: ProjectId
    name: string
    category: string
    message: string
    hasError: boolean
    /** Check output was passed through warn() (`warning:`). Not an error. */
    hasWarning?: boolean
    /** Catalog name when the card belongs to one service. */
    service?: string
    /** Health check name, for example `_LOGGER_IDLE`. */
    checker?: string
    /** systemd unit of the deploy this card is about. */
    unit?: string
    /** Address of the machine this card is about. */
    machine_ip?: string
    /** prod, dev, and the other environment names. Empty counts as prod. */
    env?: string
    /** ISO datetime, e.g. 2026-02-22T05:59:05.268486 */
    createdAt?: string
    updatedAt?: string
}

export interface ChangeHistoryEntry {
    prev: Project
    next: Project
    timestamp: Date
}
