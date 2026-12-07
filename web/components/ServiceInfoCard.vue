<script setup lang="ts">
import type { ServiceCardModel } from '~/composables/useServiceInfo'

const props = defineProps<{
    item: ServiceCardModel
}>()

const flag = computed(() => flagEmoji(props.item.categoryCode))

const authorLine = computed(() => {
    const parts: string[] = []
    if (props.item.author) parts.push(`author: ${props.item.author}`)
    if (props.item.group) parts.push(`group: ${props.item.group}`)
    if (props.item.category) parts.push(`category: ${props.item.category}`)
    return parts.join(', ')
})

const urlHref = computed(() => {
    const url = props.item.url
    return /^https?:\/\//i.test(url) ? url : ''
})

const router = useRouter()

function openService() {
    const name = props.item.serviceName
    if (!name) return
    const machine = props.item.machine.trim()
    router.push({
        path: `/service-info/${encodeURIComponent(name)}`,
        query: machine ? { machine } : {},
    })
}

const portText = computed(() => {
    if (props.item.portStatus.trim().toUpperCase() !== 'LISTEN') return '—'
    return props.item.port || '—'
})

const statusKind = computed(() => {
    if (props.item.listening === true) return 'listen'
    if (props.item.listening === false) return 'down'
    return 'unknown'
})

function flagEmoji(code: string): string {
    const normalized = code.trim().toUpperCase()
    if (!/^[A-Z]{2}$/.test(normalized)) return ''
    return String.fromCodePoint(...[...normalized].map((char) => 0x1f1e6 + char.charCodeAt(0) - 65))
}
</script>

<template>
    <article
        class="card"
        :class="{ 'card--link': item.serviceName, 'card--idle': item.healthcheckEnabled === false }"
        :tabindex="item.serviceName ? 0 : undefined"
        @click="openService"
        @keydown.enter="openService"
    >
        <div class="card-main">
            <div class="card-title-row">
                <span v-if="flag" class="card-flag" aria-hidden="true">{{ flag }}</span>
                <h2 class="card-title">
                    {{ item.title }}
                    <span v-if="item.name" class="card-name">({{ item.name }})</span>
                </h2>
                <span v-if="item.healthcheckEnabled === false" class="badge">Inactive</span>
            </div>
            <p v-if="item.description" class="card-line">
                <svg class="card-icon" xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>
                    <polyline points="14 2 14 8 20 8"/>
                    <line x1="16" y1="13" x2="8" y2="13"/>
                    <line x1="16" y1="17" x2="8" y2="17"/>
                </svg>
                <span>{{ item.description }}</span>
            </p>
            <p v-if="item.env || item.machine" class="card-line">
                <svg class="card-icon" xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <polygon points="12 2 2 7 12 12 22 7 12 2"/>
                    <polyline points="2 17 12 22 22 17"/>
                    <polyline points="2 12 12 17 22 12"/>
                </svg>
                <span>
                    <template v-if="item.env">environment: {{ item.env }}</template>
                    <template v-if="item.env && (item.machineName || item.machine)"> · </template>
                    <template v-if="item.machineName && item.machineName !== item.machine">{{ item.machineName }}</template>
                    <template v-if="item.machineName && item.machineName !== item.machine && item.machine"> · </template>
                    <template v-if="item.machine">{{ item.machine }}</template>
                </span>
            </p>
            <p v-if="item.author" class="card-line">
                <svg class="card-icon" xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" aria-hidden="true">
                    <path d="M20 21a8 8 0 0 0-16 0"/>
                    <circle cx="12" cy="7" r="4"/>
                </svg>
                <span>{{ authorLine }}</span>
            </p>
            <p v-else-if="item.group || item.category" class="card-meta">
                <span v-if="item.group">group: {{ item.group }}</span>
                <span v-if="item.group && item.category">, </span>
                <span v-if="item.category">category: {{ item.category }}</span>
            </p>
        </div>

        <div class="card-port">
            <p class="card-port-label">port: {{ portText }}</p>
            <span class="port-dot" :class="`port-dot--${statusKind}`" :title="item.portStatus || 'no data'" />
            <p class="card-port-status" :class="`port-status--${statusKind}`">{{ item.portStatus || '—' }}</p>
        </div>

        <div v-if="item.url" class="card-url">
            <div class="card-url-row">
                <svg class="card-icon" xmlns="http://www.w3.org/2000/svg" width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
                    <path d="M10 13a5 5 0 0 0 7.54.54l3-3a5 5 0 0 0-7.07-7.07l-1.72 1.71"/>
                    <path d="M14 11a5 5 0 0 0-7.54-.54l-3 3a5 5 0 0 0 7.07 7.07l1.71-1.71"/>
                </svg>
                <a
                    v-if="urlHref"
                class="card-url-link"
                :href="urlHref"
                target="_blank"
                rel="noopener noreferrer"
                @click.stop
            >{{ item.url }}</a>
                <span v-else class="card-url-text">{{ item.url }}</span>
            </div>
        </div>
    </article>
</template>

<style scoped>
.card {
    display: grid;
    grid-template-columns: minmax(0, 1.5fr) 7.5rem minmax(0, 1fr);
    align-items: center;
    gap: 0;
    background: rgba(0, 0, 0, 0.02);
    border-radius: 12px;
    padding: 1.1rem 0;
}

.card--link {
    cursor: pointer;
}

.card--link:hover {
    background: rgba(0, 0, 0, 0.045);
}

.card-main,
.card-port,
.card-url {
    min-width: 0;
    padding: 0 1.15rem;
}

.card-port,
.card-url {
    border-left: 1px solid rgba(0, 0, 0, 0.08);
    align-self: stretch;
    display: flex;
}

.card-url {
    align-items: center;
}

.card-url-row {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    min-width: 0;
}

.card-title-row {
    display: flex;
    align-items: center;
    gap: 0.45rem;
}

.card--idle {
    opacity: 0.72;
}

.badge {
    margin-left: auto;
    padding: 0.12rem 0.45rem;
    border-radius: 999px;
    background: #f1f1f1;
    color: #6b6b6b;
    font-size: 0.72rem;
    font-weight: 400;
    white-space: nowrap;
}

.card-flag {
    font-size: 1.05rem;
    line-height: 1;
}

.card-title {
    margin: 0;
    font-size: 1rem;
    font-weight: 400;
    color: var(--dark);
}

.card-name,
.card-meta,
.card-line {
    margin: 0.35rem 0 0;
    font-size: 0.8125rem;
    font-weight: 200;
    color: var(--gray);
    line-height: 1.35;
}

.card-title .card-name {
    margin: 0 0 0 0.35rem;
}

.card-line {
    display: flex;
    align-items: center;
    gap: 0.45rem;
}

.card-icon {
    flex: 0 0 14px;
    opacity: 0.85;
}

.card-port {
    flex-direction: column;
    justify-content: center;
    align-items: center;
    text-align: center;
    gap: 0.45rem;
}

.card-port-label,
.card-port-status {
    margin: 0;
    font-size: 0.75rem;
    font-weight: 300;
    color: var(--gray);
}

.port-dot {
    width: 0.85rem;
    height: 0.85rem;
    border-radius: 50%;
    background: #c8c8cc;
}

.port-dot--listen {
    background: #6fbf8b;
}

.port-dot--down {
    background: #e85c4a;
}

.port-status--listen {
    color: #3d8f5c;
}

.port-status--down {
    color: #e85c4a;
}

.card-url-link,
.card-url-text {
    font-size: 0.8125rem;
    font-weight: 300;
    color: var(--dark);
    word-break: break-all;
    line-height: 1.4;
}

.card-url-link {
    color: #2a6fdb;
    text-decoration: none;
}

.card-url-link:hover {
    color: #1d4fa8;
    text-decoration: underline;
}

@media (max-width: 720px) {
    .card {
        grid-template-columns: 1fr;
        gap: 0.85rem;
        padding: 1rem 0;
    }

    .card-port,
    .card-url {
        border-left: none;
        border-top: 1px solid rgba(0, 0, 0, 0.08);
        padding-top: 0.85rem;
        align-items: flex-start;
        text-align: left;
    }
}
</style>
