/** Health History journal for one service or the Machines row (checklistapp/service-history). */

export type HealthHistoryKind = 'service' | 'machines'

export type HealthSegmentStatus = 'ok' | 'warning' | 'error' | 'unknown'

export type HealthProblemStatus = 'warning' | 'error'

export interface HealthSegment {
    status: HealthSegmentStatus
    /** ISO datetime with Z. */
    start: string
    end: string
}

export interface HealthProblem {
    card_key: string
    name: string
    status: HealthProblemStatus
    start: string
    end: string
    message?: string
}

export interface ServiceHistory {
    /** YYYY-MM-DD in `tz`. */
    day: string
    tz: string
    window_start: string
    window_end: string
    /** Last instant with known data; for today it is close to now. */
    observed_end: string
    ok_seconds: number
    warning_seconds: number
    error_seconds: number
    unknown_seconds: number
    segments: HealthSegment[]
    problems: HealthProblem[]
}

export interface ServiceHistoryQuery {
    kind: HealthHistoryKind
    service: string
    category: string
    day: string
    tz: string
}

/** File type of checklistapp/service-history-snapshot. */
export type ServiceHistorySnapshotFormat = 'pdf' | 'html'
