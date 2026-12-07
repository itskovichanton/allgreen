import { clockInZone, formatInZone } from '~/utils/zonedTime'

const nowTick = ref(Date.now())
let timer: ReturnType<typeof setInterval> | null = null

export function useFormatTime() {
    const { resolved: timeZone } = useTimezone()
    const server = useServerClock()

    function formatTime(date: Date) {
        return clockInZone(date, timeZone.value)
    }

    function ago(fromMs: number, date: Date): string {
        const sec = Math.floor((fromMs - date.getTime()) / 1000)
        if (sec < 5) return 'just now'
        if (sec < 60) return `${sec}s ago`
        const min = Math.floor(sec / 60)
        if (min < 60) return `${min}m ago`
        const h = Math.floor(min / 60)
        return `${h}h ago`
    }

    function formatTimeAgo(date: Date): string {
        return ago(nowTick.value, date)
    }

    /** Age of a timestamp that was produced on the platform clock (`now` in /healthcheck). */
    function formatServerTimeAgo(date: Date): string {
        return ago(server.nowTick.value, date)
    }

    function formatDateTime(date: Date) {
        return formatInZone(date, timeZone.value, {
            month: 'short',
            day: 'numeric',
            year: 'numeric',
            hour: '2-digit',
            minute: '2-digit',
            second: '2-digit',
            hourCycle: 'h23',
        })
    }

    function startTickInterval() {
        if (!import.meta.client) return 0
        server.ensureTick()
        if (!timer) {
            timer = setInterval(() => {
                nowTick.value = Date.now()
            }, 1000)
        }
        return 0
    }

    return {
        formatTime,
        formatTimeAgo,
        formatServerTimeAgo,
        formatDateTime,
        startTickInterval,
        nowTick: server.nowTick,
    }
}
