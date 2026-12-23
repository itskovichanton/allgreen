/** Case-insensitive substring match over checklist text already shown in the UI. */

export function searchNeedle(query: string): string {
    return query.trim().toLocaleLowerCase()
}

export function matchesNeedle(needle: string, ...parts: Array<string | number | null | undefined>): boolean {
    if (!needle) return true
    return parts.some((part) => String(part ?? '').toLocaleLowerCase().includes(needle))
}
