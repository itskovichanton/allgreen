<script setup lang="ts">
import type { Project, ProjectId } from '~/types/project'
import { cardCheck, isDutyMuted, type MuteCheck } from '~/utils/dutyMute'

const props = defineProps<{
    projects: Project[]
    updatedIds: Set<ProjectId>
    dutyByIp?: Record<string, string>
    dutyByService?: Record<string, string>
    mutedChecks?: MuteCheck[]
    foldSignal?: { n: number; open: boolean } | null
}>()

function dutyName(project: Project) {
    const service = project.service?.trim().toLowerCase()
    if (service && props.dutyByService?.[service]) return props.dutyByService[service]
    if (project.machine_ip && props.dutyByIp?.[project.machine_ip]) return props.dutyByIp[project.machine_ip]
    return ''
}

const emit = defineEmits<{
    select: [projectId: ProjectId]
}>()

function onSelect(projectId: ProjectId) {
    emit('select', projectId)
}
</script>

<template>
    <TransitionGroup name="list" tag="ul" class="project-list" move-class="list-move">
        <ProjectCard
            v-for="project in projects"
            :key="project.id"
            :project="project"
            :is-updated="updatedIds.has(project.id)"
            :duty-name="dutyName(project)"
            :duty-off="isDutyMuted(cardCheck(project), props.mutedChecks || [])"
            :fold-signal="foldSignal"
            @click="onSelect(project.id)"
        />
    </TransitionGroup>
</template>

<style scoped>
.project-list {
    list-style: none;
    margin: 0;
    padding: 0;
    display: flex;
    flex-direction: column;
    gap: 0.75rem;
    position: relative;
}

.list-move {
    transition: transform 0.6s cubic-bezier(0.34, 1.56, 0.64, 1);
    will-change: transform;
}

.list-enter-active,
.list-leave-active {
    transition: all 0.5s cubic-bezier(0.4, 0, 0.2, 1);
}

.list-enter-from,
.list-leave-to {
    opacity: 0;
    transform: translateY(-8px);
}

.list-leave-active {
    position: absolute;
    width: 100%;
}
</style>
