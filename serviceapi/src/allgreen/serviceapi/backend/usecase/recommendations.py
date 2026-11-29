def _get_cpu_recommendations(info: dict) -> str:
    if not info:
        return ""
    """
    Возвращает текстовые рекомендации по оптимизации работы CPU на основе метрик.
    Формат вывода — телеграм‑маркдаун.
    """

    rec = []
    cpu_model = info.get("cpu_model", "unknown")
    cores = info.get("cpu_cores", 1)
    load = info.get("load_average", {})
    load_per_core = info.get("load_per_core", 0)
    temp = info.get("cpu_temperature_celsius", None)
    freq = info.get("cpu_frequency", {})
    throttling = info.get("cpu_throttling_count", 0)
    interrupts = info.get("interrupts", {})
    extended = info.get("cpu_extended", {})

    load1 = load.get("1min", 0)
    load5 = load.get("5min", 0)
    load15 = load.get("15min", 0)

    # 1. Проверка загрузки CPU
    if load_per_core > 0.9:
        rec.append(
            "- Наблюдается высокая загрузка CPU. Рассмотрите:\n"
            "  – оптимизацию наиболее тяжёлых процессов\n"
            "  – ограничение фоновых задач\n"
            "  – добавление вычислительных ядер\n"
            "  – перенос части нагрузки на другое оборудование"
        )
    elif load_per_core < 0.3:
        rec.append(
            "- Средняя загрузка CPU низкая. Конфигурация выглядит достаточной, "
            "можно запускать дополнительные сервисы при необходимости."
        )

    # 3. Частота CPU
    curr_freq = freq.get("current_mhz")
    max_freq = freq.get("max_mhz")
    if max_freq != 'unknown' and curr_freq != 'unknown' and curr_freq and max_freq and float(curr_freq) < float(
            max_freq) * 0.6:
        rec.append(
            "- Текущая частота CPU значительно ниже максимальной. Возможные действия:\n"
            "  – отключить ограничения энергосбережения\n"
            "  – проверить, не происходит ли thermal throttling\n"
            "  – убедиться, что нагрузка действительно требует повышения частоты"
        )

    # 4. Троттлинг
    if throttling != 'unknown' and throttling > 0:
        rec.append(
            "- Обнаружен throttling CPU. Это снижает производительность.\n"
            "  Рекомендуется улучшить охлаждение и проверить температуру � под нагрузкой."
        )

    # 5. Прерывания и системные вызовы
    irq = interrupts.get("irq_total", 0)
    softirq = interrupts.get("softirq_total", 0)
    ctxt = extended.get("context_switches", 0)
    steal = extended.get("steal_time", 0)

    if steal != 'unknown' and steal > 5:
        rec.append(
            "- Высокий steal time. Виртуальная машина недополучает CPU.\n"
            "  Рекомендации:\n"
            "  – перенести VM на менее загруженный хост\n"
            "  – увеличить гарантированные ресурсы в гипервизоре"
        )

    if ctxt > 1000000:
        rec.append(
            "- Очень высокое количество переключений контекста. Возможны:\n"
            "  – чрезмерное количество мелких процессов\n"
            "  – проблемы с IRQ/драйверами\n"
            "  – неэффективное распределение потоков\n"
            "  Рекомендуется проанализировать процессы top/htop."
        )

    if irq > 1000000 or softirq > 1000000:
        rec.append(
            "- Высокая активность IRQ/SoftIRQ. Возможные причины:\n"
            "  – перегруженная сеть\n"
            "  – интенсивная работа дисков\n"
            "  – проблемы с драйверами\n"
            "  Рекомендуется включить irqbalance и проверить нагрузку сетевой карты."
        )

    # 6. Общие рекомендации при явной высокой нагрузке
    if load1 > cores * 1.2:
        rec.append(
            "- Средняя нагрузка за 1 минуту превышает количество ядер.\n"
            "  Машина работает на пределе, рекомендуются масштабирование или оптимизация."
        )

    # 7. Если нет проблем
    if not rec:
        rec.append("- Работа CPU выглядит стабильной и не требует вмешательства.")

    # Финальная строка
    return "Рекомендации по оптимизации CPU (модель={cpu_model})\n\n" + '\n\n'.join(rec)


def _get_machine_resource_guttlers(info: dict) -> str:
    if not info:
        return ""
    info = info.get("summary")
    return f'Самые тяжелые процессы:\n{info}'
