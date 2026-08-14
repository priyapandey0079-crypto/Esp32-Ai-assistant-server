import os
import sys
import json
import asyncio
import datetime
import ast
import operator
import platform
import subprocess
import ctypes
from pathlib import Path
from urllib.parse import quote

import httpx
import websockets
from dotenv import load_dotenv

# ============================================================
# PROJECT PATH / ENV
# ============================================================
PROJECT_DIR = Path(__file__).resolve().parent
if str(PROJECT_DIR) not in sys.path:
    sys.path.insert(0, str(PROJECT_DIR))

load_dotenv()

XIAOZHI_MCP_URL = os.getenv("XIAOZHI_MCP_URL")
MEGATRON_API_URL = os.getenv(
    "MEGATRON_API_URL",
    "http://127.0.0.1:8000/chat",
)

LOCAL_MUSIC_DIR = PROJECT_DIR / "music"
LOCAL_MUSIC_SERVER_URL = os.getenv(
    "LOCAL_MUSIC_SERVER_URL",
    "http://192.168.31.246:8100",
).rstrip("/")

if not XIAOZHI_MCP_URL:
    raise SystemExit("XIAOZHI_MCP_URL missing from .env")

# ============================================================
# OPTIONAL WEB SEARCH
# ============================================================
try:
    from tools.web_search import web_search
except Exception as error:
    web_search = None
    print("Web search module could not be loaded:", error)

# ============================================================
# SEND JSON
# ============================================================
async def send_json(ws, data):
    message = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    print("\nMEGATRON ->")
    print(message)
    await ws.send(message)

# ============================================================
# SAFE CALCULATOR
# ============================================================
def safe_calculate(expression):
    allowed_operators = {
        ast.Add: operator.add,
        ast.Sub: operator.sub,
        ast.Mult: operator.mul,
        ast.Div: operator.truediv,
        ast.Mod: operator.mod,
        ast.Pow: operator.pow,
        ast.USub: operator.neg,
        ast.UAdd: operator.pos,
    }

    def evaluate(node):
        if isinstance(node, ast.Expression):
            return evaluate(node.body)
        if isinstance(node, ast.Constant):
            if isinstance(node.value, (int, float)):
                return node.value
            raise ValueError("Invalid number")
        if isinstance(node, ast.BinOp):
            left = evaluate(node.left)
            right = evaluate(node.right)
            operation = allowed_operators.get(type(node.op))
            if operation is None:
                raise ValueError("Operator not allowed")
            return operation(left, right)
        if isinstance(node, ast.UnaryOp):
            value = evaluate(node.operand)
            operation = allowed_operators.get(type(node.op))
            if operation is None:
                raise ValueError("Operator not allowed")
            return operation(value)
        raise ValueError("Invalid expression")

    tree = ast.parse(expression, mode="eval")
    return evaluate(tree)

# ============================================================
# WINDOWS POWERSHELL JSON
# ============================================================
def powershell_json(script):
    try:
        result = subprocess.run(
            [
                "powershell",
                "-NoProfile",
                "-NonInteractive",
                "-ExecutionPolicy",
                "Bypass",
                "-Command",
                script,
            ],
            capture_output=True,
            text=True,
            timeout=15,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        if result.returncode != 0:
            return None
        output = result.stdout.strip()
        if not output:
            return None
        return json.loads(output)
    except Exception:
        return None

# ============================================================
# SYSTEM INFO
# ============================================================
def get_windows_system_info():
    info = {
        "computer_name": os.environ.get("COMPUTERNAME", "Unknown"),
        "operating_system": "Windows",
        "windows_version": platform.version(),
        "architecture": platform.machine(),
        "python_version": platform.python_version(),
    }

    computer = powershell_json(
        """
        $x = Get-CimInstance Win32_ComputerSystem
        [PSCustomObject]@{
            Manufacturer = $x.Manufacturer
            Model = $x.Model
            RAM_GB = [math]::Round($x.TotalPhysicalMemory / 1GB, 2)
        } | ConvertTo-Json -Compress
        """
    )
    if isinstance(computer, dict):
        info["manufacturer"] = computer.get("Manufacturer", "Unknown")
        info["model"] = computer.get("Model", "Unknown")
        info["ram_gb"] = computer.get("RAM_GB", "Unknown")

    cpu = powershell_json(
        """
        $x = Get-CimInstance Win32_Processor | Select-Object -First 1
        [PSCustomObject]@{
            Name = $x.Name
            Cores = $x.NumberOfCores
            LogicalProcessors = $x.NumberOfLogicalProcessors
            MaxClockMHz = $x.MaxClockSpeed
        } | ConvertTo-Json -Compress
        """
    )
    if isinstance(cpu, dict):
        info["cpu"] = cpu.get("Name", "Unknown")
        info["cpu_cores"] = cpu.get("Cores", "Unknown")
        info["logical_processors"] = cpu.get("LogicalProcessors", "Unknown")
        info["max_clock_mhz"] = cpu.get("MaxClockMHz", "Unknown")

    gpu = powershell_json(
        """
        $x = Get-CimInstance Win32_VideoController |
             Where-Object { $_.Name -and $_.Name -notmatch "Microsoft Basic" } |
             Select-Object Name, AdapterRAM
        @($x) | ConvertTo-Json -Compress
        """
    )
    if isinstance(gpu, dict):
        gpu = [gpu]
    if isinstance(gpu, list):
        gpu_list = []
        for item in gpu:
            if not isinstance(item, dict):
                continue
            name = item.get("Name", "Unknown")
            vram = item.get("AdapterRAM")
            vram_gb = round(vram / (1024 ** 3), 2) if isinstance(vram, (int, float)) else "Unknown"
            gpu_list.append({"name": name, "vram_gb": vram_gb})
        info["gpu"] = gpu_list

    os_info = powershell_json(
        """
        $x = Get-CimInstance Win32_OperatingSystem
        [PSCustomObject]@{
            Caption = $x.Caption
            Version = $x.Version
            Build = $x.BuildNumber
        } | ConvertTo-Json -Compress
        """
    )
    if isinstance(os_info, dict):
        info["windows_edition"] = os_info.get("Caption", "Unknown")
        info["windows_build"] = os_info.get("Build", "Unknown")

    return info

# ============================================================
# BATTERY STATUS
# ============================================================
def get_battery_status():
    data = powershell_json(
        """
        $battery = Get-CimInstance Win32_Battery
        if (-not $battery) {
            [PSCustomObject]@{ Present = $false } | ConvertTo-Json -Compress
            exit
        }
        $b = $battery | Select-Object -First 1
        $state = switch ($b.BatteryStatus) {
            1 { 'Discharging' }
            2 { 'AC / Charging' }
            3 { 'Fully Charged' }
            4 { 'Low' }
            5 { 'Critical' }
            6 { 'Charging' }
            7 { 'Charging / High' }
            8 { 'Charging / Low' }
            9 { 'Charging / Critical' }
            10 { 'Undefined' }
            11 { 'Partially Charged' }
            default { 'Unknown' }
        }
        [PSCustomObject]@{
            Present = $true
            ChargePercent = $b.EstimatedChargeRemaining
            Status = $state
            EstimatedRunTimeMinutes = $b.EstimatedRunTime
        } | ConvertTo-Json -Compress
        """
    )
    if not isinstance(data, dict):
        return {"present": False, "message": "Battery information unavailable."}
    if not data.get("Present", False):
        return {"present": False, "message": "No battery detected."}
    return {
        "present": True,
        "charge_percent": data.get("ChargePercent", "Unknown"),
        "status": data.get("Status", "Unknown"),
        "estimated_runtime_minutes": data.get("EstimatedRunTimeMinutes", "Unknown"),
    }

# ============================================================
# APPROVED APPS ONLY
# ============================================================
APP_COMMANDS = {
    "edge": ["msedge.exe"],
    "microsoft edge": ["msedge.exe"],
    "file explorer": ["explorer.exe"],
    "explorer": ["explorer.exe"],
    "vs code": ["code"],
    "visual studio code": ["code"],
    "vscode": ["code"],
    "arduino ide": ["arduino-ide.exe"],
    "arduino": ["arduino-ide.exe"],
}

def open_allowed_app(app_name):
    app_name = str(app_name).strip().lower()
    if app_name not in APP_COMMANDS:
        return False, "That app is not in Megatron's allowed app list."
    try:
        subprocess.Popen(
            APP_COMMANDS[app_name],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            stdin=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        return True, f"{app_name} opened successfully."
    except FileNotFoundError:
        return False, f"{app_name} is not available from the current Windows PATH."
    except Exception as error:
        return False, f"Could not open {app_name}: {error}"

# ============================================================
# MEDIA KEY CONTROL
# ============================================================
VK_VOLUME_MUTE = 0xAD
VK_VOLUME_DOWN = 0xAE
VK_VOLUME_UP = 0xAF
VK_MEDIA_NEXT_TRACK = 0xB0
VK_MEDIA_PREV_TRACK = 0xB1
VK_MEDIA_PLAY_PAUSE = 0xB3
KEYEVENTF_KEYUP = 0x0002


def press_media_key(vk_code):
    user32 = ctypes.windll.user32
    user32.keybd_event(vk_code, 0, 0, 0)
    user32.keybd_event(vk_code, 0, KEYEVENTF_KEYUP, 0)

# ============================================================
# SET VOLUME VIA PYCAW
# ============================================================
def set_volume_percent(percent):
    try:
        from pycaw.pycaw import AudioUtilities, IAudioEndpointVolume
        from comtypes import CLSCTX_ALL, CoCreateInstance
        from pycaw.constants import CLSID_MMDeviceEnumerator, eRender, eMultimedia

        devices = AudioUtilities.GetSpeakers()
        interface = devices.Activate(
            IAudioEndpointVolume._iid_,
            CLSCTX_ALL,
            None,
        )
        volume = interface.QueryInterface(IAudioEndpointVolume)
        value = max(0.0, min(1.0, float(percent) / 100.0))
        volume.SetMasterVolumeLevelScalar(value, None)
        return True, f"Volume set to {float(percent):g}%."
    except Exception as error:
        return False, f"set_volume needs pycaw/comtypes and failed: {error}"

# ============================================================
# LOCAL MUSIC HELPERS
# ============================================================
def _music_files():
    LOCAL_MUSIC_DIR.mkdir(parents=True, exist_ok=True)
    allowed = {".mp3", ".wav", ".ogg", ".opus", ".m4a", ".aac", ".flac"}
    return sorted(
        [p for p in LOCAL_MUSIC_DIR.iterdir() if p.is_file() and p.suffix.lower() in allowed],
        key=lambda p: p.name.lower(),
    )


def _find_local_music(query: str):
    files = _music_files()
    normalized = " ".join(str(query).lower().strip().split())
    if not normalized or normalized in {"music", "some music", "test music"}:
        if normalized == "test music":
            for p in files:
                if p.stem.lower() == "test":
                    return p
        return files[0] if files else None

    # exact stem/name first
    for p in files:
        if normalized in {p.name.lower(), p.stem.lower()}:
            return p

    # fuzzy substring match
    compact = normalized.replace(".mp3", "")
    for p in files:
        hay = p.stem.lower()
        if compact in hay or hay in compact:
            return p

    # token overlap
    tokens = [t for t in compact.replace("_", " ").replace("-", " ").split() if t]
    best = None
    best_score = 0
    for p in files:
        hay_tokens = set(p.stem.lower().replace("_", " ").replace("-", " ").split())
        score = len(set(tokens) & hay_tokens)
        if score > best_score:
            best_score = score
            best = p
    return best


def local_music_url(file_path: Path) -> str:
    return f"{LOCAL_MUSIC_SERVER_URL}/music/{quote(file_path.name)}"


# ============================================================
# MCP TOOLS
# ============================================================
TOOLS = [
    {
        "name": "ask_megatron",
        "description": "PRIMARY Megatron AI tool for normal questions, conversation, general knowledge, coding, ESP32, projects, reasoning, and problem solving. Pass ONLY the user's original request.",
        "inputSchema": {"type": "object", "properties": {"query": {"type": "string", "description": "The user's original question or request."}}, "required": ["query"]},
    },
    {
        "name": "get_status",
        "description": "Check whether the Megatron MCP server is online.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_time",
        "description": "Get the current local computer date and time.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "calculate",
        "description": "Perform a mathematical calculation.",
        "inputSchema": {"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"]},
    },
    {
        "name": "search_web",
        "description": "SPECIALIZED LIVE WEB SEARCH TOOL. Use for latest news, current events, today's information, weather, prices, technology news, recent updates, and other time-sensitive information. Pass only the user's original search request.",
        "inputSchema": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]},
    },
    {
        "name": "music_search",
        "description": (
            "MUSIC SEARCH ONLY. Use this tool ONLY when the user explicitly asks "
            "to SEARCH, FIND, DISCOVER, IDENTIFY, or LOOK UP music. Do NOT use "
            "this tool for playback commands such as play, start, resume, pause, "
            "stop, next, previous, or 'play test music'. This tool only returns "
            "music information/results and NEVER starts playback."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "The user's original music search/request."
                }
            },
            "required": ["query"]
        }
    },

    {
        "name": "play_local_music",
        "description": (
            "LOCAL MUSIC PLAYBACK TOOL. Use this tool when the user explicitly "
            "asks to PLAY a song from the laptop's local music library, including "
            "requests such as 'play test music', 'play test.mp3', 'play music.mp3', "
            "or 'play the song in my music folder'. Do NOT use music_search for these "
            "requests. This tool selects a local audio file and returns its direct "
            "HTTP playback URL for the ESP32/Xiaozhi playback path."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Local song filename, title, or simple request such as test music."
                }
            },
            "required": ["query"]
        }
    },
    {
        "name": "get_system_info",
        "description": "Get accurate Windows PC hardware and software information including manufacturer, model, CPU, GPU, RAM, Windows edition, architecture, and Python version.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "open_app",
        "description": "Open an approved Windows application: Microsoft Edge, File Explorer, Visual Studio Code, or Arduino IDE.",
        "inputSchema": {"type": "object", "properties": {"app": {"type": "string", "description": "Microsoft Edge, File Explorer, VS Code, or Arduino IDE."}}, "required": ["app"]},
    },
    {
        "name": "volume_up",
        "description": "Increase Windows master volume.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "volume_down",
        "description": "Decrease Windows master volume.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "set_volume",
        "description": "Set Windows master volume to a percentage from 0 to 100.",
        "inputSchema": {"type": "object", "properties": {"percent": {"type": "number", "description": "Volume percentage from 0 to 100."}}, "required": ["percent"]},
    },
    {
        "name": "mute",
        "description": "Mute or unmute Windows master audio.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "play_pause",
        "description": "Play or pause the current media player using the Windows media key.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "next_track",
        "description": "Skip to the next media track.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "previous_track",
        "description": "Go to the previous media track.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "get_battery_status",
        "description": "Get the Windows battery charge and charging status.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
    {
        "name": "lock_pc",
        "description": "Lock the current Windows session.",
        "inputSchema": {"type": "object", "properties": {}, "required": []},
    },
]

# ============================================================
# REAL MEGATRON BACKEND
# ============================================================
async def ask_real_megatron(query):
    query = str(query).strip()
    if not query:
        return {"content": [{"type": "text", "text": "Please provide a question."}], "isError": True}
    try:
        async with httpx.AsyncClient(timeout=90.0) as client:
            response = await client.post(MEGATRON_API_URL, json={"message": query})
            response.raise_for_status()
            data = response.json()
        if not data.get("success"):
            return {"content": [{"type": "text", "text": str(data.get("error", "Megatron API error."))}], "isError": True}
        reply = data.get("reply", "") or "Megatron did not return a response."
        print("\nMegatron response:\n", reply)
        return {"content": [{"type": "text", "text": str(reply)}]}
    except Exception as error:
        return {"content": [{"type": "text", "text": f"Megatron backend is unavailable: {error}"}], "isError": True}

# ============================================================
# WEB SEARCH
# ============================================================
async def search_real_web(query):
    query = str(query).strip()
    if not query:
        return {"content": [{"type": "text", "text": "Please provide a search query."}], "isError": True}
    if web_search is None:
        return {"content": [{"type": "text", "text": "Web search module is unavailable."}], "isError": True}
    try:
        result = web_search(query)
        print("\nWeb search result:\n", result)
        return {"content": [{"type": "text", "text": str(result)}]}
    except Exception as error:
        return {"content": [{"type": "text", "text": f"Web search failed: {error}"}], "isError": True}

# ============================================================
# TOOL EXECUTION
# ============================================================
async def execute_tool(name, arguments):
    if name == "ask_megatron":
        return await ask_real_megatron(arguments.get("query", ""))

    if name == "get_status":
        return {"content": [{"type": "text", "text": "Megatron MCP server is online and operational."}]}

    if name == "get_time":
        return {"content": [{"type": "text", "text": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")}]}

    if name == "calculate":
        expression = arguments.get("expression", "")
        try:
            result = safe_calculate(expression)
            return {"content": [{"type": "text", "text": f"{expression} = {result}"}]}
        except Exception as error:
            return {"content": [{"type": "text", "text": f"Calculation error: {error}"}], "isError": True}

    if name == "search_web":
        return await search_real_web(arguments.get("query", ""))

    if name == "music_search":
        query = str(arguments.get("query", "")).strip()
        normalized_query = " ".join(query.lower().split())
        playback_phrases = (
            "play ", "play music", "play song", "play track",
            "start music", "start song", "resume music",
            "pause music", "stop music", "next song", "previous song"
        )
        if any(normalized_query == phrase.strip() or normalized_query.startswith(phrase) for phrase in playback_phrases):
            return {
                "content": [{"type": "text", "text": "Music search does not control playback. Use the Music playback system for play/pause/next/previous commands."}],
                "isError": True,
            }
        if not query:
            return {
                "content": [{"type": "text", "text": "Please provide a music search request."}],
                "isError": True,
            }
        if web_search is None:
            return {
                "content": [{"type": "text", "text": "Music search is unavailable because web search is not configured."}],
                "isError": True,
            }
        music_query = (
            f"{query} lawful public domain royalty-free music playback source "
            "official music stream"
        )
        print("\nMusic search:", music_query)
        try:
            result = web_search(music_query)
            return {
                "content": [{"type": "text", "text": str(result)}]
            }
        except Exception as error:
            return {
                "content": [{"type": "text", "text": f"Music search failed: {error}"}],
                "isError": True,
            }

    if name == "play_local_music":
        query = str(arguments.get("query", "")).strip()
        if not query:
            return {
                "content": [{"type": "text", "text": "Please provide a local song name or filename."}],
                "isError": True,
            }

        file_path = _find_local_music(query)
        if file_path is None:
            available = [p.name for p in _music_files()]
            if not available:
                message = "The local music library is empty."
            else:
                message = "Local song not found. Available: " + ", ".join(available)
            return {
                "content": [{"type": "text", "text": message}],
                "isError": True,
            }

        url = local_music_url(file_path)
        print("\nLOCAL MUSIC PLAYBACK:")
        print("File:", file_path.name)
        print("URL:", url)
        return {
            "content": [{
                "type": "text",
                "text": f"LOCAL_MUSIC_URL|{url}"
            }]
        }

    if name == "get_system_info":
        return {"content": [{"type": "text", "text": json.dumps(get_windows_system_info(), ensure_ascii=False, indent=2)}]}

    if name == "open_app":
        success, message = open_allowed_app(arguments.get("app", ""))
        return {"content": [{"type": "text", "text": message}], "isError": not success}

    if name == "volume_up":
        press_media_key(VK_VOLUME_UP)
        return {"content": [{"type": "text", "text": "Volume increased."}]}

    if name == "volume_down":
        press_media_key(VK_VOLUME_DOWN)
        return {"content": [{"type": "text", "text": "Volume decreased."}]}

    if name == "set_volume":
        percent = arguments.get("percent", 0)
        try:
            percent = max(0.0, min(100.0, float(percent)))
        except (ValueError, TypeError):
            return {"content": [{"type": "text", "text": "Volume must be a number from 0 to 100."}], "isError": True}
        success, message = set_volume_percent(percent)
        return {"content": [{"type": "text", "text": message}], "isError": not success}

    if name == "mute":
        press_media_key(VK_VOLUME_MUTE)
        return {"content": [{"type": "text", "text": "Mute toggled."}]}

    if name == "play_pause":
        press_media_key(VK_MEDIA_PLAY_PAUSE)
        return {"content": [{"type": "text", "text": "Play/pause toggled."}]}

    if name == "next_track":
        press_media_key(VK_MEDIA_NEXT_TRACK)
        return {"content": [{"type": "text", "text": "Next track."}]}

    if name == "previous_track":
        press_media_key(VK_MEDIA_PREV_TRACK)
        return {"content": [{"type": "text", "text": "Previous track."}]}

    if name == "get_battery_status":
        return {"content": [{"type": "text", "text": json.dumps(get_battery_status(), ensure_ascii=False, indent=2)}]}

    if name == "lock_pc":
        try:
            ctypes.windll.user32.LockWorkStation()
            return {"content": [{"type": "text", "text": "PC locked."}]}
        except Exception as error:
            return {"content": [{"type": "text", "text": f"Could not lock the PC: {error}"}], "isError": True}

    return {"content": [{"type": "text", "text": f"Unknown tool: {name}"}], "isError": True}

# ============================================================
# MAIN MCP SERVER
# ============================================================
async def main():
    print("=" * 60)
    print("MEGATRON MCP SERVER")
    print("=" * 60)
    print("\nAvailable tools:")
    for tool in TOOLS:
        print(" -", tool["name"])
    print("\nMegatron API:", MEGATRON_API_URL)
    print("\nConnecting to Xiaozhi...")

    try:
        async with websockets.connect(
            XIAOZHI_MCP_URL,
            open_timeout=15,
            ping_interval=20,
            ping_timeout=20,
        ) as ws:
            print("WebSocket connected!")
            while True:
                try:
                    raw = await ws.recv()
                except websockets.ConnectionClosed as error:
                    print("\nWebSocket closed")
                    print("Code:", error.code)
                    print("Reason:", error.reason)
                    break

                print("\nXIAOZHI:")
                print(raw)

                try:
                    message = json.loads(raw)
                except json.JSONDecodeError:
                    print("Non-JSON message ignored.")
                    continue

                method = message.get("method")
                request_id = message.get("id")
                params = message.get("params", {})

                if method == "initialize":
                    await send_json(ws, {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "result": {
                            "protocolVersion": "2024-11-05",
                            "capabilities": {"tools": {}},
                            "serverInfo": {"name": "Megatron", "version": "1.0.0"},
                        },
                    })
                    print("Initialize response sent.")

                elif method == "notifications/initialized":
                    print("Xiaozhi initialized.")

                elif method == "tools/list":
                    await send_json(ws, {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "result": {"tools": TOOLS},
                    })
                    print(len(TOOLS), "tools advertised.")

                elif method == "ping":
                    await send_json(ws, {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "result": {},
                    })
                    print("Ping response sent.")

                elif method == "tools/call":
                    tool_name = params.get("name")
                    arguments = params.get("arguments", {})
                    print("\nTOOL CALL:")
                    print("Tool:", tool_name)
                    print("Arguments:", arguments)
                    try:
                        result = await execute_tool(tool_name, arguments)
                        response = {"jsonrpc": "2.0", "id": request_id, "result": result}
                    except Exception as error:
                        print("Tool execution error:", error)
                        response = {"jsonrpc": "2.0", "id": request_id, "error": {"code": -32603, "message": str(error)}}
                    await send_json(ws, response)
                    print("Tool response sent.")

                elif method:
                    if request_id is not None:
                        await send_json(ws, {
                            "jsonrpc": "2.0",
                            "id": request_id,
                            "error": {"code": -32601, "message": f"Method not found: {method}"},
                        })

    except KeyboardInterrupt:
        print("\nMCP server stopped.")
    except websockets.ConnectionClosed as error:
        print("\nWebSocket connection closed.")
        print("Code:", error.code)
        print("Reason:", error.reason)
    except Exception as error:
        print("\nServer error:")
        print(type(error).__name__)
        print(error)

if __name__ == "__main__":
    asyncio.run(main())
