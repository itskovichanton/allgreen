<script setup lang="ts">
const props = defineProps<{
    value?: string | null
}>()

const text = computed(() => String(props.value ?? '').trim())
const empty = computed(() => !text.value)
const long = computed(() => text.value.length > 20)
const preview = computed(() => {
    if (empty.value) return '—'
    if (!long.value) return text.value
    return `${text.value.slice(0, 20)}…`
})

const open = ref(false)
const copied = ref(false)
const anchor = ref<HTMLElement | null>(null)
const panelStyle = ref<Record<string, string>>({})
let hideTimer: ReturnType<typeof setTimeout> | null = null

function clearHide() {
    if (hideTimer) {
        clearTimeout(hideTimer)
        hideTimer = null
    }
}

function place() {
    const el = anchor.value
    if (!el) return
    const box = el.getBoundingClientRect()
    const width = Math.min(360, Math.max(220, window.innerWidth - 24))
    const left = Math.min(Math.max(12, box.left), window.innerWidth - width - 12)
    const below = box.bottom + 8
    const maxHeight = Math.min(280, window.innerHeight - below - 12)
    panelStyle.value = {
        top: `${below}px`,
        left: `${left}px`,
        width: `${width}px`,
        maxHeight: `${maxHeight}px`,
    }
}

function show() {
    if (!long.value) return
    clearHide()
    open.value = true
    copied.value = false
    nextTick(place)
}

function scheduleHide() {
    clearHide()
    hideTimer = setTimeout(() => {
        open.value = false
        copied.value = false
    }, 140)
}

async function copy() {
    try {
        await navigator.clipboard.writeText(text.value)
        copied.value = true
    } catch {
        copied.value = false
    }
}

function onScroll() {
    if (open.value) place()
}

onMounted(() => {
    window.addEventListener('scroll', onScroll, true)
    window.addEventListener('resize', onScroll)
})

onUnmounted(() => {
    clearHide()
    window.removeEventListener('scroll', onScroll, true)
    window.removeEventListener('resize', onScroll)
})
</script>

<template>
    <span
        ref="anchor"
        class="result-cell"
        :class="{ 'result-cell--long': long }"
        @mouseenter="show"
        @mouseleave="scheduleHide"
        @focusin="show"
        @focusout="scheduleHide"
    >
        {{ preview }}
    </span>

    <Teleport to="body">
        <div
            v-if="open && long"
            class="result-panel"
            :style="panelStyle"
            role="dialog"
            aria-label="Full result"
            @mouseenter="show"
            @mouseleave="scheduleHide"
        >
            <pre class="result-full">{{ text }}</pre>
            <button type="button" class="result-copy" @click="copy">
                {{ copied ? 'Copied' : 'Copy' }}
            </button>
        </div>
    </Teleport>
</template>

<style scoped>
.result-cell {
    display: inline-block;
    max-width: 14rem;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
    vertical-align: bottom;
}

.result-cell--long {
    cursor: default;
    border-bottom: 1px dotted rgba(0, 0, 0, 0.25);
}

.result-panel {
    position: fixed;
    z-index: 80;
    display: flex;
    flex-direction: column;
    gap: 0.65rem;
    padding: 0.75rem;
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.08);
    border-radius: 12px;
    box-shadow: 0 10px 30px rgba(0, 0, 0, 0.14);
}

.result-full {
    margin: 0;
    max-height: 100%;
    overflow: auto;
    white-space: pre-wrap;
    word-break: break-word;
    font: inherit;
    font-size: 0.8125rem;
    line-height: 1.45;
    color: var(--dark, #1a1a1c);
}

.result-copy {
    align-self: flex-end;
    border: 1px solid #e4e4e7;
    background: #fff;
    border-radius: 8px;
    padding: 0.35rem 0.7rem;
    font: inherit;
    font-size: 0.8125rem;
    color: var(--dark, #1a1a1c);
    cursor: pointer;
}

.result-copy:hover {
    background: rgba(0, 0, 0, 0.04);
}
</style>
