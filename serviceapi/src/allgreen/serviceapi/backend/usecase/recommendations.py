def _get_cpu_recommendations(info: dict) -> str:
    if not info:
        return ""
    """
    Returns text recommendations for CPU tuning based on metrics.
    Output format is Telegram markdown.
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

    # 1. CPU utilization check
    if load_per_core > 0.9:
        rec.append(
            "- CPU utilization is high. Consider:\n"
            "  – optimizing the heaviest processes\n"
            "  – limiting background jobs\n"
            "  – adding CPU cores\n"
            "  – moving part of the load to other hardware"
        )
    elif load_per_core < 0.3:
        rec.append(
            "- Average CPU utilization is low. The configuration looks adequate; "
            "you can run additional services if needed."
        )

    # 3. CPU frequency
    curr_freq = freq.get("current_mhz")
    max_freq = freq.get("max_mhz")
    if max_freq != 'unknown' and curr_freq != 'unknown' and curr_freq and max_freq and float(curr_freq) < float(
            max_freq) * 0.6:
        rec.append(
            "- Current CPU frequency is well below the maximum. Possible actions:\n"
            "  – disable power-saving limits\n"
            "  – check for thermal throttling\n"
            "  – confirm the workload actually needs higher frequency"
        )

    # 4. Throttling
    if throttling != 'unknown' and throttling > 0:
        rec.append(
            "- CPU throttling detected. This reduces performance.\n"
            "  Improve cooling and check temperature under load."
        )

    # 5. Interrupts and system calls
    irq = interrupts.get("irq_total", 0)
    softirq = interrupts.get("softirq_total", 0)
    ctxt = extended.get("context_switches", 0)
    steal = extended.get("steal_time", 0)

    if steal != 'unknown' and steal > 5:
        rec.append(
            "- High steal time. The virtual machine is not getting its fair share of CPU.\n"
            "  Recommendations:\n"
            "  – move the VM to a less loaded host\n"
            "  – increase guaranteed resources in the hypervisor"
        )

    if ctxt > 1000000:
        rec.append(
            "- Very high context-switch rate. Possible causes:\n"
            "  – too many small processes\n"
            "  – IRQ/driver issues\n"
            "  – inefficient thread scheduling\n"
            "  Review processes with top/htop."
        )

    if irq > 1000000 or softirq > 1000000:
        rec.append(
            "- High IRQ/SoftIRQ activity. Possible causes:\n"
            "  – network overload\n"
            "  – heavy disk I/O\n"
            "  – driver issues\n"
            "  Enable irqbalance and check network adapter load."
        )

    # 6. General advice under clear high load
    if load1 > cores * 1.2:
        rec.append(
            "- 1-minute load average exceeds core count.\n"
            "  The machine is at its limit; scaling or optimization is recommended."
        )

    # 7. No issues
    if not rec:
        rec.append("- CPU behavior looks stable and needs no intervention.")

    # Final line
    return "CPU optimization recommendations (model={cpu_model})\n\n" + '\n\n'.join(rec)


def _get_machine_resource_guttlers(info: dict) -> str:
    if not info:
        return ""
    info = info.get("summary")
    return f'Heaviest processes:\n{info}'