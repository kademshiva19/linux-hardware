# Linux Hardware Q&A Assistant

A local web chatbot that answers questions about the Linux laptop it is running on. It uses fixed, read-only inspection tools and can optionally use an LLM for tool selection and natural-language responses.

## Features

- Web chat UI (FastAPI + HTML/CSS/JavaScript)
- CPU, RAM, disk, GPU and OS inspection
- Structured parsing of `lscpu`, `free`, `lsblk`, and `lspci`
- Optional RAM-module detail through `dmidecode` (often requires elevated permission)
- Optional OpenAI tool calling; safe local fallback works without an API key
- No arbitrary shell execution; command names and arguments are hard-coded
- Follow-up context within a browser session

## Requirements

- Linux laptop or Linux VM (Ubuntu 22.04/24.04 recommended)
- Python 3.10+
- `lscpu`, `free`, `lsblk` (usually from `util-linux`/`procps`), and optionally `lspci` (`pciutils`)
- Internet only if you choose to use the optional hosted LLM

> On Windows 11, run this inside Ubuntu on WSL2. The results will describe the WSL/Linux environment and hardware visibility exposed to it; some laptop firmware details may not be available.

## Setup (Ubuntu / WSL2)

```bash
sudo apt update
sudo apt install -y python3 python3-venv pciutils
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --reload
```

Open `http://127.0.0.1:8000`.

## Optional LLM tool calling

Copy `.env.example` to `.env`, set `OPENAI_API_KEY`, and export the variables before starting the server:

```bash
export OPENAI_API_KEY="your-key"
export OPENAI_MODEL="gpt-4o-mini"
uvicorn app:app --reload
```

Without an API key, the application uses a deterministic local intent router and safe hardware collectors. The LLM is optional; hardware inspection itself remains local. When enabled, selected tool results are sent to the model provider to formulate the answer.

## Safety design

- Every collector calls a fixed allow-list of commands.
- `subprocess.run` uses an argument array and `shell=False`.
- The user cannot provide a command, executable, flags, or file path.
- Tool function arguments are ignored; each tool takes no user-controlled arguments.
- Calls have an 8-second timeout and bounded error output.
- `dmidecode` is optional and may require `sudo`; do not run the whole web server as root just to obtain it.
- The app does not perform writes, firmware changes, benchmarks, or upgrades.

## Architecture

```text
Browser chat
    |
    v
FastAPI /api/chat ---- session history
    |
    v
HardwareAssistant
    |-- optional LLM function/tool calling
    |-- local fallback intent router
    |
    v
Allow-listed collectors
    |-- lscpu  -> normalized CPU JSON
    |-- free   -> normalized memory JSON
    |-- lsblk  -> normalized storage JSON
    |-- lspci  -> graphics controller names
    |-- platform module -> OS/kernel details
    |
    v
Answer shown in browser
```

## API

`POST /api/chat`

Request:
```json
{"message":"How much RAM do I have?","session_id":null}
```

Response:
```json
{"session_id":"...","answer":"..."}
```

`GET /api/health` reports whether the optional LLM key is configured.

## Known limitations

- A reported disk transport of `nvme` is evidence of NVMe; if transport is missing, the app says it is unknown rather than guessing.
- `free` reports memory visible to Linux. In a VM/container/WSL, that may differ from physical installed RAM.
- `dmidecode` can provide module/slot details only when firmware exposes them and permissions allow it.
- Maximum supported RAM, free slots, upgrade compatibility, SSD form factor and motherboard constraints cannot reliably be inferred from these basic commands.
- GPU detection lists PCI display controllers; it does not measure performance, driver status or VRAM.
- The demo keeps session history in server memory; it is lost when the server restarts and is not a production authentication/session store.

## Interview explanation (short)

"I built a local hardware assistant with a chat UI and a FastAPI backend. The assistant does not let an LLM execute shell commands. Instead, it exposes a small set of named read-only tools. Each tool maps to a fixed collector that runs an allow-listed Linux command with `shell=False` and a timeout. The output is parsed into structured data before the model sees it. This reduces command-injection risk and hallucinations. If the LLM key is unavailable, a local intent router still provides basic answers."

## Suggested demo questions

1. How much RAM is installed?
2. What CPU model and how many logical CPUs do I have?
3. List my disks and tell me whether transport identifies NVMe.
4. What graphics controllers are detected?
5. What Linux kernel am I running?
6. Can I upgrade to 64 GB RAM? (Expected safe answer: the collected data may not establish the motherboard maximum; do not guess.)
