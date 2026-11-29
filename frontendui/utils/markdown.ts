function escapeHtml(value: string): string {
    return value
        .replace(/&/g, '&amp;')
        .replace(/</g, '&lt;')
        .replace(/>/g, '&gt;')
        .replace(/"/g, '&quot;')
}

function safeUrl(href: string): string {
    const url = href.trim()
    if (/^https?:\/\//i.test(url)) return url
    if (/^mailto:/i.test(url)) return url
    return ''
}

function renderInline(source: string): string {
    const codes: string[] = []
    let text = source.replace(/`([^`]+)`/g, (_, code: string) => {
        codes.push(`<code>${code}</code>`)
        return `\u0000${codes.length - 1}\u0000`
    })
    text = text.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (_, label: string, href: string) => {
        const safe = safeUrl(href)
        if (!safe) return label
        return `<a href="${safe}" target="_blank" rel="noopener noreferrer">${label}</a>`
    })
    text = text.replace(/\*\*([^*]+)\*\*/g, '<strong>$1</strong>')
    text = text.replace(/(^|[^*])\*([^*\n]+)\*/g, '$1<em>$2</em>')
    text = text.replace(/(^|[\s(])(https?:\/\/[^\s<]+)/g, (_, prefix: string, url: string) => {
        const clean = url.replace(/[),.;]+$/, '')
        const tail = url.slice(clean.length)
        return `${prefix}<a href="${clean}" target="_blank" rel="noopener noreferrer">${clean}</a>${tail}`
    })
    text = text.replace(
        /(^|[\s(])([A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,})/gi,
        (_, prefix: string, email: string) => `${prefix}<a href="mailto:${email}">${email}</a>`,
    )
    return text.replace(/\u0000(\d+)\u0000/g, (_, index: string) => codes[Number(index)] ?? '')
}

/** Безопасный рендер markdown: сначала экранируется HTML, затем разметка. */
export function renderMarkdown(source: string): string {
    const lines = escapeHtml(source.replace(/\r\n/g, '\n')).split('\n')
    const blocks: string[] = []
    let paragraph: string[] = []
    let list: { ordered: boolean; items: string[] } | null = null
    let fence: { lang: string; lines: string[] } | null = null

    function flushParagraph() {
        if (!paragraph.length) return
        blocks.push(`<p>${renderInline(paragraph.join('<br>'))}</p>`)
        paragraph = []
    }

    function flushList() {
        if (!list) return
        const tag = list.ordered ? 'ol' : 'ul'
        const items = list.items.map((item) => `<li>${renderInline(item)}</li>`).join('')
        blocks.push(`<${tag}>${items}</${tag}>`)
        list = null
    }

    function flushFence() {
        if (!fence) return
        const code = fence.lines.join('\n')
        if (fence.lang === 'mermaid') {
            blocks.push(`<div class="mermaid">${code}</div>`)
        } else {
            const lang = fence.lang ? ` class="language-${fence.lang}"` : ''
            blocks.push(`<pre><code${lang}>${code}</code></pre>`)
        }
        fence = null
    }

    for (const line of lines) {
        if (fence) {
            if (/^```\s*$/.test(line.trim())) flushFence()
            else fence.lines.push(line)
            continue
        }
        const opened = /^```([a-z0-9_-]*)\s*$/i.exec(line.trim())
        if (opened) {
            flushParagraph()
            flushList()
            fence = { lang: opened[1].toLowerCase(), lines: [] }
            continue
        }
        const trimmed = line.trim()
        if (!trimmed) {
            flushParagraph()
            flushList()
            continue
        }
        const heading = /^(#{1,3})\s+(.+)$/.exec(trimmed)
        if (heading) {
            flushParagraph()
            flushList()
            const level = heading[1].length
            blocks.push(`<h${level}>${renderInline(heading[2])}</h${level}>`)
            continue
        }
        const bullet = /^[-*]\s+(.+)$/.exec(trimmed)
        const ordered = /^\d+\.\s+(.+)$/.exec(trimmed)
        if (bullet || ordered) {
            flushParagraph()
            const nextOrdered = Boolean(ordered)
            if (!list || list.ordered !== nextOrdered) {
                flushList()
                list = { ordered: nextOrdered, items: [] }
            }
            list.items.push((bullet ?? ordered)![1])
            continue
        }
        flushList()
        paragraph.push(trimmed)
    }
    flushParagraph()
    flushList()
    flushFence()
    return blocks.join('')
}
