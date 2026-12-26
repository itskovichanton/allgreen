export type DeployGroup = {
    id?: number
    name?: string
}

export type DeployCategory = {
    id?: number
    name?: string
    strid?: string
}

export type ServiceTeamAccount = {
    username?: string
    id?: number
    role?: string
    name?: string
}

export type ServiceTeamMember = {
    account?: ServiceTeamAccount | null
    service_role?: string
    email?: string
    additional_contact?: string
    telegram_username?: string
    on_duty?: boolean
    duty_role?: DutyRole | ''
    can_take_duty?: boolean
}

export type DutyRole = 'primary' | 'backup'

export type DutyOfficer = {
    user_id?: number
    role?: DutyRole
    since?: string
    assigned_by?: string | null
}

export type DeployService = {
    id?: number
    name?: string
    title?: string
    description?: string
    group?: DeployGroup | null
    category?: DeployCategory | null
    repo_url?: string
    tags?: string[]
    created_at?: string
    longread?: string
    info_synced_at?: string | null
    contacts?: { name?: string; description?: string | null; telegram?: string | null }[] | null
    workgroups?: { title?: string; telegram?: string | null }[] | null
    team?: ServiceTeamMember[] | null
    duty?: {
        user_id?: number | null
        since?: string | null
        assigned_by?: string | null
        officers?: DutyOfficer[]
    } | null
}

export type DeployInfo = {
    port?: string | number
    last_start?: string
    port_status?: string
    pid?: string | number
    status?: string
    active?: string
    load?: string
    name?: string
    systemd_name?: string
    url?: string
    internal_url?: string
    machine?: string | { ip?: string; name?: string } | null
    version?: string
    author?: string
    env?: string
    service_type?: string
    service?: DeployService | null
    team?: ServiceTeamMember[] | null
    healthcheck_enabled?: boolean
}
