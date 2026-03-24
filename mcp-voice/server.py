#!/usr/bin/env python3
"""
MCP Voice Server — speak, listen, converse with the user via voice.

Tools:
  speak          — text-to-speech (system native or piper-tts)
  listen         — speech-to-text via microphone (faster-whisper)
  converse       — speak then listen in one call
  voice_status   — check mic, TTS engine, STT model availability

Usage:
  python3 mcp-voice/server.py

Configure in .mcp.json:
  {"mcpServers": {"voice": {"command": "python3", "args": ["mcp-voice/server.py"]}}}
"""

import json
import sys
import subprocess
import shutil
from pathlib import Path

SAMPLE_RATE = 16000


# ── TTS Engines ──────────────────────────────────────────────────────────────

class SystemTTSEngine:
    """Cross-platform TTS using OS built-in speech."""

    @property
    def name(self):
        if sys.platform == "darwin":
            return "macOS say"
        elif sys.platform == "win32":
            return "Windows SAPI5"
        else:
            return "espeak"

    def available(self):
        if sys.platform == "darwin":
            return shutil.which("say") is not None
        elif sys.platform == "win32":
            return True  # SAPI5 always available on Windows
        else:
            return shutil.which("espeak") is not None

    def speak(self, text):
        # Limit text length to prevent abuse
        text = text[:10000]
        if sys.platform == "darwin":
            subprocess.run(["say", "--", text], check=True, timeout=60)
        elif sys.platform == "win32":
            # Sanitize for PowerShell: remove control chars and injection vectors
            import re
            sanitized = re.sub(r'[\r\n`$\{\}\[\]();|&<>#"^%]', '', text)
            sanitized = sanitized.replace("'", "''")
            subprocess.run([
                "powershell", "-Command",
                f"Add-Type -AssemblyName System.Speech;"
                f"(New-Object System.Speech.Synthesis.SpeechSynthesizer)"
                f".Speak('{sanitized}')"
            ], check=True, timeout=60)
        else:
            subprocess.run(["espeak", "--", text], check=True, timeout=60)


class PiperTTSEngine:
    """Neural TTS via piper-tts (optional, better quality)."""

    def __init__(self):
        self._voice = None

    @property
    def name(self):
        return "piper-tts"

    def available(self):
        try:
            import piper  # noqa: F401
            return True
        except ImportError:
            return False

    def _load(self):
        if self._voice is None:
            from piper.voice import PiperVoice
            # Auto-download default English voice
            model_dir = Path(__file__).parent / "models"
            model_dir.mkdir(exist_ok=True)
            model_path = model_dir / "en_US-lessac-medium.onnx"
            if not model_path.exists():
                sys.stderr.write("  Downloading piper voice model...\n")
                sys.stderr.flush()
                subprocess.run([
                    sys.executable, "-m", "piper", "--download-dir", str(model_dir),
                    "--model", "en_US-lessac-medium", "--download"
                ], check=True, capture_output=True)
            self._voice = PiperVoice.load(str(model_path))

    def speak(self, text):
        import wave
        import tempfile

        self._load()
        with tempfile.NamedTemporaryFile(suffix=".wav", delete=False) as f:
            tmp_path = f.name
            with wave.open(f, "wb") as wav:
                wav.setnchannels(1)
                wav.setsampwidth(2)
                wav.setframerate(22050)
                for audio_bytes in self._voice.synthesize_stream_raw(text):
                    wav.writeframes(audio_bytes)

        try:
            import sounddevice as sd
            import numpy as np
            import wave as wave_mod
            with wave_mod.open(tmp_path, "rb") as wf:
                frames = wf.readframes(wf.getnframes())
                audio = np.frombuffer(frames, dtype=np.int16).astype(np.float32) / 32768.0
                sd.play(audio, samplerate=22050)
                sd.wait()
        finally:
            Path(tmp_path).unlink(missing_ok=True)


def get_tts_engine():
    """Auto-detect best available TTS engine."""
    piper = PiperTTSEngine()
    if piper.available():
        return piper
    return SystemTTSEngine()


# ── STT Engine ───────────────────────────────────────────────────────────────

class STTEngine:
    """Speech-to-text via faster-whisper (lazy loaded)."""

    def __init__(self):
        self._model = None

    def available(self):
        try:
            import faster_whisper  # noqa: F401
            return True
        except ImportError:
            return False

    def _load(self):
        if self._model is None:
            sys.stderr.write("  Loading Whisper model (first time may download ~150MB)...\n")
            sys.stderr.flush()
            from faster_whisper import WhisperModel
            self._model = WhisperModel("base", device="cpu", compute_type="int8")
            sys.stderr.write("  Whisper model ready.\n")
            sys.stderr.flush()

    def transcribe(self, audio_np):
        self._load()
        segments, _ = self._model.transcribe(audio_np, beam_size=5)
        return " ".join(s.text for s in segments).strip()


# ── Audio Recording ──────────────────────────────────────────────────────────

def mic_available():
    """Check if a microphone is accessible."""
    try:
        import sounddevice as sd
        devices = sd.query_devices()
        default_in = sd.default.device[0]
        return default_in is not None and default_in >= 0
    except Exception:
        return False


def record_until_silence(timeout=10, silence_sec=2.0, threshold=0.01):
    """Record audio from mic until silence detected or timeout."""
    import sounddevice as sd
    import numpy as np

    chunks = []
    silent_count = 0
    chunk_ms = 500
    samples_per_chunk = int(SAMPLE_RATE * chunk_ms / 1000)
    max_chunks = int(timeout * 1000 / chunk_ms)
    silence_needed = int(silence_sec * 1000 / chunk_ms)

    sys.stderr.write("  Listening... (speak now)\n")
    sys.stderr.flush()

    for _ in range(max_chunks):
        chunk = sd.rec(samples_per_chunk, samplerate=SAMPLE_RATE,
                       channels=1, dtype="float32")
        sd.wait()
        chunks.append(chunk)

        if np.abs(chunk).mean() < threshold:
            silent_count += 1
            if silent_count >= silence_needed and len(chunks) > silence_needed:
                break
        else:
            silent_count = 0

    sys.stderr.write("  Done listening.\n")
    sys.stderr.flush()

    return np.concatenate(chunks).flatten()


# ── Tool Implementations ─────────────────────────────────────────────────────

tts_engine = None
stt_engine = None


def _get_tts():
    global tts_engine
    if tts_engine is None:
        tts_engine = get_tts_engine()
    return tts_engine


def _get_stt():
    global stt_engine
    if stt_engine is None:
        stt_engine = STTEngine()
    return stt_engine


def tool_speak(text: str) -> str:
    if not isinstance(text, str) or not text.strip():
        return json.dumps({"error": "text must be a non-empty string"})
    engine = _get_tts()
    if not engine.available():
        return json.dumps({"error": f"TTS engine '{engine.name}' not available"})
    try:
        engine.speak(text)
        return json.dumps({"status": "done", "engine": engine.name, "text": text})
    except Exception as e:
        return json.dumps({"error": f"TTS failed: {e}"})


def tool_listen(timeout_seconds: int = 10) -> str:
    engine = _get_stt()
    if not engine.available():
        return json.dumps({"error": "faster-whisper not installed. Run: pip install faster-whisper"})
    if not mic_available():
        return json.dumps({"error": "No microphone detected"})
    try:
        audio = record_until_silence(timeout=timeout_seconds)
        text = engine.transcribe(audio)
        if not text:
            return json.dumps({"text": "", "note": "No speech detected"})
        return json.dumps({"text": text})
    except Exception as e:
        return json.dumps({"error": f"Listen failed: {e}"})


def tool_converse(message: str, timeout_seconds: int = 10) -> str:
    # Speak first
    speak_result = json.loads(tool_speak(message))
    if "error" in speak_result:
        return json.dumps({"error": f"Speak failed: {speak_result['error']}"})

    # Then listen
    listen_result = json.loads(tool_listen(timeout_seconds))
    if "error" in listen_result:
        return json.dumps({
            "spoke": message,
            "error": f"Listen failed: {listen_result['error']}"
        })

    return json.dumps({
        "spoke": message,
        "heard": listen_result.get("text", ""),
        "note": listen_result.get("note", "")
    })


def tool_voice_status() -> str:
    tts = _get_tts()
    stt = _get_stt()

    # Check sounddevice
    sd_available = False
    try:
        import sounddevice  # noqa: F401
        sd_available = True
    except ImportError:
        pass

    return json.dumps({
        "mic_available": mic_available(),
        "audio_library": "sounddevice" if sd_available else "not installed",
        "tts_engine": tts.name,
        "tts_available": tts.available(),
        "stt_engine": "faster-whisper (base, int8)",
        "stt_available": stt.available(),
        "platform": sys.platform,
    }, indent=2)


# ── MCP Protocol ─────────────────────────────────────────────────────────────

TOOLS = [
    {
        "name": "speak",
        "description": "Speak text aloud to the user via text-to-speech. Use when you want the user to hear something.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "text": {"type": "string", "description": "The text to speak aloud"},
            },
            "required": ["text"],
        },
    },
    {
        "name": "listen",
        "description": "Listen to the user's voice via microphone and transcribe to text. Records until silence is detected or timeout.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "timeout_seconds": {"type": "integer", "description": "Max seconds to listen (default 10)", "default": 10},
            },
        },
    },
    {
        "name": "converse",
        "description": "Speak a message to the user, then listen for their voice response. Combines speak + listen in one call.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "message": {"type": "string", "description": "The message to speak before listening"},
            },
            "required": ["message"],
        },
    },
    {
        "name": "voice_status",
        "description": "Check voice system status: microphone, TTS engine, STT model availability. Call this to verify the voice system is working.",
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
    },
]


def handle_request(req):
    if not isinstance(req, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}

    method = req.get("method")
    params = req.get("params", {})
    if not isinstance(params, dict):
        params = {}
    req_id = req.get("id")

    if method == "initialize":
        return {
            "jsonrpc": "2.0", "id": req_id,
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "voice", "version": "1.0.0"},
            },
        }
    elif method == "notifications/initialized":
        return None

    # Notifications (no id) must not get a response per JSON-RPC spec
    if req_id is None:
        return None

    elif method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS}}
    elif method == "tools/call":
        tool_name = params.get("name")
        args = params.get("arguments", {})
        if not isinstance(args, dict):
            args = {}

        # Validate required parameters
        _required_params = {"speak": ["text"], "converse": ["message"]}
        if tool_name in _required_params:
            for p in _required_params[tool_name]:
                if p not in args:
                    return {
                        "jsonrpc": "2.0", "id": req_id,
                        "result": {"content": [{"type": "text",
                                    "text": json.dumps({"error": f"Missing required parameter: {p}"})}],
                                   "isError": True},
                    }

        try:
            # Clamp timeout to 1-60 seconds
            timeout = args.get("timeout_seconds", 10)
            try:
                timeout = max(1, min(int(timeout), 60))
            except (TypeError, ValueError):
                timeout = 10

            dispatch = {
                "speak": lambda: tool_speak(args["text"]),
                "listen": lambda: tool_listen(timeout),
                "converse": lambda: tool_converse(args["message"], timeout),
                "voice_status": lambda: tool_voice_status(),
            }
            result = dispatch.get(tool_name, lambda: json.dumps({"error": f"Unknown: {tool_name}"}))()
            return {
                "jsonrpc": "2.0", "id": req_id,
                "result": {"content": [{"type": "text", "text": result}]},
            }
        except Exception as e:
            import sys as _sys
            print(f"Tool error: {e}", file=_sys.stderr)
            return {
                "jsonrpc": "2.0", "id": req_id,
                "result": {"content": [{"type": "text", "text": "Internal error processing request"}], "isError": True},
            }

    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Not found: {method}"}}


def main():
    sys.stderr.write("🎙️ Voice MCP Server v1.0\n")
    tts = _get_tts()
    sys.stderr.write(f"   TTS: {tts.name} ({'ready' if tts.available() else 'not available'})\n")
    stt = _get_stt()
    sys.stderr.write(f"   STT: faster-whisper ({'ready' if stt.available() else 'not installed'})\n")
    sys.stderr.write(f"   Mic: {'detected' if mic_available() else 'not detected'}\n")
    sys.stderr.write(f"   Tools: {len(TOOLS)}\n")
    sys.stderr.flush()

    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            req = json.loads(line)
        except json.JSONDecodeError:
            err_resp = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
            sys.stdout.write(json.dumps(err_resp) + "\n")
            sys.stdout.flush()
            continue
        try:
            response = handle_request(req)
            if response:
                sys.stdout.write(json.dumps(response) + "\n")
                sys.stdout.flush()
        except Exception as e:
            sys.stderr.write(f"Error: {e}\n")
            sys.stderr.flush()
            try:
                err_id = req.get("id") if isinstance(req, dict) else None
                err_resp = {"jsonrpc": "2.0", "id": err_id, "error": {"code": -32603, "message": "Internal error"}}
                sys.stdout.write(json.dumps(err_resp) + "\n")
                sys.stdout.flush()
            except Exception:
                pass


if __name__ == "__main__":
    main()
