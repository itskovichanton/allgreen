import type { ChecklistStep, ServiceChecklists } from '~/types/checklist'
import {
    formatInZone,
    offsetMinutes,
    parseApiDate,
    wallTimeAtOffset,
    wallTimeInZone,
    ymdInZone,
} from '~/utils/zonedTime'

export type StepTone = 'success' | 'overdue' | 'waiting' | 'error'

const SCHEDULE_WEEKDAYS = ['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun']
const SCHEDULE_MONTHS = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec']

export function standZone(group?: ServiceChecklists | null): string {
    return (group?.timezone || '').trim()
}

export function expectedInstant(step: ChecklistStep): Date | null {
    const raw = String(step.expected_at || '')
    if (!raw.includes('T')) return null
    return parseApiDate(raw)
}

function daysInMonth(year: number, monthIndex: number): number {
    return new Date(Date.UTC(year, monthIndex + 1, 0)).getUTCDate()
}

export function parseClock(value?: string): { hour: number, minute: number, second: number } | null {
    const parts = String(value || '').split(':')
    if (parts.length < 2) return null
    const hour = Number(parts[0])
    const minute = Number(parts[1])
    const second = parts.length > 2 ? Number(parts[2]) : 0
    if (![hour, minute, second].every((n) => Number.isFinite(n))) return null
    return { hour, minute, second }
}

function weekdayMondayBased(year: number, month: number, dayNum: number): number {
    // 0 = Mon … 6 = Sun of this calendar date. The date is the stand's day, not an instant.
    const js = new Date(Date.UTC(year, month - 1, dayNum)).getUTCDay()
    return (js + 6) % 7
}

export function atWall(
    year: number,
    month: number,
    dayNum: number,
    clock: { hour: number, minute: number, second: number },
    zone: string,
): Date | null {
    const offset = offsetMinutes(zone)
    if (offset !== null) {
        return wallTimeAtOffset(year, month, dayNum, clock.hour, clock.minute, clock.second, offset)
    }
    try {
        return wallTimeInZone(year, month, dayNum, clock.hour, clock.minute, clock.second, zone)
    } catch {
        return null
    }
}

export function shiftIsoDay(iso: string, days: number): string {
    const [year, month, dayNum] = iso.split('-').map(Number)
    if (![year, month, dayNum].every((n) => Number.isFinite(n))) return iso
    const shifted = new Date(Date.UTC(year, month - 1, dayNum + days))
    const y = shifted.getUTCFullYear()
    const m = String(shifted.getUTCMonth() + 1).padStart(2, '0')
    const d = String(shifted.getUTCDate()).padStart(2, '0')
    return `${y}-${m}-${d}`
}

export function expectedDeadline(step: ChecklistStep, dayIso: string, zone: string): Date | null {
    const instant = expectedInstant(step)
    if (instant) return instant
    const clock = parseClock(step.expected_at)
    if (!clock || !dayIso || !zone) return null
    const [year, month, dayNum] = dayIso.split('-').map(Number)
    if (![year, month, dayNum].every((n) => Number.isFinite(n))) return null
    const schedule = step.schedule || 'day'
    if (schedule === 'week') {
        const mondayOffset = weekdayMondayBased(year, month, dayNum)
        const shift = (Number(step.due_weekday) || 0) - mondayOffset
        const target = new Date(Date.UTC(year, month - 1, dayNum + shift))
        return atWall(target.getUTCFullYear(), target.getUTCMonth() + 1, target.getUTCDate(), clock, zone)
    }
    if (schedule === 'month') {
        const dom = Math.min(Math.max(Number(step.due_day) || 1, 1), daysInMonth(year, month - 1))
        return atWall(year, month, dom, clock, zone)
    }
    if (schedule === 'year') {
        const monthIndex = Math.min(Math.max((Number(step.due_month) || 1) - 1, 0), 11)
        const dom = Math.min(Math.max(Number(step.due_day) || 1, 1), daysInMonth(year, monthIndex))
        return atWall(year, monthIndex + 1, dom, clock, zone)
    }
    return atWall(year, month, dayNum, clock, zone)
}

export const DEFAULT_LATE_TOLERANCE_MIN = 10

export function lateToleranceMs(
    group?: { late_tolerance_min?: number | null } | null,
    step?: { late_tolerance_min?: number | null } | null,
): number {
    const own = step?.late_tolerance_min
    const ownMinutes = Number(own)
    if (own != null && own !== ('' as unknown) && Number.isFinite(ownMinutes)) {
        return Math.max(0, ownMinutes) * 60_000
    }
    const minutes = Number(group?.late_tolerance_min)
    const value = Number.isFinite(minutes) ? minutes : DEFAULT_LATE_TOLERANCE_MIN
    return Math.max(0, value) * 60_000
}

/** Milliseconds past the expected time while the step is still inside the late tolerance. */
export function accumulatedLatenessMs(
    step: ChecklistStep,
    dayIso: string,
    zone: string,
    nowMs: number,
    toleranceMs = DEFAULT_LATE_TOLERANCE_MIN * 60_000,
): number {
    if (step.status === 'success' || step.status === 'error') return 0
    const deadline = expectedDeadline(step, dayIso, zone)
    if (!deadline) return 0
    const late = nowMs - deadline.getTime()
    const allowance = Math.max(0, toleranceMs)
    if (late <= 0 || late > allowance) return 0
    return late
}

export function formatAccumulatedLateness(ms: number): string {
    if (ms <= 0) return ''
    const totalSec = Math.max(1, Math.floor(ms / 1000))
    const hours = Math.floor(totalSec / 3600)
    const mins = Math.floor((totalSec % 3600) / 60)
    const secs = totalSec % 60
    if (hours > 0) return mins > 0 ? `late ${hours}h ${mins}m` : `late ${hours}h`
    if (mins > 0) return `late ${mins}m`
    return `late ${secs}s`
}

export function isStepLate(
    step: ChecklistStep,
    dayIso: string,
    zone: string,
    nowMs: number,
    toleranceMs = DEFAULT_LATE_TOLERANCE_MIN * 60_000,
): boolean {
    if (step.status === 'success' || step.status === 'error') return false
    const deadline = expectedDeadline(step, dayIso, zone)
    if (!deadline) return step.status === 'overdue'
    return nowMs > deadline.getTime() + Math.max(0, toleranceMs)
}

export function toneOfStep(
    step: ChecklistStep,
    dayIso: string,
    zone: string,
    nowMs: number,
    toleranceMs = DEFAULT_LATE_TOLERANCE_MIN * 60_000,
): StepTone {
    if (step.status === 'error') return 'error'
    if (step.status === 'success') return 'success'
    if (isStepLate(step, dayIso, zone, nowMs, toleranceMs)) return 'overdue'
    return 'waiting'
}

function zoneShortName(instant: Date, zone: string): string {
    try {
        return new Intl.DateTimeFormat('en-GB', { timeZone: zone, timeZoneName: 'short' })
            .formatToParts(instant)
            .find((part) => part.type === 'timeZoneName')?.value || ''
    } catch {
        return ''
    }
}

/** When the moment happened, in the service timezone. Falls back to the viewer's zone. */
export function formatActualLabel(instant: Date, stand: string, viewerZone: string, dayIso: string): string {
    const standZoneName = (stand || '').trim()
    const zone = standZoneName || viewerZone
    const clock = formatClockLabel(instant, zone, dayIso)
    const viewer = (viewerZone || '').trim()
    if (!standZoneName || !viewer || standZoneName === viewer) return clock
    const name = zoneShortName(instant, zone)
    return name ? `${clock} ${name}` : clock
}

export function formatClockLabel(instant: Date, viewerZone: string, dayIso: string): string {
    const clock = formatInZone(instant, viewerZone, {
        hour: '2-digit',
        minute: '2-digit',
        hourCycle: 'h23',
    })
    const userDay = ymdInZone(instant, viewerZone)
    if (userDay === dayIso) return clock
    const [, month, dayNum] = userDay.split('-').map(Number)
    return `${dayNum} ${SCHEDULE_MONTHS[month - 1] || ''} ${clock}`.trim()
}

export function formatExpectedLabel(step: ChecklistStep, dayIso: string, stand: string, viewerZone: string): string {
    const instant = expectedInstant(step)
    if (instant) return formatClockLabel(instant, viewerZone, dayIso)
    if (step.kind === 'interval' || !step.schedule) {
        const hours = Number(step.gap_hours || 0)
        if (hours <= 0) return '—'
        if (hours >= 1) {
            const rounded = Math.round(hours * 10) / 10
            return `every ${rounded} h`
        }
        const minutes = Math.round(hours * 60)
        if (minutes >= 1) return `every ${minutes} min`
        return `every ${Math.max(1, Math.round(hours * 3600))} s`
    }
    const deadline = stand ? expectedDeadline(step, dayIso, stand) : null
    if (!deadline) {
        const clock = (step.expected_at || '').slice(0, 5) || '—'
        if (step.schedule === 'week') return `${SCHEDULE_WEEKDAYS[Number(step.due_weekday) || 0] || ''} ${clock}`.trim()
        if (step.schedule === 'month') return `day ${step.due_day || 1} ${clock}`
        if (step.schedule === 'year') {
            return `${SCHEDULE_MONTHS[(Number(step.due_month) || 1) - 1] || ''} ${step.due_day || 1} ${clock}`.trim()
        }
        return clock
    }
    const clock = formatInZone(deadline, viewerZone, {
        hour: '2-digit',
        minute: '2-digit',
        hourCycle: 'h23',
    })
    const userDay = ymdInZone(deadline, viewerZone)
    if (step.schedule === 'week') {
        const weekday = formatInZone(deadline, viewerZone, { weekday: 'short' })
        return `${weekday} ${clock}`
    }
    if (step.schedule === 'month' || step.schedule === 'year' || userDay !== dayIso) {
        const [, month, dayNum] = userDay.split('-').map(Number)
        return `${dayNum} ${SCHEDULE_MONTHS[month - 1] || ''} ${clock}`.trim()
    }
    return clock
}
