/**
 * paas-admin-api client (port 8082).
 * The `sessionToken` header carries the `sessionToken` claim from the JWT obtained via auth_with_pin.
 */
export function useAdminApi() {
    const { fetchWithFailover, activeBaseUrl, serverUrls, preferenceIndex, lastConnectionError, setApiPreference } =
        useApiBaseUrl('admin')
    const { sessionToken } = useAuth()

    async function fetchAdmin(path: string, init?: RequestInit, timeoutMs?: number): Promise<Response> {
        const headers = new Headers(init?.headers)
        const token = sessionToken.value.trim()
        if (token) headers.set('sessionToken', token)
        return fetchWithFailover(path, { ...init, headers }, timeoutMs)
    }

    return {
        fetchAdmin,
        activeBaseUrl,
        serverUrls,
        preferenceIndex,
        lastConnectionError,
        setApiPreference,
    }
}
