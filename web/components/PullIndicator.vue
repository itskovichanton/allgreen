<script setup lang="ts">
defineProps<{
    pullDistance: number
    pullThreshold: number
}>()
</script>

<template>
    <div class="pull-indicator" :style="{ height: pullDistance ? `${pullDistance}px` : '0' }">
        <span class="pull-indicator-text">
            {{
                pullDistance >= pullThreshold
                    ? 'Отпустите для обновления'
                    : 'Потяните для обновления'
            }}
        </span>
    </div>
</template>

<style scoped>
.pull-indicator {
    overflow: hidden;
    transition: height 0.2s ease;
    display: flex;
    align-items: center;
    justify-content: center;
    min-height: 0;
}

.pull-indicator-text {
    font-size: 0.8125rem;
    color: var(--gray);
    white-space: nowrap;
}
</style>
