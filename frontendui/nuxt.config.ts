export default defineNuxtConfig({
  compatibilityDate: '2024-11-01',
  devtools: { enabled: true },
  app: {
    head: {
      link: [
        { rel: 'manifest', href: '/manifest.webmanifest' },
        { rel: 'apple-touch-icon', href: '/mbulak.jpeg' },
      ],
      meta: [
        { name: 'mobile-web-app-capable', content: 'yes' },
        { name: 'apple-mobile-web-app-capable', content: 'yes' },
        { name: 'apple-mobile-web-app-title', content: 'Сервисы' },
        { name: 'theme-color', content: '#111111' },
      ],
    },
  },
  runtimeConfig: {
    public: {
      /** Справочно; фактический набор URL — `API_BASE_URLS` в `composables/useApiBaseUrl.ts`. */
      serverUrl: 'http://localhost:1122',
    },
  },
})
