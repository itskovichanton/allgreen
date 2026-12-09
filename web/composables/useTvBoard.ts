/** Timeline presentation for a television. Shared so the shell can hide its chrome. */
const tvBoard = reactive({
    active: false,
})

export function useTvBoard() {
    return tvBoard
}
