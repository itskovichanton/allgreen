<script setup lang="ts">
const { lastUsername } = useAuth()
const { serverUrls, preferenceIndex, customBaseUrl, setSelectedServer } = useApiBaseUrl()
const { setApiPreference: setAdminPreference } = useApiBaseUrl('admin')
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
    const reservedIndex = serverUrls.value.indexOf(normalizeServerUrl(server))
    if (reservedIndex >= 0) setAdminPreference(reservedIndex)
    emit('submit', { username: u, password: p })
}
</script>

<template>
    <div class="login-overlay">
        <div class="login-card">
            <div class="login-brand">
                <img src="/logo.png" width="48" height="48" class="login-logo" alt="" />
                <span class="login-app-name">Allgreen</span>
                <p class="login-tagline">Minimalistic PaaS for observable software</p>
            </div>
            <h1 class="login-title">Sign in</h1>

            <label class="login-field">
                <span class="login-label">Server</span>
                <select v-model="serverChoice" class="login-input">
                    <option v-for="(url, index) in serverUrls" :key="url" :value="String(index)">{{ url }}</option>
                    <option value="custom">Custom address</option>
                </select>
            </label>

            <label v-if="serverChoice === 'custom'" class="login-field">
                <span class="login-label">Server address</span>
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
                <span class="login-label">Username</span>
                <input
                    v-model="username"
                    type="text"
                    class="login-input"
                    autocomplete="username"
                    placeholder="Enter username"
                    @keydown.enter="submit"
                />
            </label>

            <label class="login-field">
                <span class="login-label">Password (PIN)</span>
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
                <button type="button" class="login-key login-key--wide" @click="backspace">⌫</button>
                <button type="button" class="login-key login-key--wide" @click="clearPin">C</button>
            </div>

            <p v-if="props.error" class="login-error">{{ props.error }}</p>

            <button
                type="button"
                class="login-submit"
                :disabled="!username.trim() || !pin || !chosenServer"
                @click="submit"
            >
                SIGN IN
            </button>
        </div>
        <footer class="login-footer">
            <p>
                Allgreen is an open-source project by
                <a href="https://github.com/itskovichanton/">Anton Itskovich</a>.
                Feel free to fork it on
                <a href="https://github.com/itskovichanton/allgreen">GitHub</a>.
            </p>
        </footer>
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
    padding: 1.25rem 1.5rem 5.5rem;
    overflow: auto;
}

.login-overlay::before {
    content: '';
    position: absolute;
    inset: 0;

    z-index: -1;
}

.login-card {
    position: relative;
    z-index: 1;
    font-family: 'Sora', -apple-system, BlinkMacSystemFont, sans-serif;
    width: 100%;
    max-width: 420px;
}

.login-brand {
    display: flex;
    flex-direction: column;
    align-items: center;
    gap: 0.4rem;
    margin-bottom: 0.75rem;
}

.login-logo {
    border-radius: 5px;
    display: block;
}

.login-app-name {
    font-size: 1.25rem;
    font-weight: 300;
    color: #1a1a1c;
}

.login-tagline {
    margin: 0;
    max-width: 22rem;
    font-size: 0.875rem;
    font-weight: 300;
    line-height: 1.4;
    text-align: center;
    color: #6b6b70;
}

.login-footer {
    position: absolute;
    left: 1rem;
    right: 1rem;
    bottom: 1.25rem;
    z-index: 1;
    margin: 0;
    font-size: 0.8125rem;
    font-weight: 300;
    line-height: 1.45;
    text-align: center;
    color: #6b6b70;
}

.login-footer p {
    margin: 0;
}

.login-footer a {
    color: #1a1a1c;
}

.login-app-name-accent {
    color: #6b6b70;
    font-weight: 200;
}

.login-title {
    margin: 0 0 1rem;
    font-size: 1.5rem;
    font-weight: 600;
    color: #1a1a1c;
    text-align: center;
}

.login-field {
    display: block;
    margin-bottom: 1rem;
}

.login-label {
    display: block;
    font-size: 0.8125rem;
    font-weight: 500;
    color: #6b6b70;
    margin-bottom: 0.35rem;
}

.login-input {
    width: 100%;
    padding: 0.6rem 0.75rem;
    font-size: 1rem;
    border: 1px solid rgba(0, 0, 0, 0.15);
    border-radius: 10px;
    outline: none;
    box-sizing: border-box;
}

.login-input:focus {
    border-color: #6b6b70;
}

.login-pin-display {
    min-height: 2.5rem;
    padding: 0.6rem 0.75rem;
    font-size: 1.25rem;
    letter-spacing: 0.25em;
    color: #1a1a1c;
    background: rgba(0, 0, 0, 0.04);
    border: 1px solid rgba(0, 0, 0, 0.15);
    border-radius: 10px;
}

.login-keypad {
    display: grid;
    grid-template-columns: repeat(3, 1fr);
    gap: 0.5rem;
    margin: 1.25rem 0 1rem;
}

.login-key {
    padding: 0.75rem;
    font-size: 1.25rem;
    font-weight: 500;
    color: #1a1a1c;
    background: rgba(0, 0, 0, 0.06);
    border: 1px solid rgba(0, 0, 0, 0.1);
    border-radius: 10px;
    cursor: pointer;
    transition: background 0.15s;
}

.login-key:hover {
    background: rgba(0, 0, 0, 0.1);
}

.login-key--wide {
    grid-column: span 1;
    font-size: 1rem;
}

.login-error {
    margin: 0 0 1rem;
    font-size: 0.875rem;
    color: #dc2626;
    text-align: center;
}

.login-submit {
    width: 100%;
    padding: 0.75rem 1rem;
    font-size: 1rem;
    font-weight: 600;
    color: #fff;
    background: #1a1a1c;
    border: none;
    border-radius: 10px;
    cursor: pointer;
    transition: opacity 0.2s;
}

.login-submit:hover:not(:disabled) {
    opacity: 0.9;
}

.login-submit:disabled {
    opacity: 0.5;
    cursor: not-allowed;
}
</style>
