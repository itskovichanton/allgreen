import type { Project } from '~/types/project'

interface HealthResult {
    checker: string
    passed: boolean
    output?: unknown
}

interface HealthReport {
    results: HealthResult[]
}

function findJsonEnd(str: string, start: number): number | null {
    const open = str[start]
    if (open !== '{' && open !== '[') return null
    const close = open === '{' ? '}' : ']'
    let depth = 1
    let i = start + 1
    while (i < str.length && depth > 0) {
        const c = str[i]
        if (c === '"') {
            i++
            while (i < str.length) {
                if (str[i] === '\\') i += 2
                else if (str[i] === '"') {
                    i++
                    break
                } else i++
            }
            continue
        }
        if (c === open) depth++
        else if (c === close) depth--
        i++
    }
    return depth === 0 ? i : null
}

function isHealthResult(value: unknown): value is HealthResult {
    if (typeof value !== 'object' || value === null || Array.isArray(value)) return false
    const row = value as Record<string, unknown>
    return typeof row.checker === 'string' && typeof row.passed === 'boolean'
}

function isHealthReport(value: unknown): value is HealthReport {
    if (typeof value !== 'object' || value === null || Array.isArray(value)) return false
    const results = (value as Record<string, unknown>).results
    return Array.isArray(results) && results.length > 0 && results.every(isHealthResult)
}

/** JSON report at the start of message and trailing text (e.g. "Machine: …"). */
function extractHealthcheck(message: string): { report: HealthReport; suffix: string } | null {
    const start = message.indexOf('{')
    if (start < 0) return null
    if (message.slice(0, start).trim() !== '') return null
    const end = findJsonEnd(message, start)
    if (end === null) return null
    try {
        const parsed: unknown = JSON.parse(message.slice(start, end))
        if (!isHealthReport(parsed)) return null
        return { report: parsed, suffix: message.slice(end).trim() }
    } catch {
        return null
    }
}

function formatOutput(output: unknown): string {
    if (output == null) return ''
    if (typeof output === 'string') return output
    if (typeof output === 'number' || typeof output === 'boolean') return String(output)
    try {
        return JSON.stringify(output)
    } catch {
        return ''
    }
}

const WARNING_PREFIX = /^\s*warning:\s*/i

/** `warn()` prefixes the check text with `warning:`. `warning:ok` is a healthy sentinel. */
export function presentCheckText(text: string): { warning: boolean; text: string } {
    const match = WARNING_PREFIX.exec(text)
    if (!match) return { warning: false, text }
    const body = text.slice(match[0].length)
    if (body.trim().toLowerCase() === 'ok') return { warning: false, text: body }
    return { warning: true, text: body }
}

function withSeverity(item: Project, message: string, warning: boolean, failed: boolean): Project {
    return {
        ...item,
        message,
        hasWarning: warning,
        hasError: warning ? false : failed,
    }
}

function expandHealthcheckItem(item: Project): Project[] {
    if (typeof item.message !== 'string' || item.message.trim() === '') return [item]
    const extracted = extractHealthcheck(item.message)
    if (!extracted) {
        const presented = presentCheckText(item.message)
        const warning = presented.warning || item.hasWarning === true
        if (!warning && presented.text === item.message) return [item]
        return [withSeverity(item, presented.text, warning, item.hasError)]
    }

    const { report, suffix } = extracted
    const visible = report.results.filter((result) => result.checker !== '_important_moments')
    if (visible.length === 0) return []

    const totals = new Map<string, number>()
    for (const result of visible) {
        totals.set(result.checker, (totals.get(result.checker) ?? 0) + 1)
    }
    const seen = new Map<string, number>()
    const baseName = item.name?.trim() ?? ''

    return visible.map((result) => {
        const n = seen.get(result.checker) ?? 0
        seen.set(result.checker, n + 1)
        const total = totals.get(result.checker) ?? 1
        const checkerLabel = total > 1 ? `${result.checker} (${n + 1})` : result.checker
        const name = baseName ? `${baseName} · ${checkerLabel}` : checkerLabel
        const presented = presentCheckText(formatOutput(result.output))
        const warning = presented.warning
        const message = [presented.text, suffix].filter((part) => part.trim() !== '').join('\n\n')
        return withSeverity(
            {
                ...item,
                id: `${item.id}::${result.checker}::${n}`,
                name,
                checker: result.checker,
            },
            message,
            warning,
            result.passed === false,
        )
    })
}

/** One get_items entry with results[] → separate card per check. Error when passed is false, warning when the output starts with `warning:`. */
export function expandHealthcheckItems(items: Project[] | null | undefined): Project[] {
    if (!Array.isArray(items)) return []
    return items.flatMap(expandHealthcheckItem)
}
