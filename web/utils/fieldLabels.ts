/**
 * Maps API JSON field names to human-readable labels for tables and UI.
 * Key is the API field name; value is the display label.
 */
export const FIELD_LABELS: Record<string, string> = {
    // Table blocks / titles
    most_long_requests: 'Longest requests',
    stats_by_url: 'Stats by URL',

    // Map key column
    url: 'URL',
    key: 'Key',

    // Request stats (stats_by_url)
    avg_time: 'Avg time, s',
    max_time: 'Max time, s',
    ago: 'Elapsed, s',
    ago_sec: 'Elapsed, s',
    connection_fail_count: 'Connection failures',
    connection_success_count: 'Successful connections',
    connection_problem_actual: 'Connection problem active',
    err_response_count: 'Error responses',
    err_response_problem_actual: 'Response problem active',
    response_statuses: 'Response codes',

    // Logger idle (map of channels)
    idle_ms: 'Idle, ms',
    idle_too_long: 'Idle too long',
    limit_sec: 'Limit, s',

    // Metrics and percentiles (key-value tables)
    avg: 'Average',
    min: 'Min',
    max: 'Max',
    p50: 'p50 (median)',
    p95: 'p95',
    p99: 'p99',
    median: 'Median',
    mean: 'Mean',

    // Typical request fields (most_long_requests, etc.)
    method: 'Method',
    duration: 'Duration, ms',
    status: 'Status',
    path: 'Path',
    request_url: 'Request URL',
    response_time: 'Response time, s',
    timestamp: 'Time',
    count: 'Count',
    total: 'Total',
    success: 'Success',
    failed: 'Failures',
    error: 'Error',
    message: 'Message',
    name: 'Name',
    type: 'Type',
    id: 'ID',
    code: 'Code',
    reason: 'Reason',
    created_at: 'Created',
    updated_at: 'Updated',
    hasError: 'Has error',
    has_error: 'Has error',
}

/**
 * Returns a display label for a field, or the original key if no mapping exists.
 */
export function translateField(key: string): string {
    if (!key || typeof key !== 'string') return key
    return FIELD_LABELS[key] ?? key
}