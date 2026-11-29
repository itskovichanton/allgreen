/** Sync status in the header. Enabled on the Service health page, not on others. */
const headerChrome = reactive({
    showStatus: false,
    isLoading: false,
    hasLoadError: false,
    statusText: '',
})

export function useHeaderChrome() {
    return headerChrome
}
