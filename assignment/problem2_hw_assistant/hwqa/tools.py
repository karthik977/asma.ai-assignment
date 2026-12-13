"""The tools the assistant can call. None of them take arguments.

Each returns a dict. Anything that could not be read is listed under "unavailable"
with the reason, so the answer can say so instead of filling the gap.
"""
import glob
import os
import shutil

from . import parsers, runner

PCI_VENDORS = {"0x8086": "Intel", "0x10de": "NVIDIA", "0x1002": "AMD"}


def read(path):
    try:
        with open(path, encoding="utf-8", errors="replace") as f:
            return f.read().strip()
    except OSError:
        return None


def _try(missing, key, parse):
    try:
        return parse(runner.run(key))
    except runner.Unavailable as exc:
        missing.append(str(exc))
    except (ValueError, KeyError) as exc:
        missing.append(f"could not parse {key} output: {exc}")
    return None


def get_cpu():
    missing = []
    info = _try(missing, "lscpu", parsers.lscpu)
    if not info or not info["model"]:
        cpuinfo = parsers.key_values(read("/proc/cpuinfo") or "")
        info = {**(info or {}), "model": cpuinfo.get("model name"), "threads": os.cpu_count()}
    return {**info, "unavailable": missing}


def get_memory():
    missing = []
    info = parsers.meminfo(read("/proc/meminfo") or "")
    slots = _try(missing, "dmi_memory", parsers.dmi_memory)
    if slots:
        info.update(slots)
    elif not missing:
        missing.append("the firmware does not report memory slot details")
    return {**info, "unavailable": missing}


def get_storage():
    missing = []
    info = {"disks": _try(missing, "lsblk", parsers.lsblk)}
    try:
        usage = shutil.disk_usage("/")
        info["root_total_gb"], info["root_free_gb"] = round(usage.total / 1e9), round(usage.free / 1e9)
    except OSError:
        missing.append("could not read free space")
    return {**info, "unavailable": missing}


def _pci(classes, missing):
    devices = _try(missing, "lspci", parsers.lspci)
    if devices is None:
        return None
    return [d for d in devices if any(c in d["class"] for c in classes)]


def get_gpu():
    missing = []
    gpus = _pci(("VGA", "3D controller", "Display"), missing)
    if gpus is None:  # no lspci: sysfs still tells us the vendor
        gpus = []
        for card in sorted(glob.glob("/sys/class/drm/card[0-9]")):
            vendor = read(card + "/device/vendor")
            if vendor:
                gpus.append({"vendor": PCI_VENDORS.get(vendor, vendor), "model": None})
    info = {"gpus": gpus}
    if any("NVIDIA" in g["vendor"] for g in gpus):
        info["nvidia"] = _try(missing, "nvidia", parsers.nvidia)
    return {**info, "unavailable": missing}


def get_network():
    missing = []
    devices = _pci(("Network controller", "Ethernet"), missing)
    interfaces = [os.path.basename(p) for p in sorted(glob.glob("/sys/class/net/*"))]
    return {"adapters": devices, "interfaces": [i for i in interfaces if i != "lo"], "unavailable": missing}


def get_battery():
    batteries = []
    for path in sorted(glob.glob("/sys/class/power_supply/BAT*")):
        full = read(path + "/energy_full") or read(path + "/charge_full")
        design = read(path + "/energy_full_design") or read(path + "/charge_full_design")
        health = None
        if full and design and full.isdigit() and design.isdigit() and int(design):
            health = round(100 * int(full) / int(design))
        batteries.append({"charge_percent": read(path + "/capacity"), "status": read(path + "/status"),
                          "health_percent": health, "cycle_count": read(path + "/cycle_count")})
    return {"batteries": batteries, "unavailable": [] if batteries else ["no battery found under /sys"]}


def get_system():
    dmi = "/sys/class/dmi/id/"
    os_release = dict(line.split("=", 1) for line in (read("/etc/os-release") or "").splitlines() if "=" in line)
    return {
        "vendor": read(dmi + "sys_vendor"), "model": read(dmi + "product_name"),
        "board": read(dmi + "board_name"), "bios_version": read(dmi + "bios_version"),
        "os": os_release.get("PRETTY_NAME", "").strip('"') or None,
        "kernel": read("/proc/sys/kernel/osrelease"), "unavailable": [],
    }


TOOLS = {
    "get_cpu": (get_cpu, "Processor model, cores, threads, max clock."),
    "get_memory": (get_memory, "RAM installed and free, slots, maximum supported, speed, type."),
    "get_storage": (get_storage, "Disks, whether NVMe/SATA/HDD, sizes, free space."),
    "get_gpu": (get_gpu, "Graphics cards and NVIDIA video memory."),
    "get_network": (get_network, "Wi-Fi and Ethernet adapters."),
    "get_battery": (get_battery, "Battery charge, health and cycle count."),
    "get_system": (get_system, "Laptop vendor and model, BIOS, distro, kernel."),
}
