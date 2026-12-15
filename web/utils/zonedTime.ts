/** Build and format instants in a chosen IANA timezone. */

const formatters = new Map<string, Intl.DateTimeFormat>()

function formatter(locale: string, options: Intl.DateTimeFormatOptions): Intl.DateTimeFormat {
    const key = `${locale}\0${options.timeZone}\0${JSON.stringify(options)}`
    let cached = formatters.get(key)
    if (!cached) {
        cached = new Intl.DateTimeFormat(locale, options)
        formatters.set(key, cached)
    }
    return cached
}

const offsetByHour = new Map<string, number>()
const ymdCache = new Map<string, string>()
const formatCache = new Map<string, string>()

function zoneOffsetMs(instant: Date, timeZone: string): number {
    const hour = Math.floor(instant.getTime() / 3_600_000)
    const key = `${timeZone}\0${hour}`
    const cached = offsetByHour.get(key)
    if (cached !== undefined) return cached
    const dtf = formatter('en-US', {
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
    const offset = asUtc - instant.getTime()
    offsetByHour.set(key, offset)
    return offset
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
    const key = `${timeZone}\0${date.getTime()}\0${options.hour || ''}\0${options.minute || ''}\0${options.second || ''}\0${options.day || ''}\0${options.month || ''}\0${options.year || ''}\0${options.hourCycle || ''}\0${options.timeZoneName || ''}`
    const cached = formatCache.get(key)
    if (cached !== undefined) return cached
    const text = formatter('en-GB', { ...options, timeZone }).format(date)
    formatCache.set(key, text)
    return text
}

export function clockInZone(date: Date, timeZone: string): string {
    return formatInZone(date, timeZone, {
        hour: '2-digit',
        minute: '2-digit',
        second: '2-digit',
        hourCycle: 'h23',
    })
}

/** Fixed offset ``+HH:MM`` / ``-HH:MM`` in minutes, or null when `zone` is an IANA name. */
export function offsetMinutes(zone: string): number | null {
    const match = /^([+-])(\d{2}):(\d{2})$/.exec((zone || '').trim())
    if (!match) return null
    const sign = match[1] === '-' ? -1 : 1
    return sign * (Number(match[2]) * 60 + Number(match[3]))
}

/** Wall clock at a fixed UTC offset (minutes east of UTC) → UTC Date. */
export function wallTimeAtOffset(
    year: number,
    month: number,
    day: number,
    hour: number,
    minute: number,
    second: number,
    offsetMin: number,
): Date {
    return new Date(Date.UTC(year, month - 1, day, hour, minute, second) - offsetMin * 60000)
}

export function ymdInZone(date: Date, timeZone: string): string {
    const key = `${timeZone}\0${date.getTime()}`
    const cached = ymdCache.get(key)
    if (cached !== undefined) return cached
    const parts = Object.fromEntries(
        formatter('en-CA', {
            timeZone,
            year: 'numeric',
            month: '2-digit',
            day: '2-digit',
        })
            .formatToParts(date)
            .filter((part) => part.type !== 'literal')
            .map((part) => [part.type, part.value]),
    ) as Record<string, string>
    const ymd = `${parts.year}-${parts.month}-${parts.day}`
    ymdCache.set(key, ymd)
    return ymd
}
