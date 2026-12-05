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
    <span class="result-cell" :class="{ 'result-cell--empty': empty }" :title="long ? text : undefined">
        <span class="result-text">{{ preview }}</span>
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

.result-text {
    min-width: 0;
    overflow: hidden;
    text-overflow: ellipsis;
    white-space: nowrap;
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
