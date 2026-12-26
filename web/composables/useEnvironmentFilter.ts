const STORAGE_KEY = 'allgreen-env-filter'

function readSelected(): string[] {
    if (!import.meta.client) return ['prod']
    try {
        const raw = localStorage.getItem(STORAGE_KEY)
        if (!raw) return ['prod']
        const parsed = JSON.parse(raw) as unknown
        if (!Array.isArray(parsed)) return ['prod']
        const values = parsed
            .map((value) => String(value).trim().toLowerCase())
            .filter(Boolean)
        const unique = [...new Set(values)]
        return unique.length ? unique : ['prod']
    } catch {
        return ['prod']
    }
}

const selected = ref<string[]>(readSelected())
const known = ref<string[]>(['prod'])

function persist() {
    if (!import.meta.client) return
    try {
        localStorage.setItem(STORAGE_KEY, JSON.stringify(selected.value))
    } catch {
        /* private mode */
    }
}

if (import.meta.client) persist()

function remember(values: unknown) {
    if (!Array.isArray(values)) return
    const next = new Set<string>()
    for (const value of values) {
        const text = String(value ?? '').trim().toLowerCase()
        if (text) next.add(text)
    }
    if (!next.size) next.add('prod')
    const nextKnown = [...next].sort()
    if (nextKnown.join('\0') !== known.value.join('\0')) known.value = nextKnown
    const kept = selected.value.filter((env) => next.has(env))
    const nextSelected = kept.length ? kept : (next.has('prod') ? ['prod'] : [known.value[0]])
    if (nextSelected.join('\0') !== selected.value.join('\0')) selected.value = nextSelected
    persist()
}

function toggle(env: string) {
    const key = env.trim().toLowerCase()
    if (!key) return
    const next = new Set(selected.value)
    if (next.has(key)) {
        if (next.size === 1) return
        next.delete(key)
    } else {
        next.add(key)
    }
    selected.value = [...next]
    persist()
}

/** A card with no environment stays with production, which is the default view. */
export function allowsEnvironment(env: string | undefined | null): boolean {
    const chosen = selected.value.length ? selected.value : ['prod']
    const key = (env || '').trim().toLowerCase()
    if (!key) return chosen.includes('prod')
    return chosen.includes(key)
}

/** `allgreen__name_fsclientru__env_dev__...` → `dev`. */
export function envFromUnit(name: string | undefined | null): string {
    const match = String(name || '').match(/__env_(.+?)__/i)
    return match ? match[1].toLowerCase() : ''
}

export function useEnvironmentFilter() {
    return { selected, known, toggle, remember }
}
