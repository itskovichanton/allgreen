<script setup lang="ts">
const props = withDefaults(defineProps<{
    userId: number
    hasAvatar?: boolean
    large?: boolean
}>(), {
    hasAvatar: false,
    large: false,
})

const { fetchAdmin } = useAdminApi()
const { avatarRevision } = useAccess()
const url = ref('')
let objectUrl = ''

async function load() {
    if (objectUrl) {
        URL.revokeObjectURL(objectUrl)
        objectUrl = ''
    }
    url.value = ''
    if (!props.hasAvatar || !props.userId) return
    const response = await fetchAdmin(`/user/avatar/${props.userId}`)
    if (!response.ok) return
    const blob = await response.blob()
    objectUrl = URL.createObjectURL(blob)
    url.value = objectUrl
}

watch(() => [props.userId, props.hasAvatar, avatarRevision.value], () => {
    void load()
}, { immediate: true })

onUnmounted(() => {
    if (objectUrl) URL.revokeObjectURL(objectUrl)
})
</script>

<template>
    <img v-if="url" :src="url" class="round-avatar" :class="{ 'round-avatar--large': large }" alt="" />
    <span v-else class="round-avatar round-avatar--empty" :class="{ 'round-avatar--large': large }" aria-hidden="true">
        <svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2">
            <path d="M20 21a8 8 0 0 0-16 0"/>
            <circle cx="12" cy="7" r="4"/>
        </svg>
    </span>
</template>

<style scoped>
.round-avatar {
    width: 2.25rem;
    height: 2.25rem;
    border-radius: 50%;
    object-fit: cover;
    display: block;
    background: rgba(0, 0, 0, 0.05);
}

.round-avatar--empty {
    display: flex;
    align-items: center;
    justify-content: center;
    color: var(--gray, #6b6b70);
}

.round-avatar--empty svg {
    width: 1.05rem;
    height: 1.05rem;
}

.round-avatar--large {
    width: 4.5rem;
    height: 4.5rem;
}
</style>
