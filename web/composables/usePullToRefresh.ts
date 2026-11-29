const PULL_THRESHOLD = 55
const PULL_MAX = 80
const PULL_DAMP = 0.45

export function usePullToRefresh(onRefresh: () => void | Promise<void>) {
    const pullDistance = ref(0)
    const pullStartY = ref<number | null>(null)

    function getScrollTop(): number {
        return window.scrollY ?? document.documentElement.scrollTop ?? 0
    }

    function onPullStart(clientY: number) {
        if (getScrollTop() > 0) return
        pullStartY.value = clientY
        pullDistance.value = 0
    }

    function onPullMove(clientY: number) {
        if (pullStartY.value === null) return
        if (getScrollTop() > 0) {
            pullStartY.value = null
            pullDistance.value = 0
            return
        }
        const delta = clientY - pullStartY.value
        if (delta > 0) {
            pullDistance.value = Math.min(delta * PULL_DAMP, PULL_MAX)
        } else {
            pullDistance.value = 0
        }
    }

    function onPullEnd() {
        if (pullStartY.value === null) return
        if (pullDistance.value >= PULL_THRESHOLD) {
            onRefresh()
        }
        pullStartY.value = null
        pullDistance.value = 0
    }

    function handleTouchStart(e: TouchEvent) {
        if (e.touches.length) onPullStart(e.touches[0].clientY)
    }

    function handleTouchMove(e: TouchEvent) {
        if (e.touches.length) onPullMove(e.touches[0].clientY)
        if (pullStartY.value !== null && pullDistance.value > 0) e.preventDefault()
    }

    function handleTouchEnd() {
        onPullEnd()
    }

    function handleMouseDown(e: MouseEvent) {
        onPullStart(e.clientY)
    }

    function handleMouseMove(e: MouseEvent) {
        onPullMove(e.clientY)
    }

    function handleMouseUp() {
        onPullEnd()
    }

    function setupListeners() {
        window.addEventListener('touchstart', handleTouchStart, { passive: true })
        window.addEventListener('touchmove', handleTouchMove, { passive: false })
        window.addEventListener('touchend', handleTouchEnd, { passive: true })
        window.addEventListener('mousedown', handleMouseDown)
        window.addEventListener('mousemove', handleMouseMove)
        window.addEventListener('mouseup', handleMouseUp)
        return () => {
            window.removeEventListener('touchstart', handleTouchStart)
            window.removeEventListener('touchmove', handleTouchMove)
            window.removeEventListener('touchend', handleTouchEnd)
            window.removeEventListener('mousedown', handleMouseDown)
            window.removeEventListener('mousemove', handleMouseMove)
            window.removeEventListener('mouseup', handleMouseUp)
        }
    }

    return {
        pullDistance,
        PULL_THRESHOLD,
        handleTouchStart,
        handleTouchMove,
        handleTouchEnd,
        handleMouseDown,
        handleMouseMove,
        handleMouseUp,
        setupListeners,
    }
}
