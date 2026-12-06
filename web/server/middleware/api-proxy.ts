import { getRequestURL, proxyRequest } from 'h3'

function internalUrl(name: string, fallback: string): string {
    return (process.env[name] || fallback).replace(/\/$/, '')
}

/** Browser calls that still use the site address (:3000) belong to an API. */
function backend(path: string): string | null {
    const service = internalUrl('SERVICEAPI_INTERNAL_URL', 'http://serviceapi:8081')
    const admin = internalUrl('ADMINAPI_INTERNAL_URL', 'http://adminapi:8082')
    if (path === '/user/auth_with_pin') return service
    if (path === '/links/node' || path.startsWith('/links/node/')) return admin
    if (path === '/links' || path.startsWith('/links/')) return service
    if (path.startsWith('/checklistapp/')) return service
    if (path.startsWith('/healthcheck/')) return service
    if (path.startsWith('/deploy-url/')) return service
    if (path.startsWith('/webhook/')) return service
    if (path === '/deploy/list') return service
    if (path === '/machine/status') return service
    if (path.startsWith('/login/')) return admin
    if (path.startsWith('/service/')) return admin
    if (path.startsWith('/settings/')) return admin
    if (path.startsWith('/telegram/')) return admin
    if (path === '/commons' || path.startsWith('/commons/')) return admin
    if (path === '/user' || path.startsWith('/user/')) return admin
    if (path.startsWith('/machine/')) return admin
    if (path.startsWith('/deploy/')) return admin
    return null
}

export default defineEventHandler((event) => {
    const url = getRequestURL(event)
    const dest = backend(url.pathname)
    if (!dest) return
    return proxyRequest(event, `${dest}${url.pathname}${url.search}`)
})
