<script setup lang="ts">
const props = defineProps<{
    value?: string | null
    expanded?: boolean
}>()

const text = computed(() => String(props.value ?? '').trim())
const empty = computed(() => !text.value)

const copied = ref(false)
let copiedTimer: ReturnType<typeof setTimeout> | null = null

async function copy(event: Event) {
    event.preventDefault()
    event.stopPropagation()
    if (empty.value) return
    try {
        await navigator.clipboard.writeText(text.value)
        copied.value = true
        if (copiedTimer) clearTimeout(copiedTimer)
        copiedTimer = setTimeout(() => {
            copied.value = false
        }, 1200)
    } catch {
        copied.value = false
    }
}

onUnmounted(() => {
    if (copiedTimer) clearTimeout(copiedTimer)
})
</script>

<template>
    <span class="result-cell" :class="{ 'result-cell--empty': empty, 'result-cell--open': expanded }">
        <span class="result-text">{{ empty ? '—' : text }}</span>
        <button
            v-if="!empty"
            type="button"
            class="result-copy"
            :title="copied ? 'Copied' : 'Copy'"
            :aria-label="copied ? 'Copied' : 'Copy result'"
            @click="copy"
        >
            <svg v-if="!copied" viewBox="0 0 24 24" aria-hidden="true">
                <rect x="8" y="8" width="12" height="12" rx="2"/>
                <path d="M4 16V6a2 2 0 0 1 2-2h10"/>
            </svg>
            <svg v-else viewBox="0 0 24 24" aria-hidden="true">
                <path d="M5 12.5 10 17l9-10"/>
            </svg>
        </button>
    </span>
</template>

<style scoped>
.result-cell {
    display: inline-flex;
    align-items: center;
    gap: 0.25rem;
    max-width: 100%;
    min-width: 0;
}

.result-cell--empty {
    color: inherit;
}

.result-cell--open {
    align-items: flex-start;
    width: 100%;
}

.result-text {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
}

.result-cell--open .result-text {
    white-space: normal;
    overflow: visible;
    line-height: 1.5;
}

.result-cell--open .result-copy {
    opacity: 1;
    pointer-events: auto;
}

.result-copy {
    flex: 0 0 auto;
    width: 1.35rem;
    height: 1.35rem;
    display: grid;
    place-items: center;
    border: 1px solid transparent;
    border-radius: 6px;
    background: transparent;
    color: var(--gray, #6b6b70);
    opacity: 0;
    pointer-events: none;
    cursor: pointer;
    padding: 0;
}

.result-cell:hover .result-copy,
.result-cell:focus-within .result-copy {
    opacity: 1;
    pointer-events: auto;
}

.result-copy:hover {
    background: rgba(0, 0, 0, 0.05);
    border-color: #e4e4e7;
    color: var(--dark, #1a1a1c);
}

.result-copy svg {
    width: 0.85rem;
    height: 0.85rem;
    fill: none;
    stroke: currentColor;
    stroke-width: 1.8;
    stroke-linecap: round;
    stroke-linejoin: round;
}
</style>
