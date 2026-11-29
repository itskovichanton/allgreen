/**
 * Клиент paas-admin-api (порт 8082).
 * В заголовок `sessionToken` кладётся claim `sessionToken` из JWT, полученного через auth_with_pin.
 */
export function useAdminApi() {
    const { fetchWithFailover, activeBaseUrl, serverUrls, preferenceIndex, lastConnectionError, setApiPreference } =
        useApiBaseUrl('admin')
    const { sessionToken } = useAuth()

    async function fetchAdmin(path: string, init?: RequestInit): Promise<Response> {
        const headers = new Headers(init?.headers)
        const token = sessionToken.value.trim()
        if (token) headers.set('sessionToken', token)
        return fetchWithFailover(path, { ...init, headers })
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
