/** Статус синхронизации в шапке. Страница «Здоровье сервисов» включает его, остальные — нет. */
const headerChrome = reactive({
    showStatus: false,
    isLoading: false,
    hasLoadError: false,
    statusText: '',
})

export function useHeaderChrome() {
    return headerChrome
}
