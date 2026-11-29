/** id с сервера. У плашки одной проверки healthcheck — строка `${id}::checker::n`. */
export type ProjectId = number | string

/**
 * Модель проекта: данные с сервера (checklistapp/get_items).
 * Отчёт healthcheck с массивом results разворачивается в отдельную плашку на каждую проверку.
 */
export interface Project {
    id: ProjectId
    name: string
    country: string
    message: string
    hasError: boolean
    /** ISO datetime, e.g. 2026-02-22T05:59:05.268486 */
    createdAt?: string
    updatedAt?: string
}

export interface ChangeHistoryEntry {
    prev: Project
    next: Project
    timestamp: Date
}
