"""Pure functions: command output in, plain dicts out."""
import json
import re
import shlex

GIB = 1024 ** 3
_UNITS = {"KB": 1 / 1024 ** 2, "MB": 1 / 1024, "GB": 1, "TB": 1024, "PB": 1024 ** 2}


def size_to_gb(text):
    m = re.match(r"\s*(\d+)\s*([KMGTP]B)", text or "")
    if not m:
        return None
    value = int(m.group(1)) * _UNITS[m.group(2)]
    return int(value) if value == int(value) else round(value, 2)


def key_values(text):
    out = {}
    for line in text.splitlines():
        key, sep, value = line.partition(":")
        if sep:
            out.setdefault(key.strip(), value.strip())
    return out


def lscpu(text):
    kv = key_values(text)

    def num(key):
        return int(kv[key]) if kv.get(key, "").isdigit() else None

    per_socket, sockets = num("Core(s) per socket"), num("Socket(s)")
    return {
        "model": kv.get("Model name"),
        "architecture": kv.get("Architecture"),
        "physical_cores": per_socket * sockets if per_socket and sockets else None,
        "threads": num("CPU(s)"),
        "max_mhz": round(float(kv["CPU max MHz"])) if "CPU max MHz" in kv else None,
    }


def meminfo(text):
    kv = key_values(text)

    def gb(key):
        return round(int(kv[key].split()[0]) / 1024 ** 2, 1) if key in kv else None

    return {"usable_gb": gb("MemTotal"), "available_gb": gb("MemAvailable"), "swap_gb": gb("SwapTotal")}


def dmi_memory(text):
    """dmidecode prints one block per structure. Parse block by block: a plain search
    for "Size:" would also pick up "Volatile Size", "Cache Size" and friends."""
    modules, max_gb, slots = [], 0, 0
    for block in re.split(r"\n\s*\n", text):
        lines = [line.strip() for line in block.splitlines()]
        kv = key_values(block)
        if "Physical Memory Array" in lines and kv.get("Use") == "System Memory":
            max_gb += size_to_gb(kv.get("Maximum Capacity")) or 0
            count = kv.get("Number Of Devices", "")
            slots += int(count) if count.isdigit() else 0
        elif "Memory Device" in lines:
            size = size_to_gb(kv.get("Size"))
            modules.append({"slot": kv.get("Locator"), "size_gb": size,
                            "empty": kv.get("Size") == "No Module Installed",
                            "type": kv.get("Type"), "speed": kv.get("Speed"),
                            "form_factor": kv.get("Form Factor")})
    if not modules:
        return None
    installed = [m for m in modules if not m["empty"]]
    sizes = [m["size_gb"] for m in installed]
    soldered = [m for m in installed
                if m["form_factor"] == "Row Of Chips" or (m["type"] or "").startswith("LPDDR")]
    slots = slots or len(modules)
    return {
        "installed_gb": sum(sizes) if None not in sizes else None,
        "max_supported_gb": max_gb or None,
        "total_slots": slots,
        "used_slots": len(installed),
        "free_slots": max(slots - len(installed), 0),
        "max_per_slot_gb": max_gb // slots if max_gb and slots else None,
        "looks_soldered": bool(soldered),
        "modules": installed,
    }


def lsblk(text):
    disks = []
    for d in json.loads(text).get("blockdevices", []):
        name = d.get("name", "")
        if d.get("type") != "disk" or name.startswith(("loop", "ram", "zram")):
            continue
        tran = d.get("tran")
        rota = d.get("rota") in (True, "1", 1)  # old lsblk prints strings
        if tran == "nvme" or name.startswith("nvme"):
            kind = "NVMe SSD"
        elif name.startswith("mmcblk"):
            kind = "eMMC or SD card"
        elif tran == "usb":
            kind = "USB drive"  # the rotation flag is unreliable over USB
        elif tran in ("sata", "ata"):
            kind = "SATA hard disk" if rota else "SATA SSD"
        else:
            kind = "unknown"
        size = d.get("size")
        if size is not None and int(size) == 0:
            continue  # empty card readers and the like
        disks.append({"name": name, "model": (d.get("model") or "").strip() or None, "kind": kind,
                      "size_gb": round(int(size) / 1e9) if size else None})
    return disks


def lspci(text):
    devices = []
    for line in text.splitlines():
        try:
            parts = shlex.split(line)
        except ValueError:
            continue
        if len(parts) >= 4:
            devices.append({"class": parts[1], "vendor": parts[2], "model": parts[3]})
    return devices


def nvidia(text):
    gpus = []
    for line in text.strip().splitlines():
        fields = [f.strip() for f in line.split(",")]
        if len(fields) == 3 and fields[1].isdigit():
            gpus.append({"model": fields[0], "vram_gb": round(int(fields[1]) / 1024, 1), "driver": fields[2]})
    return gpus
