/**
 * Словарь перевода имён полей JSON (с сервера) на русский для отображения в таблицах и UI.
 * Ключ — имя поля в API, значение — подпись на русском.
 */
export const FIELD_LABELS: Record<string, string> = {
    // Блоки / заголовки таблиц
    most_long_requests: 'Самые долгие запросы',
    stats_by_url: 'Статистика по URL',

    // Колонка ключа мапы
    url: 'URL',
    key: 'Ключ',

    // Статистика по запросам (stats_by_url)
    avg_time: 'Среднее время, с',
    max_time: 'Макс. время, с',
    ago: 'Прошло, с',
    ago_sec: 'Прошло, с',
    connection_fail_count: 'Ошибок соединения',
    connection_success_count: 'Успешных соединений',
    connection_problem_actual: 'Проблема соединения актуальна',
    err_response_count: 'Ошибочных ответов',
    err_response_problem_actual: 'Проблема ответов актуальна',
    response_statuses: 'Коды ответов',

    // Метрики и перцентили (таблицы ключ-значение)
    avg: 'Среднее',
    min: 'Мин.',
    max: 'Макс.',
    p50: 'p50 (медиана)',
    p95: 'p95',
    p99: 'p99',
    median: 'Медиана',
    mean: 'Среднее',

    // Типичные поля запросов (most_long_requests и др.)
    method: 'Метод',
    duration: 'Длительность, мс',
    status: 'Статус',
    path: 'Путь',
    request_url: 'URL запроса',
    response_time: 'Время ответа, с',
    timestamp: 'Время',
    count: 'Количество',
    total: 'Всего',
    success: 'Успешно',
    failed: 'Ошибки',
    error: 'Ошибка',
    message: 'Сообщение',
    name: 'Название',
    type: 'Тип',
    id: 'ID',
    code: 'Код',
    reason: 'Причина',
    created_at: 'Создано',
    updated_at: 'Обновлено',
    hasError: 'Есть ошибка',
    has_error: 'Есть ошибка',
}

/**
 * Возвращает русскую подпись для поля или исходный ключ, если перевода нет.
 */
export function translateField(key: string): string {
    if (!key || typeof key !== 'string') return key
    return FIELD_LABELS[key] ?? key
}
