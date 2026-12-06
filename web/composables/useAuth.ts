const JWT_STORAGE_KEY = 'jwtToken'
const USERNAME_STORAGE_KEY = 'login-username'

function detectBrowserName(): string {
    if (typeof navigator === 'undefined') return 'unknown'
    const ua = navigator.userAgent || ''
    if (/Edg\//.test(ua)) return 'edge'
    if (/OPR\//.test(ua)) return 'opera'
    if (/Chrome\//.test(ua)) return 'chrome'
    if (/Firefox\//.test(ua)) return 'firefox'
    if (/Safari\//.test(ua)) return 'safari'
    return 'unknown'
}

function clientUserAgentTag(): string {
    return `allgreen-web-${detectBrowserName()}`
}

// Global auth state (shared across all useAuth calls)
const token = ref('')
const lastUsername = ref('')
const authReady = ref(false)
let authInitialized = false

/** Re-evaluate JWT expiry on a timer (Date.now() is not reactive). */
const sessionClock = ref(0)

/** Extract JWT from typical response fields (including nested). */
function extractJwtFromAuthResponse(data: unknown): string | null {
    const fromRecord = (o: Record<string, unknown>): string | null => {
        const keys = ['jwtToken', 'jwt', 'token', 'accessToken', 'access_token', 'id_token'] as const
        for (const k of keys) {
            const v = o[k]
            if (typeof v === 'string' && v.trim().length > 0) return v.trim()
        }
        return null
    }

    if (!data || typeof data !== 'object') return null
    const d = data as Record<string, unknown>
    const top = fromRecord(d)
    if (top) return top

    const result = d.result
    if (typeof result === 'string' && result.trim().length > 0) return result.trim()
    if (result && typeof result === 'object') {
        const r = fromRecord(result as Record<string, unknown>)
        if (r) return r
        const nested = (result as Record<string, unknown>).data
        if (nested && typeof nested === 'object') {
            const nr = fromRecord(nested as Record<string, unknown>)
            if (nr) return nr
        }
    }

    const inner = d.data
    if (typeof inner === 'string' && inner.trim().length > 0) return inner.trim()
    if (inner && typeof inner === 'object') return fromRecord(inner as Record<string, unknown>)

    return null
}

function extractJwtFromResponseHeaders(response: Response): string | null {
    const raw = response.headers.get('Authorization') ?? response.headers.get('authorization')
    if (!raw) return null
    const m = /^Bearer\s+(.+)$/i.exec(raw.trim())
    return m?.[1]?.trim() ?? null
}

/** JWT exp in seconds; convert from ms if needed. */
function normalizeJwtExpSeconds(raw: unknown): number | null {
    if (raw === undefined || raw === null) return null
    let n: number
    if (typeof raw === 'number') n = raw
    else if (typeof raw === 'string' && /^\d+$/.test(raw.trim())) n = Number(raw.trim())
    else return null
    if (!Number.isFinite(n)) return null
    if (n > 1e12) n = Math.floor(n / 1000)
    return n
}

function decodeJwtPayload(jwt: string): Record<string, unknown> | null {
    const parts = jwt.split('.')
    if (parts.length < 2) return null
    const b64url = parts[1]
    // base64url -> base64
    const b64 = b64url.replace(/-/g, '+').replace(/_/g, '/').padEnd(Math.ceil(b64url.length / 4) * 4, '=')
    try {
        const json = decodeURIComponent(
            Array.from(atob(b64))
                .map((c) => `%${c.charCodeAt(0).toString(16).padStart(2, '0')}`)
                .join('')
        )
        const parsed = JSON.parse(json)
        return parsed && typeof parsed === 'object' ? parsed : null
    } catch {
        return null
    }
}

const userInfo = computed(() => {
    const t = token.value?.trim()
    if (!t || typeof window === 'undefined') return null
    const payload = decodeJwtPayload(t)
    if (!payload) return null
    const username = typeof payload.username === 'string' ? payload.username : ''
    const name = typeof payload.name === 'string' ? payload.name : ''
    const role = typeof payload.role === 'string' ? payload.role : ''
    const exp = normalizeJwtExpSeconds(payload.exp)
    const rawSession = payload.sessionToken ?? payload.session_token
    const sessionToken = typeof rawSession === 'string' ? rawSession.trim() : ''
    return { username, name, role, exp, sessionToken }
})

const sessionToken = computed(() => userInfo.value?.sessionToken ?? '')

const isTokenExpired = computed(() => {
    sessionClock.value
    const u = userInfo.value
    if (!u?.exp) return false
    const nowSec = Math.floor(Date.now() / 1000)
    return u.exp <= nowSec
})

const isAuthenticated = computed(() => {
    const t = token.value?.trim()
    if (!t) return false
    return !isTokenExpired.value
})

function ensureAuthInitialized() {
    if (authInitialized || !import.meta.client) return
    authInitialized = true

    const { push } = useToast()

    try {
        const stored = localStorage.getItem(JWT_STORAGE_KEY)
        if (stored) token.value = stored
        const storedUsername = localStorage.getItem(USERNAME_STORAGE_KEY)
        if (storedUsername) lastUsername.value = storedUsername
    } catch {}
    authReady.value = true

    setInterval(() => {
        sessionClock.value++
    }, 30_000)

    watch(token, (v) => {
        try {
            if (v) localStorage.setItem(JWT_STORAGE_KEY, v)
            else localStorage.removeItem(JWT_STORAGE_KEY)
        } catch {}
    })
    watch(lastUsername, (v) => {
        try {
            if (v) localStorage.setItem(USERNAME_STORAGE_KEY, v)
            else localStorage.removeItem(USERNAME_STORAGE_KEY)
        } catch {}
    })
    watch(
        isTokenExpired,
        (expired, wasExpired) => {
            if (!expired || !token.value?.trim()) return
            const wasLoggedIn = !wasExpired
            token.value = ''
            if (wasLoggedIn) {
                push({
                    title: 'Session expired',
                    detail: 'Sign in again to continue.',
                    variant: 'warning',
                    durationMs: 9000,
                })
            }
        },
        { immediate: true }
    )
}

export function useAuth() {
    ensureAuthInitialized()

    const { fetchWithFailover } = useApiBaseUrl()
    const { showServerError, showRequestFailed } = useToast()

    async function login(username: string, password: string): Promise<{ success: boolean; error?: string }> {
        const u = String(username ?? '').trim()
        const p = String(password ?? '')
        if (!u || !p) {
            return { success: false, error: 'Enter username and password' }
        }
        try {
            const response = await fetchWithFailover('/user/auth_with_pin', {
                method: 'POST',
                headers: {
                    'Content-Type': 'application/json',
                    // Browsers forbid setting the User-Agent header.
                    // Send client id via X-User-Agent instead.
                    'X-User-Agent': clientUserAgentTag(),
                },
                body: JSON.stringify({ username: u, pin: p }),
            })
            const data = await response.json().catch(() => ({}))
            if (!response.ok) {
                const msg =
                    data?.error?.message ??
                    data?.message ??
                    (typeof data?.error === 'string' ? data.error : null) ??
                    (typeof data?.detail === 'string' ? data.detail : null) ??
                    ''
                const reason = data?.error?.reason ?? `Error ${response.status}`
                showServerError(msg, reason)
                return { success: false, error: (typeof msg === 'string' && msg.trim()) ? msg : reason }
            }
            const payload = data?.result ?? data
            const jwtFromBody =
                (typeof payload === 'string' ? payload : null) ??
                (payload && typeof payload === 'object'
                    ? ((payload as Record<string, unknown>).jwtToken ??
                          (payload as Record<string, unknown>).jwt ??
                          (payload as Record<string, unknown>).token ??
                          (payload as Record<string, unknown>).accessToken)
                    : null)
            const jwt =
                (typeof jwtFromBody === 'string' ? jwtFromBody : null) ??
                extractJwtFromAuthResponse(data) ??
                extractJwtFromResponseHeaders(response)
            if (!jwt || typeof jwt !== 'string') {
                showServerError('Server did not return a token')
                return { success: false, error: 'Server did not return a token' }
            }
            token.value = jwt
            lastUsername.value = u
            return { success: true }
        } catch (e) {
            showRequestFailed('Sign-in failed', e)
            const msg = e instanceof Error ? e.message : 'Network error'
            return { success: false, error: msg }
        }
    }

    function logout() {
        token.value = ''
    }

    /** A missing session ends the sign-in. A missing permission does not. */
    function sessionRejected(response: Response, json: { error?: { message?: string } } | null): boolean {
        const message = json?.error?.message ?? ''
        if (response.status === 401 || message === 'Пользователь не существует') {
            logout()
            return true
        }
        return false
    }

    return { token, isAuthenticated, login, logout, sessionRejected, lastUsername, userInfo, sessionToken, authReady }
}
