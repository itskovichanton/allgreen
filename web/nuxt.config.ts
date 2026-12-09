export default defineNuxtConfig({
  compatibilityDate: '2024-11-01',
  devtools: { enabled: true },
  devServer: {
    host: '0.0.0.0',
    port: 3000,
  },
  vite: {
    server: {
      allowedHosts: true,
    },
  },
  app: {
    head: {
      title: 'Allgreen',
      link: [
        { rel: 'icon', type: 'image/png', href: '/logo.png' },
        { rel: 'manifest', href: '/manifest.webmanifest' },
        { rel: 'apple-touch-icon', href: '/logo.png' },
      ],
      meta: [
        { name: 'mobile-web-app-capable', content: 'yes' },
        { name: 'apple-mobile-web-app-capable', content: 'yes' },
        { name: 'apple-mobile-web-app-title', content: 'Allgreen' },
        { name: 'theme-color', content: '#111111' },
      ],
    },
  },
  runtimeConfig: {
    public: {
      serviceApiUrl: 'http://localhost:8081',
      adminApiUrl: 'http://localhost:8082',
      sentryUrl: '',
    },
  },
})
