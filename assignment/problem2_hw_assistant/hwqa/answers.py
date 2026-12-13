"""Plain answers built directly from tool data. Used when there is no model, and
whenever the model's answer fails the fact check."""


def known(value, unit=""):
    return f"{value}{unit}" if value not in (None, "") else "unknown"


def cpu(d, q):
    if not d.get("model"):
        return "I couldn't determine the processor."
    return (f"Processor: {d['model']}. Physical cores: {known(d.get('physical_cores'))}, "
            f"threads: {known(d.get('threads'))}, max clock: {known(d.get('max_mhz'), ' MHz')}.")


def memory(d, q):
    if "used_slots" not in d:
        text = f"The system sees {known(d.get('usable_gb'), ' GB')} of usable RAM" \
               f" ({known(d.get('available_gb'), ' GB')} free right now)."
        return text + " I don't know the slot count or the maximum supported."
    lines = [f"You have {known(d['installed_gb'], ' GB')} installed, using {d['used_slots']} of "
             f"{d['total_slots']} slots ({known(d.get('available_gb'), ' GB')} free right now)."]
    details = sorted({f"{m['type']} at {m['speed']}" for m in d["modules"]})
    if details:
        lines.append("Type: " + ", ".join(details) + ".")
    maximum, installed = d["max_supported_gb"], d["installed_gb"]
    if d["looks_soldered"]:
        lines.append("The memory looks soldered to the board, so it may not be upgradeable.")
    elif not maximum or installed is None:
        lines.append("The maximum supported capacity is not reported.")
    elif installed >= maximum:
        lines.append(f"You are already at the reported maximum of {maximum} GB.")
    elif d["free_slots"]:
        stick = min(d["max_per_slot_gb"], maximum - installed)
        lines.append(f"The firmware reports a maximum of {maximum} GB, so you should be able to add "
                     f"a stick of up to {stick} GB.")
    else:
        lines.append(f"The firmware reports a maximum of {maximum} GB, but all slots are full, "
                     f"so you would have to replace a module.")
    if maximum:
        lines.append("Firmware limits are sometimes wrong, so check the maker's spec sheet before buying.")
    return " ".join(lines)


def storage(d, q):
    out = []
    if d.get("disks"):
        if "nvme" in q.lower():
            found = any(x["kind"] == "NVMe SSD" for x in d["disks"])
            out.append("Yes, there is an NVMe drive." if found else "No, I don't see an NVMe drive.")
        out += [f"{x['name']}: {known(x['model'])}, {x['kind']}, {known(x['size_gb'], ' GB')}." for x in d["disks"]]
    else:
        out.append("I couldn't list the disks.")
    if "root_free_gb" in d:
        out.append(f"The root filesystem has {d['root_free_gb']} GB free of {d['root_total_gb']} GB.")
    return " ".join(out)


def gpu(d, q):
    if not d.get("gpus"):
        return "I couldn't find a graphics device."
    out = [f"Graphics: {g['vendor']} {g['model'] or '(model unknown)'}." for g in d["gpus"]]
    if d.get("nvidia"):
        out += [f"{g['model']} has {g['vram_gb']} GB of video memory (driver {g['driver']})." for g in d["nvidia"]]
    else:
        out.append("I don't know the video memory size.")
    return " ".join(out)


def network(d, q):
    if d.get("adapters") is None:
        return f"I couldn't identify the adapters. Interfaces present: {', '.join(d['interfaces']) or 'none'}."
    if not d["adapters"]:
        return "No PCI network adapter found (it could be a USB one)."
    return " ".join(f"{a['class']}: {a['vendor']} {a['model']}." for a in d["adapters"])


def battery(d, q):
    if not d["batteries"]:
        return "I couldn't find a battery."
    return " ".join(f"Battery at {known(b['charge_percent'], '%')} ({known(b['status'])}), health "
                    f"{known(b['health_percent'], '%')} of design capacity, cycles: {known(b['cycle_count'])}."
                    for b in d["batteries"])


def system(d, q):
    return (f"Machine: {known(d['vendor'])} {known(d['model'])}. BIOS {known(d['bios_version'])}. "
            f"OS: {known(d['os'])}, kernel {known(d['kernel'])}.")


FORMATTERS = {"get_cpu": cpu, "get_memory": memory, "get_storage": storage, "get_gpu": gpu,
              "get_network": network, "get_battery": battery, "get_system": system}


def render(results, question):
    parts = []
    for name, data in results.items():
        parts.append(FORMATTERS[name](data, question))
        if data.get("unavailable"):
            parts.append("(Not available: " + "; ".join(data["unavailable"]) + ".)")
    return " ".join(parts)
