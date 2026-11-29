<script setup lang="ts">
import type { ChangeHistoryEntry, ProjectId } from '~/types/project'

defineProps<{
    projectId: ProjectId | null
    projectName: string
    history: ChangeHistoryEntry[]
    formatDateTime: (date: Date) => string
}>()

defineEmits<{
    close: []
}>()
</script>

<template>
    <div class="modal-overlay" @click.self="$emit('close')">
        <div class="modal">
            <div class="modal-header">
                <h2 class="modal-title">{{ projectName }}</h2>
                <button
                    type="button"
                    class="modal-close"
                    aria-label="Закрыть"
                    @click="$emit('close')"
                >
                    ×
                </button>
            </div>
            <div class="modal-body">
                <div v-if="history.length === 0" class="modal-empty">Нет изменений</div>
                <ul v-else class="history-list">
                    <li
                        v-for="(entry, idx) in [...history].reverse()"
                        :key="idx"
                        class="history-item"
                    >
                        <div class="history-time">{{ formatDateTime(entry.timestamp) }}</div>
                        <div class="history-change">
                            <span class="history-value">{{ entry.next.message }}</span>
                        </div>
                    </li>
                </ul>
            </div>
        </div>
    </div>
</template>

<style scoped>
.modal-overlay {
    position: fixed;
    inset: 0;
    background: rgba(0, 0, 0, 0.4);
    display: flex;
    align-items: center;
    justify-content: center;
    z-index: 1000;
    padding: 2rem;
}

.modal {
    font-family: 'Sora', -apple-system, BlinkMacSystemFont, sans-serif;
    position: relative;
    background: #fff;
    border-radius: 16px;
    max-width: 480px;
    width: 100%;
    max-height: 80vh;
    overflow: hidden;
    display: flex;
    flex-direction: column;
    box-shadow: 0 24px 64px rgba(0, 0, 0, 0.5);
}

.modal-header {
    display: flex;
    align-items: center;
    justify-content: space-between;
    padding: 1.25rem 1.5rem;
}

.modal-title {
    font-size: 1rem;
    font-weight: 300;
    color: var(--dark);
    margin: 0;
}

.modal-close {
    background: rgba(0, 0, 0, 0.06);
    border: none;
    color: var(--gray);
    font-size: 1.25rem;
    width: 36px;
    height: 36px;
    border-radius: 10px;
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: center;
    transition: all 0.2s;
}

.modal-close:hover {
    background: rgba(0, 0, 0, 0.1);
    color: var(--dark);
}

.modal-body {
    padding: 1.5rem;
    overflow-y: auto;
}

.modal-empty {
    font-size: 0.875rem;
    font-weight: 200;
    color: var(--gray);
    padding: 1rem 0;
    font-style: italic;
}

.history-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
}

.history-item {
    padding: 1rem;
    background: rgba(0, 0, 0, 0.02);
    border-radius: 10px;
}

.history-time {
    font-size: 0.75rem;
    font-weight: 300;
    color: var(--gray);
    margin-bottom: 0.5rem;
}

.history-change {
    font-size: 0.8125rem;
    font-weight: 200;
    margin-bottom: 0.25rem;
}

.history-value {
    color: var(--dark);
}
</style>
