const nowTick = ref(Date.now())

export function useFormatTime() {
    function formatTime(date: Date) {
        return date.toLocaleTimeString('ru-RU', {
            hour: '2-digit',
            minute: '2-digit',
            second: '2-digit',
        })
    }

    function formatTimeAgo(date: Date): string {
        const sec = Math.floor((nowTick.value - date.getTime()) / 1000)
        if (sec < 5) return 'только что'
        if (sec < 60) return `${sec} сек назад`
        const min = Math.floor(sec / 60)
        if (min < 60) return `${min} мин назад`
        const h = Math.floor(min / 60)
        return `${h} ч назад`
    }

    function formatDateTime(date: Date) {
        return date.toLocaleString('en-US', {
            month: 'short',
            day: 'numeric',
            year: 'numeric',
            hour: '2-digit',
            minute: '2-digit',
            second: '2-digit',
        })
    }

    function startTickInterval() {
        return setInterval(() => {
            nowTick.value = Date.now()
        }, 1000)
    }

    return { formatTime, formatTimeAgo, formatDateTime, startTickInterval }
}
