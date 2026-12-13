"""Read-only Linux hardware inspection. Never accepts arbitrary command strings."""
import json
import platform
import shutil
import subprocess

TIMEOUT_SECONDS = 8

def _run_allowed(command_name: str):
    # Fixed command and argument lists only. shell=False prevents shell injection.
    commands = {
        "lscpu": ["lscpu", "--json"],
        "free": ["free", "-b"],
        "lsblk": ["lsblk", "-J", "-b", "-o", "NAME,SIZE,TYPE,MODEL,ROTA,TRAN,MOUNTPOINTS"],
        "lspci": ["lspci", "-mm"],
        "dmidecode": ["dmidecode", "--type", "memory"],
    }
    if command_name not in commands:
        return {"available": False, "error": "Command is not allow-listed."}
    executable = shutil.which(command_name)
    if not executable:
        return {"available": False, "error": f"{command_name} is not installed."}
    try:
        result = subprocess.run(
            [executable, *commands[command_name][1:]],
            capture_output=True, text=True, timeout=TIMEOUT_SECONDS,
            check=False, shell=False
        )
        if result.returncode != 0:
            detail = (result.stderr or result.stdout).strip()[:500]
            return {"available": False, "error": detail or f"{command_name} exited with code {result.returncode}."}
        return {"available": True, "stdout": result.stdout}
    except subprocess.TimeoutExpired:
        return {"available": False, "error": f"{command_name} timed out."}
    except OSError as exc:
        return {"available": False, "error": str(exc)}

def cpu_info():
    raw = _run_allowed("lscpu")
    if not raw["available"]:
        return raw
    try:
        entries = json.loads(raw["stdout"]).get("lscpu", [])
        values = {item.get("field", "").rstrip(":"): item.get("data", "") for item in entries}
        return {
            "available": True,
            "architecture": values.get("Architecture"),
            "model": values.get("Model name"),
            "logical_cpus": values.get("CPU(s)"),
            "threads_per_core": values.get("Thread(s) per core"),
            "cores_per_socket": values.get("Core(s) per socket"),
            "sockets": values.get("Socket(s)"),
            "virtualization": values.get("Virtualization"),
        }
    except (ValueError, TypeError):
        return {"available": False, "error": "Could not parse lscpu output."}

def memory_info():
    raw = _run_allowed("free")
    if not raw["available"]:
        return raw
    try:
        lines = raw["stdout"].splitlines()
        mem = next(line.split() for line in lines if line.lower().startswith("mem:"))
        swap = next((line.split() for line in lines if line.lower().startswith("swap:")), None)
        result = {
            "available": True,
            "total_bytes": int(mem[1]), "used_bytes": int(mem[2]),
            "free_bytes": int(mem[3]), "available_bytes": int(mem[6]) if len(mem) > 6 else None,
            "swap_total_bytes": int(swap[1]) if swap else None,
            "swap_used_bytes": int(swap[2]) if swap else None,
        }
        # Optional privileged detail: failure does not block basic RAM reporting.
        detail = _run_allowed("dmidecode")
        if detail["available"]:
            devices = []
            current = {}
            for line in detail["stdout"].splitlines():
                line = line.strip()
                if line.startswith("Memory Device"):
                    if current: devices.append(current)
                    current = {}
                elif line.startswith(("Size:", "Locator:", "Type:", "Speed:")):
                    key, _, value = line.partition(":")
                    current[key.lower()] = value.strip()
            if current: devices.append(current)
            result["memory_devices"] = [d for d in devices if d.get("size", "").lower() not in ("no module installed", "unknown")]
        else:
            result["memory_device_detail_note"] = "Slot details unavailable; dmidecode may require sudo."
        return result
    except (ValueError, StopIteration, IndexError):
        return {"available": False, "error": "Could not parse free output."}

def storage_info():
    raw = _run_allowed("lsblk")
    if not raw["available"]:
        return raw
    try:
        devices = json.loads(raw["stdout"]).get("blockdevices", [])
        def clean(device):
            return {
                "name": device.get("name"), "size_bytes": device.get("size"),
                "type": device.get("type"), "model": device.get("model"),
                "transport": device.get("tran"), "rotational": device.get("rota"),
                "mountpoints": device.get("mountpoints") or ([device["mountpoint"]] if device.get("mountpoint") else []),
                "children": [clean(child) for child in device.get("children", [])],
            }
        return {"available": True, "devices": [clean(d) for d in devices]}
    except (ValueError, TypeError):
        return {"available": False, "error": "Could not parse lsblk output."}

def gpu_info():
    raw = _run_allowed("lspci")
    if not raw["available"]:
        return raw
    lines = [line.strip() for line in raw["stdout"].splitlines()
             if any(term in line.lower() for term in ("vga", "3d controller", "display controller"))]
    return {"available": True, "gpus": lines, "note": "PCI device names only; driver and utilization are not measured."}

def system_info():
    return {
        "available": True,
        "os": platform.platform(),
        "kernel": platform.release(),
        "machine": platform.machine(),
        "python": platform.python_version(),
    }

def collect(topic: str):
    collectors = {
        "cpu": cpu_info, "memory": memory_info, "storage": storage_info,
        "gpu": gpu_info, "system": system_info,
    }
    fn = collectors.get(topic)
    if not fn:
        return {"available": False, "error": "Unknown hardware topic."}
    return fn()
