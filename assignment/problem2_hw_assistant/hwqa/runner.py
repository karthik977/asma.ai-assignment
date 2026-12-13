"""The only module that starts processes.

Every command is a fixed tuple. Nothing typed by the user or produced by the model is
ever placed in it, and no shell is involved.
"""
import os
import shutil
import subprocess

COMMANDS = {
    "lscpu": ("lscpu",),
    "lsblk": ("lsblk", "-J", "-b", "-o", "NAME,SIZE,TYPE,MODEL,ROTA,TRAN"),
    "lspci": ("lspci", "-mm"),
    "nvidia": ("nvidia-smi", "--query-gpu=name,memory.total,driver_version", "--format=csv,noheader,nounits"),
    "dmi_memory": ("dmidecode", "-t", "memory"),
}
NEEDS_ROOT = {"dmi_memory"}
TRUSTED_PATH = "/usr/sbin:/usr/bin:/sbin:/bin"  # ignore whatever is in the user's PATH


class Unavailable(Exception):
    pass


def run(key):
    name, *args = COMMANDS[key]  # KeyError for anything not listed
    binary = shutil.which(name, path=TRUSTED_PATH)
    if not binary:
        raise Unavailable(f"{name} is not installed")
    argv = [binary, *args]
    if key in NEEDS_ROOT and os.geteuid() != 0:
        sudo = shutil.which("sudo", path=TRUSTED_PATH)
        if not sudo:
            raise Unavailable(f"{name} needs root and sudo is not available")
        argv = [sudo, "-n", *argv]  # -n: fail instead of prompting for a password
    try:
        result = subprocess.run(argv, capture_output=True, text=True, timeout=8,
                                env={"LC_ALL": "C", "PATH": TRUSTED_PATH})
    except (subprocess.TimeoutExpired, OSError) as exc:
        raise Unavailable(f"{name} failed: {exc}") from exc
    if result.returncode != 0:
        hint = " (needs root, see README)" if key in NEEDS_ROOT else ""
        raise Unavailable(f"{name} returned an error{hint}")
    return result.stdout
