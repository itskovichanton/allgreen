/** Page decorations, remembered in this browser. On unless the user turns them off. */
export function useAppearance() {
    const topDecor = useState('allgreen-decor-top', () => true)
    const bottomDecor = useState('allgreen-decor-bottom', () => true)

    onMounted(() => {
        topDecor.value = localStorage.getItem('allgreen-decor-top') !== '0'
        bottomDecor.value = localStorage.getItem('allgreen-decor-bottom') !== '0'
    })

    watch(topDecor, (value) => {
        localStorage.setItem('allgreen-decor-top', value ? '1' : '0')
    })
    watch(bottomDecor, (value) => {
        localStorage.setItem('allgreen-decor-bottom', value ? '1' : '0')
    })

    return { topDecor, bottomDecor }
}
