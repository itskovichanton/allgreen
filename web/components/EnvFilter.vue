<script setup lang="ts">
const { selected, known, toggle } = useEnvironmentFilter()

function pressed(env: string): boolean {
    return selected.value.includes(env)
}
</script>

<template>
    <div class="env-filter" role="group" aria-label="Environments">
        <button
            v-for="env in known"
            :key="env"
            type="button"
            class="env-btn"
            :class="{ 'env-btn--on': pressed(env) }"
            :aria-pressed="pressed(env)"
            @click="toggle(env)"
        >
            {{ env }}
        </button>
    </div>
</template>

<style scoped>
.env-filter {
    display: flex;
    align-items: center;
    flex-wrap: wrap;
    gap: 0.35rem;
}

.env-btn {
    padding: 0.28rem 0.6rem;
    border: 1px solid rgba(0, 0, 0, 0.14);
    border-radius: 8px;
    background: #fff;
    box-shadow: 0 1px 0 rgba(0, 0, 0, 0.12);
    font-family: inherit;
    font-size: 0.75rem;
    font-weight: 400;
    letter-spacing: 0.02em;
    text-transform: lowercase;
    color: var(--dark);
    cursor: pointer;
}

.env-btn--on {
    background: rgba(0, 0, 0, 0.06);
    box-shadow: inset 0 2px 4px rgba(0, 0, 0, 0.2);
    border-color: rgba(0, 0, 0, 0.22);
}
</style>
