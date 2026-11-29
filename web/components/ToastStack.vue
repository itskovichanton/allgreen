<script setup lang="ts">
import type { ToastItem } from '~/composables/useToast'

const { toasts, remove } = useToast()

function iconPath(t: ToastItem) {
    if (t.variant === 'warning') {
        return 'M12 9v4M12 17h.01M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z'
    }
    if (t.variant === 'info') {
        return 'M12 16v-4M12 8h.01M22 12c0 5.523-4.477 10-10 10S2 17.523 2 12 6.477 2 12 2s10 4.477 10 10z'
    }
    return 'M12 8v4m0 4h.01M21 12a9 9 0 1 1-18 0 9 9 0 0 1 18 0z'
}
</script>

<template>
    <Teleport to="body">
        <div class="toast-stack" aria-live="polite" aria-relevant="additions">
            <TransitionGroup name="toast">
                <article
                    v-for="t in toasts"
                    :key="t.id"
                    class="toast"
                    :class="`toast--${t.variant}`"
                    role="alert"
                >
                    <button type="button" class="toast-close" aria-label="Закрыть" @click="remove(t.id)">
                        ×
                    </button>
                    <div class="toast-row">
                        <span class="toast-icon" aria-hidden="true">
                            <svg xmlns="http://www.w3.org/2000/svg" width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
                                <path :d="iconPath(t)" stroke-linecap="round" stroke-linejoin="round" />
                            </svg>
                        </span>
                        <div class="toast-body">
                            <div class="toast-title">{{ t.title }}</div>
                            <pre v-if="t.detail" class="toast-detail">{{ t.detail }}</pre>
                        </div>
                    </div>
                </article>
            </TransitionGroup>
        </div>
    </Teleport>
</template>

<style scoped>
.toast-stack {
    position: fixed;
    top: 1rem;
    right: 1rem;
    z-index: 10000;
    display: flex;
    flex-direction: column;
    align-items: flex-end;
    gap: 0.65rem;
    max-width: calc(100vw - 2rem);
    pointer-events: none;
}

.toast {
    pointer-events: auto;
    position: relative;
    width: min(100%, 380px);
    padding: 0.9rem 2.25rem 0.9rem 1rem;
    border-radius: 14px;
    font-family: 'Sora', -apple-system, BlinkMacSystemFont, sans-serif;
    background: rgba(255, 255, 255, 0.92);
    backdrop-filter: blur(12px);
    -webkit-backdrop-filter: blur(12px);
    box-shadow:
        0 4px 24px rgba(0, 0, 0, 0.08),
        0 0 0 1px rgba(0, 0, 0, 0.06);
}

.toast--error {
    border-left: 4px solid #e85c4a;
}

.toast--warning {
    border-left: 4px solid #f59e0b;
}

.toast--info {
    border-left: 4px solid #3b82f6;
}

.toast-row {
    display: flex;
    gap: 0.65rem;
    align-items: flex-start;
}

.toast-icon {
    flex-shrink: 0;
    margin-top: 0.1rem;
    opacity: 0.85;
}

.toast--error .toast-icon {
    color: #e85c4a;
}

.toast--warning .toast-icon {
    color: #d97706;
}

.toast--info .toast-icon {
    color: #2563eb;
}

.toast-body {
    min-width: 0;
    flex: 1;
}

.toast-title {
    font-size: 0.875rem;
    font-weight: 600;
    color: #1a1a1c;
    line-height: 1.35;
}

.toast-detail {
    margin: 0.45rem 0 0;
    font-size: 0.75rem;
    font-weight: 300;
    font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    color: #4b4b52;
    white-space: pre-wrap;
    word-break: break-word;
    line-height: 1.45;
    max-height: 10rem;
    overflow-y: auto;
}

.toast-close {
    position: absolute;
    top: 0.35rem;
    right: 0.35rem;
    width: 1.75rem;
    height: 1.75rem;
    border: none;
    background: transparent;
    border-radius: 8px;
    font-size: 1.35rem;
    line-height: 1;
    color: #9ca3af;
    cursor: pointer;
    display: flex;
    align-items: center;
    justify-content: center;
    transition: color 0.15s, background 0.15s;
}

.toast-close:hover {
    color: #1a1a1c;
    background: rgba(0, 0, 0, 0.05);
}

.toast-enter-active,
.toast-leave-active {
    transition: all 0.35s ease;
}

.toast-enter-from {
    opacity: 0;
    transform: translateX(1.25rem);
}

.toast-leave-to {
    opacity: 0;
    transform: translateX(0.75rem) scale(0.96);
}

.toast-move {
    transition: transform 0.35s ease;
}
</style>
