/** Build and format instants in a chosen IANA timezone. */

function zoneOffsetMs(instant: Date, timeZone: string): number {
    const dtf = new Intl.DateTimeFormat('en-US', {
        timeZone,
        year: 'numeric',
        month: '2-digit',
        day: '2-digit',
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        hourCycle: 'h23',
    })
    const parts = Object.fromEntries(
        dtf.formatToParts(instant)
            .filter((part) => part.type !== 'literal')
            .map((part) => [part.type, part.value]),
    ) as Record<string, string>
    const asUtc = Date.UTC(
        Number(parts.year),
        Number(parts.month) - 1,
        Number(parts.day),
        Number(parts.hour),
        Number(parts.minute),
        Number(parts.second),
    )
    return asUtc - instant.getTime()
}

/** Wall-clock time in `timeZone` → UTC Date. */
export function wallTimeInZone(
    year: number,
    month: number,
    day: number,
    hour: number,
    minute: number,
    second: number,
    timeZone: string,
): Date {
    let utc = Date.UTC(year, month - 1, day, hour, minute, second)
    for (let i = 0; i < 3; i++) {
        const offset = zoneOffsetMs(new Date(utc), timeZone)
        utc = Date.UTC(year, month - 1, day, hour, minute, second) - offset
    }
    return new Date(utc)
}

/** Parse API timestamps. Naive values are treated as UTC. */
export function parseApiDate(value: string | Date | null | undefined): Date | null {
    if (!value) return null
    if (value instanceof Date) return Number.isNaN(value.getTime()) ? null : value
    let raw = String(value).trim()
    if (!raw) return null
    raw = raw.replace(' ', 'T')
    const hasZone = /(?:Z|[+-]\d{2}:?\d{2})$/i.test(raw)
    const normalized = hasZone ? raw : `${raw}Z`
    const date = new Date(normalized)
    return Number.isNaN(date.getTime()) ? null : date
}

export function formatInZone(
    date: Date,
    timeZone: string,
    options: Intl.DateTimeFormatOptions,
): string {
    return date.toLocaleString('en-GB', { ...options, timeZone })
}

export function clockInZone(date: Date, timeZone: string): string {
    return formatInZone(date, timeZone, {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        hourCycle: 'h23',
    })
}

export function ymdInZone(date: Date, timeZone: string): string {
    const parts = Object.fromEntries(
        new Intl.DateTimeFormat('en-CA', {
            timeZone,
            year: 'numeric',
            month: '2-digit',
            day: '2-digit',
        })
            .formatToParts(date)
            .filter((part) => part.type !== 'literal')
            .map((part) => [part.type, part.value]),
    ) as Record<string, string>
    return `${parts.year}-${parts.month}-${parts.day}`
}
