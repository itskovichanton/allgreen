<script setup lang="ts">
import { renderMarkdown } from '~/utils/markdown'

const props = defineProps<{
    source: string
}>()

const html = computed(() => props.source.trim() ? renderMarkdown(props.source) : '')
const root = ref<HTMLElement | null>(null)
let diagramSeq = 0

async function drawDiagrams() {
    const seq = ++diagramSeq
    const el = root.value
    if (!el) return
    const nodes = [...el.querySelectorAll<HTMLElement>('.mermaid:not([data-processed])')]
    if (!nodes.length) return
    const { default: mermaid } = await import('mermaid')
    if (seq !== diagramSeq || root.value !== el) return
    mermaid.initialize({
        startOnLoad: false,
        securityLevel: 'strict',
        theme: 'neutral',
        fontFamily: 'inherit',
    })
    await mermaid.run({ nodes, suppressErrors: true })
}

watch(html, () => {
    void drawDiagrams()
}, { flush: 'post', immediate: true })

onMounted(() => {
    void drawDiagrams()
})
</script>

<template>
    <div ref="root" class="longread" v-html="html" />
</template>

<style scoped>
.longread {
    min-width: 0;
    max-width: 100%;
    overflow-wrap: anywhere;
    padding: 1rem 1.1rem 1.15rem;
    border: 1px solid rgba(0, 0, 0, 0.1);
    border-radius: 12px;
    background: #fff;
    font-size: 0.8125rem;
    font-weight: 200;
    color: var(--dark);
    line-height: 1.55;
}

.longread:empty {
    display: none;
}

.longread :deep(h1),
.longread :deep(h2),
.longread :deep(h3) {
    margin: 1.1rem 0 0.4rem;
    font-size: 0.95rem;
    font-weight: 400;
}

.longread :deep(h1) {
    font-size: 1.15rem;
}

.longread :deep(h1:first-child),
.longread :deep(h2:first-child),
.longread :deep(h3:first-child),
.longread :deep(p:first-child) {
    margin-top: 0;
}

.longread :deep(p) {
    margin: 0.45rem 0 0;
}

.longread :deep(ul),
.longread :deep(ol) {
    margin: 0.4rem 0 0;
    padding-left: 1.2rem;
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
    max-width: 100%;
    margin: 0.7rem 0 0;
    padding: 0.65rem 0.75rem;
    overflow: auto;
    background: rgba(0, 0, 0, 0.04);
    border-radius: 8px;
}

.longread :deep(pre code) {
    padding: 0;
    background: none;
}

.longread :deep(blockquote) {
    margin: 0.75rem 0 0;
    padding: 0.15rem 0 0.15rem 0.8rem;
    border-left: 3px solid rgba(0, 0, 0, 0.16);
    color: var(--gray);
}

.longread :deep(blockquote p) {
    margin: 0.2rem 0 0;
}

.longread :deep(hr) {
    margin: 1rem 0;
    border: 0;
    border-top: 1px solid rgba(0, 0, 0, 0.12);
}

.longread :deep(table) {
    width: 100%;
    max-width: 100%;
    margin-top: 0.75rem;
    border-collapse: collapse;
    table-layout: fixed;
    font-size: 0.75rem;
}

.longread :deep(th),
.longread :deep(td) {
    padding: 0.4rem 0.55rem;
    border: 1px solid rgba(0, 0, 0, 0.12);
    text-align: left;
    vertical-align: top;
}

.longread :deep(th) {
    font-weight: 400;
    background: rgba(0, 0, 0, 0.03);
}

.longread :deep(img) {
    display: block;
    max-width: 100%;
    height: auto;
    margin-top: 0.75rem;
    border: 1px solid rgba(0, 0, 0, 0.08);
    border-radius: 8px;
    background: #fff;
}

.longread :deep(.mermaid) {
    max-width: 100%;
    margin-top: 0.85rem;
    overflow-x: auto;
}

.longread :deep(.mermaid svg) {
    max-width: 100%;
    height: auto;
}
</style>
