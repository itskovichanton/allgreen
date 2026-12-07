import { parseApiDate } from '~/utils/zonedTime'

/** Browser clock minus the platform clock. Updated from `now` on API payloads. */
const offsetMs = ref(0)
const nowTick = ref(Date.now())
let timer: ReturnType<typeof setInterval> | null = null

function currentMs() {
    return Date.now() + offsetMs.value
}

export function noteServerNow(value: unknown) {
    const date = parseApiDate(typeof value === 'string' ? value : null)
    if (!date) return
    offsetMs.value = date.getTime() - Date.now()
    nowTick.value = currentMs()
}

export function useServerClock() {
    function ensureTick() {
        if (!import.meta.client || timer) return
        nowTick.value = currentMs()
        timer = setInterval(() => {
            nowTick.value = currentMs()
        }, 1000)
    }

    return { nowTick, offsetMs, ensureTick, noteServerNow }
}
