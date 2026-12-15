export interface MuteCheck {
    service: string
    unit: string
    category: string
    checker: string
}

export interface TrackCard {
    service?: string
    unit?: string
    category?: string
    checker?: string
    name?: string
}

const LEADING_EMOJI = /^(?:🖥|⚙)\uFE0F?\s*/u
const BRACKET_CHECK = /\[\s*([^\[\]]+?)\s*\]\s*$/

export function cardCheck(project: TrackCard): MuteCheck | null {
    const service = (project.service || '').trim().toLowerCase()
    let checker = (project.checker || '').trim()
    if (!checker) {
        const match = (project.name || '').replace(LEADING_EMOJI, '').match(BRACKET_CHECK)
        checker = match?.[1]?.trim() || ''
    }
    const unit = (project.unit || '').trim()
    const category = (project.category || '').trim().toLowerCase()
    if (!service || !checker || (!unit && !category)) return null
    return { service, unit, category, checker }
}

function sameChecker(left: string, right: string) {
    return left.trim().toLowerCase() === right.trim().toLowerCase() && left.trim() !== ''
}

/** Same rule as the service that decides whether a duty message names this check. */
export function isDutyMuted(card: MuteCheck | null, rows: MuteCheck[]): boolean {
    if (!card) return false
    return rows.some((row) => {
        if (!sameChecker(row.checker || '', card.checker)) return false
        const rowUnit = (row.unit || '').trim()
        if (rowUnit) return Boolean(card.unit) && rowUnit === card.unit
        return (row.service || '').trim().toLowerCase() === card.service
            && (row.category || '').trim().toLowerCase() === card.category
            && card.category !== ''
    })
}
