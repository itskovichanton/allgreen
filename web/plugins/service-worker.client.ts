import { warmNotificationServiceWorker } from '~/composables/useBrowserNotifications'

export default defineNuxtPlugin(() => {
    warmNotificationServiceWorker()
})
