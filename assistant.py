import json
import os
from hardware import collect

SYSTEM_PROMPT = """You are a careful Linux laptop hardware assistant.
Answer only from inspection-tool results and conversation context. Never invent hardware
specifications. If a fact is unavailable, say so clearly. Explain technical terms simply.
Use tools to inspect hardware; do not ask the user to run arbitrary shell commands.
The tools are read-only and limited to CPU, memory, storage, GPU and system information.
Do not claim upgrade compatibility or maximum motherboard capacity unless the collected
data proves it. Basic RAM totals do not establish free slots or supported maximum RAM."""

TOOL_SCHEMAS = [
    {"type": "function", "function": {"name": "get_cpu_info", "description": "Inspect CPU model, architecture and core/thread counts.", "parameters": {"type": "object", "properties": {}, "additionalProperties": False}}},
    {"type": "function", "function": {"name": "get_memory_info", "description": "Inspect installed RAM and, when permitted, memory module and slot details.", "parameters": {"type": "object", "properties": {}, "additionalProperties": False}}},
    {"type": "function", "function": {"name": "get_storage_info", "description": "Inspect disks, sizes, models, transport and mount points.", "parameters": {"type": "object", "properties": {}, "additionalProperties": False}}},
    {"type": "function", "function": {"name": "get_gpu_info", "description": "Inspect detected display and graphics controllers.", "parameters": {"type": "object", "properties": {}, "additionalProperties": False}}},
    {"type": "function", "function": {"name": "get_system_info", "description": "Inspect Linux distribution/kernel and machine architecture.", "parameters": {"type": "object", "properties": {}, "additionalProperties": False}}},
]
TOOL_TO_TOPIC = {
    "get_cpu_info": "cpu", "get_memory_info": "memory",
    "get_storage_info": "storage", "get_gpu_info": "gpu", "get_system_info": "system"
}

def _format_bytes(value):
    if value is None: return "unknown"
    value = float(value)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB": return f"{value:.1f} {unit}"
        value /= 1024

class HardwareAssistant:
    def __init__(self):
        self.client = None
        if os.getenv("OPENAI_API_KEY"):
            try:
                from openai import OpenAI
                self.client = OpenAI()
            except Exception:
                self.client = None

    def _fallback(self, question):
        q = question.lower()
        topics = []
        if any(x in q for x in ("cpu", "processor", "core", "thread")): topics.append("cpu")
        if any(x in q for x in ("ram", "memory", "slot")): topics.append("memory")
        if any(x in q for x in ("ssd", "disk", "storage", "nvme", "drive")): topics.append("storage")
        if any(x in q for x in ("gpu", "graphics", "graphic", "display")): topics.append("gpu")
        if any(x in q for x in ("linux", "kernel", "operating system", "os", "system")): topics.append("system")
        if not topics: topics = ["cpu", "memory", "storage", "gpu", "system"]
        results = {topic: collect(topic) for topic in dict.fromkeys(topics)}
        return self._summarize(results)

    def _summarize(self, results):
        lines = []
        for topic, data in results.items():
            if not data.get("available"):
                lines.append(f"**{topic.upper()}:** I couldn't retrieve this information. {data.get('error', '')}")
                continue
            if topic == "cpu":
                lines.append(f"**CPU:** {data.get('model') or 'Model unavailable'}; {data.get('logical_cpus') or 'unknown'} logical CPUs; {data.get('architecture') or 'architecture unknown'}.")
            elif topic == "memory":
                lines.append(f"**RAM:** {_format_bytes(data.get('total_bytes'))} installed; {_format_bytes(data.get('available_bytes'))} available to Linux.")
                if data.get("memory_devices"):
                    lines.append("**Memory modules:** " + "; ".join(
                        f"{d.get('size','size unknown')} at {d.get('locator','slot unknown')}" for d in data["memory_devices"]))
                else:
                    lines.append(data.get("memory_device_detail_note", "Module/slot details were not reported."))
            elif topic == "storage":
                devices = data.get("devices", [])
                if not devices: lines.append("**Storage:** No block devices were reported.")
                for d in devices:
                    if d.get("type") == "disk":
                        transport = d.get("transport") or "transport not reported"
                        lines.append(f"**Disk {d.get('name')}:** {_format_bytes(d.get('size_bytes'))}; {d.get('model') or 'model unknown'}; transport: {transport}.")
            elif topic == "gpu":
                lines.append("**Graphics:** " + ("; ".join(data.get("gpus", [])) if data.get("gpus") else "No PCI graphics controller was identified."))
                lines.append(data.get("note", ""))
            elif topic == "system":
                lines.append(f"**System:** {data.get('os')}; kernel {data.get('kernel')}; machine {data.get('machine')}.")
        lines.append("\n*Note: Upgrade limits and compatibility cannot be confirmed from these basic readings alone.*")
        return "\n\n".join(x for x in lines if x)

    def answer(self, question, history):
        if not self.client:
            return self._fallback(question)
        messages = [{"role": "system", "content": SYSTEM_PROMPT}]
        # Keep only a small amount of conversational context.
        messages.extend(history[-6:])
        messages.append({"role": "user", "content": question})
        try:
            for _ in range(4):
                response = self.client.chat.completions.create(
                    model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
                    messages=messages, tools=TOOL_SCHEMAS, tool_choice="auto",
                    temperature=0.2
                )
                msg = response.choices[0].message
                if not msg.tool_calls:
                    return msg.content or "I couldn't produce an answer from the available hardware data."
                messages.append(msg)
                for call in msg.tool_calls:
                    topic = TOOL_TO_TOPIC.get(call.function.name)
                    # Tool arguments are deliberately ignored: collectors accept no user arguments.
                    result = collect(topic) if topic else {"available": False, "error": "Tool not allowed."}
                    messages.append({"role": "tool", "tool_call_id": call.id, "content": json.dumps(result)})
            return "I reached the tool-call limit. Please ask a more specific hardware question."
        except Exception as exc:
            # Do not expose secrets or stack traces to the browser.
            return "The AI service could not be reached. I used the safe local fallback instead.\n\n" + self._fallback(question)
