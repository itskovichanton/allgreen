<script setup lang="ts">
import { renderMarkdown } from '~/utils/markdown'
import type { ServiceDetail } from '~/composables/useServiceDetail'

const route = useRoute()
const serviceName = computed(() => decodeURIComponent(String(route.params.name ?? '')))
const { detail, files, downloading, isLoading, isRefreshing, hasLoadError, notFound, pendingAction, load, runAction, downloadFile } = useServiceDetail(serviceName)
const headerChrome = useHeaderChrome()
const { can } = useAccess()

useHead(computed(() => ({
    title: detail.value?.title || serviceName.value || 'Service',
})))

watch(serviceName, () => {
    load()
}, { immediate: true })

watchEffect(() => {
    const refreshing = isLoading.value || isRefreshing.value
    headerChrome.showStatus = true
    headerChrome.isLoading = refreshing
    headerChrome.hasLoadError = hasLoadError.value
    headerChrome.statusText = refreshing ? 'Refreshing...' : '—'
})

const teamScrollEl = ref<HTMLElement | null>(null)

function fitTeamScroll() {
    const el = teamScrollEl.value
    if (!el) return
    if (window.matchMedia('(max-width: 1100px)').matches) {
        el.style.maxHeight = '70dvh'
        return
    }
    const top = el.getBoundingClientRect().top + window.scrollY
    const height = Math.max(160, Math.floor(window.innerHeight - top - 16))
    el.style.maxHeight = `${height}px`
}

function scheduleFitTeamScroll() {
    nextTick(() => requestAnimationFrame(fitTeamScroll))
}

watch(detail, scheduleFitTeamScroll)

onMounted(() => {
    scheduleFitTeamScroll()
    window.addEventListener('resize', fitTeamScroll)
})
onUnmounted(() => {
    headerChrome.showStatus = false
    window.removeEventListener('resize', fitTeamScroll)
})

const flag = computed(() => flagEmoji(detail.value?.categoryCode ?? ''))
const longreadHtml = computed(() => detail.value?.longread ? renderMarkdown(detail.value.longread) : '')
const longreadEl = ref<HTMLElement | null>(null)
let diagramSeq = 0

async function drawDiagrams() {
    const seq = ++diagramSeq
    const root = longreadEl.value
    if (!root) return
    const nodes = [...root.querySelectorAll<HTMLElement>('.mermaid:not([data-processed])')]
    if (!nodes.length) return
    const { default: mermaid } = await import('mermaid')
    if (seq !== diagramSeq || longreadEl.value !== root) return
    mermaid.initialize({
        startOnLoad: false,
        securityLevel: 'strict',
        theme: 'neutral',
        fontFamily: 'inherit',
    })
    await mermaid.run({ nodes, suppressErrors: true })
}

watch(longreadHtml, () => {
    void drawDiagrams()
}, { flush: 'post' })
const statusKind = computed(() => {
    if (detail.value?.listening === true) return 'listen'
    if (detail.value?.listening === false) return 'down'
    return 'unknown'
})

function hrefOf(url: string): string {
    return /^https?:\/\//i.test(url) ? url : ''
}

function mailHref(email: string): string {
    return `mailto:${email.trim()}`
}

function phoneHref(contact: string): string {
    const number = contact.replace(/[^\d+]/g, '')
    return number ? `tel:${number}` : ''
}

function telegramHref(username: string): string {
    const handle = username.trim().replace(/^@+/, '')
    return handle ? `https://t.me/${encodeURIComponent(handle)}` : ''
}

function flagEmoji(code: string): string {
    const normalized = code.trim().toUpperCase()
    if (!/^[A-Z]{2}$/.test(normalized)) return ''
    return String.fromCodePoint(...[...normalized].map((char) => 0x1f1e6 + char.charCodeAt(0) - 65))
}

function show(item: ServiceDetail | null): item is ServiceDetail {
    return Boolean(item)
}
</script>

<template>
    <main class="page">
        <div class="toolbar">
            <NuxtLink to="/service-info" class="back">← back to list</NuxtLink>
            <button
                type="button"
                class="refresh-btn"
                :disabled="isLoading || isRefreshing"
                @click="load()"
            >
                <span v-if="isRefreshing" class="spinner" aria-hidden="true" />
                <MetaIcon v-else name="restart" />
                refresh
            </button>
        </div>

        <p v-if="isLoading && !detail" class="state">Loading...</p>
        <p v-else-if="notFound" class="state">Service not found</p>
        <p v-else-if="hasLoadError && !detail" class="state">Failed to load service</p>

        <div v-else-if="show(detail)" class="layout">
            <section class="main">
                <div class="title-row">
                    <span v-if="flag" class="flag" aria-hidden="true">{{ flag }}</span>
                    <h1 class="title">
                        {{ detail.title }}
                        <span v-if="detail.displayName" class="tech-name">({{ detail.displayName }})</span>
                    </h1>
                </div>

                <p v-if="detail.description" class="line">
                    <MetaIcon name="doc" />
                    <span>{{ detail.description }}</span>
                </p>
                <p v-if="detail.gitlabUrl" class="line">
                    <MetaIcon name="git" />
                    <a
                        v-if="hrefOf(detail.gitlabUrl)"
                        class="text-link"
                        :href="detail.gitlabUrl"
                        target="_blank"
                        rel="noopener noreferrer"
                    >{{ detail.gitlabUrl }}</a>
                    <span v-else>{{ detail.gitlabUrl }}</span>
                </p>

                <div v-if="files.length" class="files">
                    <h2 class="side-title">Files</h2>
                    <p v-for="file in files" :key="file.name" class="line">
                        <MetaIcon name="doc" />
                        <button
                            type="button"
                            class="text-link file-link"
                            :disabled="downloading === file.name"
                            @click="downloadFile(file.name)"
                        >
                            {{ file.name }}
                        </button>
                    </p>
                </div>

                <div
                    v-if="longreadHtml"
                    ref="longreadEl"
                    class="longread"
                    v-html="longreadHtml"
                />
            </section>

            <aside class="side">
                <h2 class="side-title">Info</h2>
                <p v-if="detail.env" class="line">
                    <MetaIcon name="layers" />
                    <span>environment: {{ detail.env }}</span>
                </p>
                <p v-if="detail.serviceType" class="line">
                    <MetaIcon name="box" />
                    <span>deployed as: {{ detail.serviceType }}</span>
                </p>
                <p v-if="detail.author" class="line">
                    <MetaIcon name="user" />
                    <span>author: {{ detail.author }}</span>
                </p>
                <p v-if="detail.group" class="line">
                    <MetaIcon name="tag" />
                    <span>group: {{ detail.group }}</span>
                </p>
                <p v-if="detail.category" class="line">
                    <MetaIcon name="tag" />
                    <span>category: {{ detail.category }}</span>
                </p>
                <p v-if="detail.createdAt" class="line">
                    <MetaIcon name="calendar" />
                    <span>created: {{ detail.createdAt }}</span>
                </p>
                <p v-if="detail.systemdName" class="line">
                    <MetaIcon name="gear" />
                    <span class="break">OS unit: {{ detail.systemdName }}</span>
                </p>
                <p v-if="detail.machine" class="line">
                    <MetaIcon name="server" />
                    <span>machine: {{ detail.machine }}</span>
                </p>
                <p v-if="detail.adminUrl" class="line">
                    <MetaIcon name="link" />
                    <span>
                        admin:
                        <a
                            v-if="hrefOf(detail.adminUrl)"
                            class="text-link"
                            :href="detail.adminUrl"
                            target="_blank"
                            rel="noopener noreferrer"
                        >{{ detail.adminUrl }}</a>
                        <template v-else>{{ detail.adminUrl }}</template>
                    </span>
                </p>
                <p v-if="detail.sentryUrl" class="line">
                    <MetaIcon name="sentry" />
                    <a class="text-link" :href="detail.sentryUrl" target="_blank" rel="noopener noreferrer">sentry</a>
                </p>

                <template v-if="can('service_actions')">
                <h2 class="side-title">Actions</h2>
                <div class="action-buttons">
                    <button
                        type="button"
                        class="action-btn"
                        :disabled="!!pendingAction"
                        @click="runAction('restart')"
                    >
                        <span v-if="pendingAction === 'restart'" class="spinner" aria-hidden="true" />
                        <MetaIcon v-else name="restart" />
                        restart
                    </button>
                    <button
                        type="button"
                        class="action-btn"
                        :disabled="!!pendingAction"
                        @click="runAction('stop')"
                    >
                        <span v-if="pendingAction === 'stop'" class="spinner" aria-hidden="true" />
                        <MetaIcon v-else name="stop" />
                        stop
                    </button>
                </div>
                </template>

                <h2 class="side-title">Runtime</h2>
                <p class="line">
                    <MetaIcon name="hash" />
                    <span>pid: {{ detail.pid || '—' }}</span>
                </p>
                <p class="line">
                    <MetaIcon name="clock" />
                    <span>started: {{ detail.lastStart || '—' }}</span>
                </p>
                <p class="line">
                    <MetaIcon name="activity" />
                    <span>status: {{ detail.runStatus || '—' }}</span>
                </p>
                <p class="line">
                    <MetaIcon name="play" />
                    <span>active: {{ detail.runActive || '—' }}</span>
                </p>
                <p class="line">
                    <MetaIcon name="gauge" />
                    <span>load: {{ detail.runLoad || '—' }}</span>
                </p>
                <p class="line">
                    <MetaIcon name="plug" />
                    <span>port: {{ detail.port || '—' }}</span>
                    <span class="port-dot" :class="`port-dot--${statusKind}`" />
                    <span class="port-status" :class="`port-status--${statusKind}`">{{ detail.portStatus || '—' }}</span>
                </p>
            </aside>

            <aside class="team">
                <h2 class="side-title">Team</h2>
                <div ref="teamScrollEl" class="team-scroll">
                <p v-if="detail.teamLoaded && !detail.team.length" class="team-empty">no members</p>
                <article
                    v-for="(member, index) in detail.team"
                    :key="`${member.name}-${index}`"
                    class="member"
                >
                    <p class="member-name">
                        <MetaIcon name="user" />
                        <span>{{ member.name || '—' }}</span>
                    </p>
                    <p v-if="member.role" class="member-line">role: {{ member.role }}</p>
                    <p v-if="member.serviceRole" class="member-line">service role: {{ member.serviceRole }}</p>
                    <p v-if="member.email" class="member-line">
                        <MetaIcon name="mail" />
                        <a class="text-link" :href="mailHref(member.email)">{{ member.email }}</a>
                    </p>
                    <p v-if="member.additionalContact && phoneHref(member.additionalContact)" class="member-line">
                        <MetaIcon name="phone" />
                        <a class="text-link" :href="phoneHref(member.additionalContact)">{{ member.additionalContact }}</a>
                    </p>
                    <p v-if="member.telegramUsername && telegramHref(member.telegramUsername)" class="member-line">
                        <MetaIcon name="telegram" />
                        <a
                            class="text-link"
                            :href="telegramHref(member.telegramUsername)"
                            target="_blank"
                            rel="noopener noreferrer"
                        >{{ member.telegramUsername }}</a>
                    </p>
                </article>
                </div>
            </aside>
        </div>
    </main>
</template>

<style scoped>
.page {
    max-width: 1180px;
    margin: 0 auto;
    padding: 1.25rem 2rem 2.5rem;
}

.toolbar {
    display: flex;
    align-items: center;
    justify-content: space-between;
    gap: 1rem;
    margin-bottom: 1rem;
}

.back {
    display: inline-block;
    font-size: 0.8125rem;
    font-weight: 300;
    color: #2a6fdb;
    text-decoration: none;
}

.refresh-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 0.35rem;
    padding: 0.35rem 0.7rem;
    font-family: inherit;
    font-size: 0.8125rem;
    font-weight: 300;
    color: var(--dark);
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.16);
    border-radius: 8px;
    cursor: pointer;
}

.refresh-btn:disabled {
    opacity: 0.55;
    cursor: default;
}

.back:hover {
    color: #1d4fa8;
}

.state {
    margin: 2rem 0 0;
    text-align: center;
    font-size: 0.875rem;
    font-weight: 300;
    color: var(--gray);
}

.layout {
    display: grid;
    grid-template-columns: minmax(0, 1.35fr) minmax(15rem, 0.85fr) minmax(14rem, 0.8fr);
    gap: 1.75rem;
    align-items: start;
}

.title-row {
    display: flex;
    align-items: center;
    gap: 0.45rem;
}

.flag {
    font-size: 1.15rem;
    line-height: 1;
}

.title {
    margin: 0;
    font-size: 1.15rem;
    font-weight: 400;
    color: var(--dark);
}

.tech-name {
    margin-left: 0.35rem;
    font-size: 0.8125rem;
    font-weight: 200;
    color: var(--gray);
}

.line {
    display: flex;
    align-items: flex-start;
    gap: 0.45rem;
    margin: 0.55rem 0 0;
    font-size: 0.8125rem;
    font-weight: 200;
    color: var(--gray);
    line-height: 1.4;
}

.text-link {
    color: #2a6fdb;
    font-weight: 300;
    text-decoration: none;
    word-break: break-all;
}

.text-link:hover {
    color: #1d4fa8;
    text-decoration: underline;
}

.files {
    margin-top: 1rem;
}

.file-link {
    padding: 0;
    border: 0;
    background: none;
    font: inherit;
    text-align: left;
    cursor: pointer;
}

.file-link:disabled {
    opacity: 0.55;
    cursor: default;
}

.break {
    word-break: break-all;
}

.longread {
    margin-top: 1rem;
    max-height: 28rem;
    overflow: auto;
    padding: 0.9rem 1rem;
    border: 1px solid rgba(0, 0, 0, 0.1);
    border-radius: 12px;
    background: #fff;
    font-size: 0.8125rem;
    font-weight: 200;
    color: var(--dark);
    line-height: 1.5;
}

.longread :deep(h1),
.longread :deep(h2),
.longread :deep(h3) {
    margin: 0.9rem 0 0.35rem;
    font-size: 0.95rem;
    font-weight: 400;
}

.longread :deep(h1:first-child),
.longread :deep(h2:first-child),
.longread :deep(h3:first-child),
.longread :deep(p:first-child) {
    margin-top: 0;
}

.longread :deep(p) {
    margin: 0.4rem 0 0;
}

.longread :deep(ul),
.longread :deep(ol) {
    margin: 0.35rem 0 0;
    padding-left: 1.15rem;
}

.longread :deep(li + li) {
    margin-top: 0.25rem;
}

.longread :deep(a) {
    color: #2a6fdb;
}

.longread :deep(a:hover) {
    color: #1d4fa8;
}

.longread :deep(code) {
    font-family: ui-monospace, SFMono-Regular, Menlo, monospace;
    font-size: 0.75rem;
    background: rgba(0, 0, 0, 0.04);
    border-radius: 4px;
    padding: 0.05rem 0.25rem;
}

.longread :deep(pre) {
    margin: 0.6rem 0 0;
    padding: 0.6rem 0.75rem;
    overflow: auto;
    background: rgba(0, 0, 0, 0.04);
    border-radius: 8px;
}

.longread :deep(pre code) {
    padding: 0;
    background: none;
}

.longread :deep(.mermaid) {
    margin-top: 0.75rem;
    overflow-x: auto;
}

.longread :deep(.mermaid svg) {
    max-width: 100%;
    height: auto;
}

.side-title {
    display: flex;
    align-items: center;
    gap: 0.45rem;
    margin: 1.15rem 0 0.15rem;
    padding-bottom: 0.3rem;
    border-bottom: 1px solid rgba(0, 0, 0, 0.12);
    font-size: 0.95rem;
    font-weight: 400;
    color: var(--dark);
}

.side-title:first-child {
    margin-top: 0;
}

.action-buttons {
    display: flex;
    gap: 0.5rem;
    margin-top: 0.65rem;
}

.action-btn {
    display: inline-flex;
    align-items: center;
    justify-content: center;
    gap: 0.35rem;
    min-width: 5.5rem;
    padding: 0.4rem 0.75rem;
    font-family: inherit;
    font-size: 0.8125rem;
    font-weight: 300;
    color: var(--dark);
    background: #fff;
    border: 1px solid rgba(0, 0, 0, 0.16);
    border-radius: 8px;
    cursor: pointer;
}

.action-btn:disabled {
    opacity: 0.55;
    cursor: default;
}

.spinner {
    width: 14px;
    height: 14px;
    border: 2px solid rgba(0, 0, 0, 0.15);
    border-top-color: currentColor;
    border-radius: 50%;
    animation: action-spin 0.7s linear infinite;
}

@keyframes action-spin {
    to {
        transform: rotate(360deg);
    }
}

.port-dot {
    flex: 0 0 auto;
    align-self: center;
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

.port-status {
    margin: 0;
    font-size: 0.75rem;
    font-weight: 300;
    color: var(--gray);
}

.port-status--listen {
    color: #3d8f5c;
}

.port-status--down {
    color: #e85c4a;
}

.team {
    display: flex;
    flex-direction: column;
    min-width: 0;
    max-width: 100%;
    padding-left: 1.25rem;
    border-left: 1px solid rgba(0, 0, 0, 0.12);
    overflow: hidden;
}

.team-scroll {
    min-height: 0;
    max-height: calc(100dvh - 32rem);
    overflow-x: hidden;
    overflow-y: auto;
    overscroll-behavior: contain;
    padding-right: 0.35rem;
}

.team-empty {
    margin: 0.7rem 0 0;
    font-size: 0.8125rem;
    font-weight: 200;
    color: var(--gray);
}

.member {
    margin-top: 0.75rem;
    padding: 0.85rem 0.9rem;
    border: 1px solid rgba(0, 0, 0, 0.14);
    border-radius: 12px;
    background: #fff;
}

.member-name {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    min-width: 0;
    margin: 0;
    font-size: 0.9rem;
    font-weight: 400;
    color: var(--dark);
}

.member-name span,
.team .text-link {
    min-width: 0;
    overflow-wrap: anywhere;
}

.member-line {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    min-width: 0;
    margin: 0.35rem 0 0;
    font-size: 0.8125rem;
    font-weight: 200;
    color: var(--gray);
    line-height: 1.4;
    overflow-wrap: anywhere;
}

@media (max-width: 1100px) {
    .layout {
        grid-template-columns: minmax(0, 1.4fr) minmax(15rem, 0.9fr);
    }

    .team {
        grid-column: 1 / -1;
        padding-left: 0;
        border-left: none;
        padding-top: 0.25rem;
        border-top: 1px solid rgba(0, 0, 0, 0.12);
    }
}

@media (max-width: 800px) {
    .layout {
        grid-template-columns: 1fr;
    }
}
</style>
