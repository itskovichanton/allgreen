<script setup lang="ts">
const { lastUsername } = useAuth()
const { serverUrls, preferenceIndex, customBaseUrl, setSelectedServer } = useApiBaseUrl()
const { setApiPreference: setAdminPreference, setSelectedServer: setAdminServer } = useApiBaseUrl('admin')
const username = ref(lastUsername?.value ?? '')
const pin = ref('')
const serverChoice = ref(customBaseUrl.value ? 'custom' : String(preferenceIndex.value))
const customUrl = ref(customBaseUrl.value)

watch([preferenceIndex, customBaseUrl], () => {
    if (customBaseUrl.value) {
        serverChoice.value = 'custom'
        customUrl.value = customBaseUrl.value
    } else if (serverChoice.value !== 'custom') {
        serverChoice.value = String(preferenceIndex.value)
    }
})

const props = defineProps<{
    error: string
}>()

const emit = defineEmits<{
    submit: [payload: { username: string; password: string }]
}>()

function addDigit(d: string) {
    pin.value = pin.value + d
}

function backspace() {
    pin.value = pin.value.slice(0, -1)
}

function clearPin() {
    pin.value = ''
}

const chosenServer = computed(() => {
    if (serverChoice.value === 'custom') return normalizeServerUrl(customUrl.value)
    return serverUrls.value[Number(serverChoice.value)] ?? ''
})

function submit() {
    const u = username.value.trim()
    const p = pin.value
    const server = chosenServer.value
    if (!u || !p || !server) return
    setSelectedServer(server)
    const normalized = normalizeServerUrl(server)
    const reservedIndex = serverUrls.value.indexOf(normalized)
    if (reservedIndex >= 0) setAdminPreference(reservedIndex)
    else setAdminServer(pairedAdminUrl(normalized))
    emit('submit', { username: u, password: p })
}
</script>

<template>
    <div class="login-overlay">
        <div class="login-decor" aria-hidden="true">
        <svg class="login-gear" viewBox="0 0 200 200">
            <path fill="#9ed492" fill-rule="evenodd" d="M166.2,84.47 L190.87,85.61 L191.98,98.07 L167.91,103.56 L165.1,119.65 L185.89,132.97 L180.62,144.32 L157.03,137.04 L146.55,149.57 L157.9,171.5 L147.66,178.69 L130.87,160.59 L115.53,166.2 L114.39,190.87 L101.93,191.98 L96.44,167.91 L80.35,165.1 L67.03,185.89 L55.68,180.62 L62.96,157.03 L50.43,146.55 L28.5,157.9 L21.31,147.66 L39.41,130.87 L33.8,115.53 L9.13,114.39 L8.02,101.93 L32.09,96.44 L34.9,80.35 L14.11,67.03 L19.38,55.68 L42.97,62.96 L53.45,50.43 L42.1,28.5 L52.34,21.31 L69.13,39.41 L84.47,33.8 L85.61,9.13 L98.07,8.02 L103.56,32.09 L119.65,34.9 L132.97,14.11 L144.32,19.38 L137.04,42.97 L149.57,53.45 L171.5,42.1 L178.69,52.34 L160.59,69.13 Z M100,78 a22,22 0 1,0 0.1,0 Z M100,64 a7,7 0 1,0 0.1,0 Z M131.18,82 a7,7 0 1,0 0.1,0 Z M131.18,118 a7,7 0 1,0 0.1,0 Z M100,136 a7,7 0 1,0 0.1,0 Z M68.82,118 a7,7 0 1,0 0.1,0 Z M68.82,82 a7,7 0 1,0 0.1,0 Z" />
        </svg>
        <svg class="login-ground" viewBox="0 0 1440 180" preserveAspectRatio="none">
            <path fill="#e7f7e4" d="M0 90c180 50 320-20 520 10s280 70 460 30 280-80 460-20v70H0z" />
            <path fill="#f4fbf3" d="M0 120c220 40 360-30 560 0s300 60 480 20 240-50 400-10v50H0z" />
        </svg>
        <svg class="login-leaf" viewBox="0 0 80 120" aria-hidden="true">
            <path fill="#c6ecc0" d="M48 112c-2-34 8-62 28-90-22 8-40 32-42 66-8 6-16 8-24 8 14 8 26 12 38 16z" />
            <path fill="#d9f5d2" d="M58 108c6-28 22-52 18-84-20 22-28 50-26 82 4 2 6 2 8 2z" />
        </svg>
        </div>

        <div class="login-stage">
            <div class="login-brand">
                <img src="/logo.png" width="76" height="76" class="login-logo" alt="" />
                <span class="login-app-name">All<span class="login-app-name-accent">Green</span></span>
                <p class="login-tagline">Minimalistic PaaS for observable software</p>
            </div>

            <h1 class="login-title">Sign in</h1>

            <div class="login-panels">
            <section class="login-card">
                <label class="login-field">
                    <span class="login-label">
                        <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="3" y="4" width="18" height="6" rx="1.5"/><rect x="3" y="14" width="18" height="6" rx="1.5"/></svg>
                        Server
                    </span>
                    <select v-model="serverChoice" class="login-input">
                        <option v-for="(url, index) in serverUrls" :key="url" :value="String(index)">{{ url }}</option>
                        <option value="custom">Custom address</option>
                    </select>
                </label>

                <label v-if="serverChoice === 'custom'" class="login-field">
                    <span class="login-label">
                        <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="12" r="8"/><path d="M4 12h16M12 4c2.5 2.8 2.5 13.2 0 16M12 4c-2.5 2.8-2.5 13.2 0 16"/></svg>
                        Server address
                    </span>
                    <input
                        v-model="customUrl"
                        type="text"
                        class="login-input"
                        placeholder="https://host:port"
                        autocomplete="off"
                        @keydown.enter="submit"
                    />
                </label>

                <label class="login-field">
                    <span class="login-label">
                        <svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="12" cy="8" r="3.2"/><path d="M5 19c1.4-3.2 3.8-4.8 7-4.8s5.6 1.6 7 4.8"/></svg>
                        Username
                    </span>
                    <input
                        v-model="username"
                        type="text"
                        class="login-input"
                        autocomplete="username"
                        placeholder="Enter username"
                        @keydown.enter="submit"
                    />
                </label>
            </section>

            <section class="login-card">
                <label class="login-field">
                    <span class="login-label">
                        <svg viewBox="0 0 24 24" aria-hidden="true"><rect x="6" y="11" width="12" height="9" rx="1.6"/><path d="M8.5 11V8.2a3.5 3.5 0 0 1 7 0V11"/></svg>
                        Password (PIN)
                    </span>
                    <div class="login-pin-display">{{ pin ? '•'.repeat(pin.length) : '' }}</div>
                </label>

                <div class="login-keypad">
                    <button type="button" class="login-key" @click="addDigit('7')">7</button>
                    <button type="button" class="login-key" @click="addDigit('8')">8</button>
                    <button type="button" class="login-key" @click="addDigit('9')">9</button>
                    <button type="button" class="login-key" @click="addDigit('4')">4</button>
                    <button type="button" class="login-key" @click="addDigit('5')">5</button>
                    <button type="button" class="login-key" @click="addDigit('6')">6</button>
                    <button type="button" class="login-key" @click="addDigit('1')">1</button>
                    <button type="button" class="login-key" @click="addDigit('2')">2</button>
                    <button type="button" class="login-key" @click="addDigit('3')">3</button>
                    <button type="button" class="login-key" @click="addDigit('0')">0</button>
                    <button type="button" class="login-key" @click="backspace" aria-label="Backspace">⌫</button>
                    <button type="button" class="login-key" @click="clearPin">C</button>
                </div>
            </section>
            </div>

            <p v-if="props.error" class="login-error">{{ props.error }}</p>

            <button
                type="button"
                class="login-submit"
                :disabled="!username.trim() || !pin || !chosenServer"
                @click="submit"
            >
                Sign in
                <span aria-hidden="true">→</span>
            </button>

            <footer class="login-footer">
                <p>
                    <span>Allgreen is an open-source project by</span>
                    <a href="https://github.com/itskovichanton/" target="_blank" rel="noopener noreferrer">Anton Itskovich</a>
                    <span class="login-footer-dot" aria-hidden="true">·</span>
                    <a class="login-footer-link" href="https://github.com/itskovichanton/allgreen" target="_blank" rel="noopener noreferrer">
                        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 2a10 10 0 0 0-3.16 19.49c.5.09.68-.22.68-.48v-1.7c-2.78.6-3.37-1.34-3.37-1.34-.46-1.16-1.11-1.47-1.11-1.47-.9-.62.07-.6.07-.6 1 .07 1.53 1.03 1.53 1.03.9 1.52 2.34 1.08 2.91.83.09-.65.35-1.08.63-1.33-2.22-.25-4.55-1.11-4.55-4.95 0-1.09.39-1.99 1.03-2.69-.1-.25-.45-1.27.1-2.64 0 0 .84-.27 2.75 1.02a9.56 9.56 0 0 1 5 0c1.91-1.29 2.75-1.02 2.75-1.02.55 1.37.2 2.39.1 2.64.64.7 1.03 1.6 1.03 2.69 0 3.85-2.34 4.7-4.57 4.95.36.31.68.92.68 1.85v2.74c0 .27.18.58.69.48A10 10 0 0 0 12 2z"/></svg>
                        GitHub
                    </a>
                    <span class="login-footer-dot" aria-hidden="true">·</span>
                    <a class="login-footer-link" href="#" target="_blank" rel="noopener noreferrer">
                        <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 21s-6.7-4.3-9.2-8C1 10.4 1.5 7 4.4 5.8c2-.8 3.9-.2 5.1 1.4L12 9.6l2.5-2.4c1.2-1.6 3.1-2.2 5.1-1.4 2.9 1.2 3.4 4.6 1.6 7.2-2.5 3.7-9.2 8-9.2 8z"/></svg>
                        Donate
                    </a>
                </p>
            </footer>
        </div>
    </div>
</template>

<style scoped>
.login-overlay {
    position: fixed;
    inset: 0;
    display: flex;
    align-items: center;
    justify-content: safe center;
    z-index: 2000;
    padding: 1.75rem 1.5rem 2.5rem;
    overflow: auto;
    background: #fff;
    font-family: 'Sora', -apple-system, BlinkMacSystemFont, sans-serif;
}

.login-decor {
    position: absolute;
    inset: 0;
    overflow: hidden;
    pointer-events: none;
}

.login-gear {
    position: absolute;
    left: -15rem;
    top: -15rem;
    width: min(34rem, 62vw);
    height: auto;
    opacity: 0.38;
    transform-origin: 50% 50%;
    animation: login-gear-spin 56s linear infinite;
}

@keyframes login-gear-spin {
    to {
        transform: rotate(360deg);
    }
}

@media (prefers-reduced-motion: reduce) {
    .login-gear {
        animation: none;
    }
}

.login-ground {
    position: absolute;
    left: 0;
    right: 0;
    bottom: 0;
    width: 100%;
    height: 9rem;
    pointer-events: none;
}

.login-leaf {
    position: absolute;
    right: 4vw;
    bottom: 1.25rem;
    width: 4.5rem;
    height: auto;
    pointer-events: none;
}

.login-stage {
    position: relative;
    z-index: 1;
    width: 100%;
    max-width: 760px;
}

.login-panels {
    display: grid;
    grid-template-columns: 1fr 1fr;
    gap: 1rem;
    align-items: start;
}

.login-brand {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 0.35rem;
    margin-bottom: 1.15rem;
}

.login-logo {
    width: 76px;
    height: 76px;
    border-radius: 18px;
    display: block;
    box-shadow: 0 8px 22px rgba(40, 120, 50, 0.12);
}

.login-app-name {
    font-size: 2rem;
    font-weight: 700;
    letter-spacing: -0.03em;
    color: #1a1a1c;
    line-height: 1.1;
}

.login-app-name-accent {
    color: #1fa84a;
}

.login-tagline {
    margin: 0;
    max-width: 28rem;
    font-size: 0.8125rem;
    font-weight: 300;
    line-height: 1.4;
    text-align: center;
    color: #8a8a90;
}

.login-card {
    background: #fff;
    border: 1px solid #eef3ee;
    border-radius: 22px;
    box-shadow: 0 16px 40px rgba(40, 90, 50, 0.06);
    padding: 1.35rem 1.35rem 1.2rem;
}

.login-title {
    margin: 0 0 1.15rem;
    font-size: 1.25rem;
    font-weight: 700;
    color: #1a1a1c;
    text-align: center;
}

.login-field {
    display: block;
    margin-bottom: 0.85rem;
}

.login-card .login-field:last-child {
    margin-bottom: 0;
}

.login-label {
    display: flex;
    align-items: center;
    gap: 0.4rem;
    font-size: 0.8125rem;
    font-weight: 500;
    color: #6b6b70;
    margin-bottom: 0.35rem;
}

.login-label svg {
    width: 15px;
    height: 15px;
    fill: none;
    stroke: #3cba4a;
    stroke-width: 1.8;
    stroke-linecap: round;
    stroke-linejoin: round;
}

.login-input {
    width: 100%;
    padding: 0.62rem 0.8rem;
    font-size: 0.95rem;
    font-family: inherit;
    color: #1a1a1c;
    background: #fff;
    border: 1px solid #e4eee4;
    border-radius: 12px;
    outline: none;
    box-sizing: border-box;
}

.login-input:focus {
    border-color: #7dce86;
}

.login-pin-display {
    min-height: 2.55rem;
    padding: 0.55rem 0.8rem;
    font-size: 1.15rem;
    letter-spacing: 0.28em;
    color: #1a1a1c;
    background: #fff;
    border: 1px solid #e4eee4;
    border-radius: 12px;
}

.login-keypad {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 0.45rem;
    margin: 0.85rem 0 0;
}

.login-key {
    padding: 0.7rem 0.4rem;
    font-size: 1.05rem;
    font-weight: 500;
    font-family: inherit;
    color: #3a3a3e;
    background: #f3faf4;
    border: none;
    border-radius: 12px;
    cursor: pointer;
}

.login-key:hover {
    background: #e7f6e9;
}

.login-error {
    margin: 0 0 0.75rem;
    font-size: 0.875rem;
    color: #dc2626;
    text-align: center;
}

.login-submit {
    width: min(280px, 100%);
    margin: 1.15rem auto 0;
    display: flex;
    align-items: center;
    justify-content: center;
    gap: 0.45rem;
    padding: 0.78rem 1rem;
    font-size: 1rem;
    font-weight: 600;
    font-family: inherit;
    color: #fff;
    background: linear-gradient(90deg, #3dce55, #149a3c);
    border: none;
    border-radius: 14px;
    cursor: pointer;
    box-shadow: 0 8px 16px rgba(24, 150, 60, 0.18);
}

.login-submit:hover:not(:disabled) {
    filter: brightness(0.97);
}

.login-submit:disabled {
    cursor: not-allowed;
    filter: saturate(0.85);
    box-shadow: none;
}

.login-footer {
    margin: 0.9rem 0 0;
    font-size: 0.78rem;
    font-weight: 300;
    line-height: 1.45;
    text-align: center;
    color: #8a8a90;
}

.login-footer p {
    margin: 0;
    display: flex;
    align-items: center;
    justify-content: center;
    flex-wrap: wrap;
    gap: 0.35rem;
}

.login-footer a {
    color: #1fa84a;
    text-decoration: none;
}

.login-footer a:hover {
    text-decoration: underline;
}

.login-footer-dot {
    line-height: 1;
}

.login-footer-link {
    display: inline-flex;
    align-items: center;
    gap: 0.28rem;
    line-height: 1;
}

.login-footer-link svg {
    display: block;
    width: 14px;
    height: 14px;
    fill: #1fa84a;
}

@media (max-width: 720px) {
    .login-panels {
        grid-template-columns: 1fr;
    }
}
</style>
