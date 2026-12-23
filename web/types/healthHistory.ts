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

export type HealthActionKind = 'restart' | 'stop' | 'start'

export type HealthActionStatus = 'running' | 'done' | 'failed'

/** One restart / stop / start, clipped to the day. A running action ends at `observed_end`. */
export interface HealthAction {
    id: number
    action: HealthActionKind
    status: HealthActionStatus
    name: string
    start: string
    end: string
    actor: string
    reason: string
    machine_ip: string
    systemd_name: string
    env: string
    error: string
    details: string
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
    actions: HealthAction[]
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
