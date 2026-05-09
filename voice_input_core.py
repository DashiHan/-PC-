import asyncio
import ctypes
import gzip
import json
import queue
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable

import sounddevice as sd
import websockets
from pynput import keyboard
from pynput.keyboard import Controller as KeyboardController
from ark_client import polish_text

WS_URL = "wss://openspeech.bytedance.com/api/v3/sauc/bigmodel_async"
DEFAULT_RESOURCE_ID = "volc.seedasr.sauc.duration"
SAMPLE_RATE = 16000
CHANNELS = 1
DTYPE = "int16"
BLOCK_FRAMES = 3200

INPUT_KEYBOARD = 1
KEYEVENTF_UNICODE = 0x0004
KEYEVENTF_KEYUP = 0x0002
ULONG_PTR = ctypes.c_size_t


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", ctypes.c_ushort),
        ("wScan", ctypes.c_ushort),
        ("dwFlags", ctypes.c_uint),
        ("time", ctypes.c_uint),
        ("dwExtraInfo", ULONG_PTR),
    ]


class _INPUTUNION(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT)]


class INPUT(ctypes.Structure):
    _anonymous_ = ("u",)
    _fields_ = [("type", ctypes.c_uint), ("u", _INPUTUNION)]


user32 = ctypes.WinDLL("user32", use_last_error=True)
SendInput = user32.SendInput
SendInput.argtypes = (ctypes.c_uint, ctypes.POINTER(INPUT), ctypes.c_int)
SendInput.restype = ctypes.c_uint
keyboard_controller = KeyboardController()


def _keyboard_input(code_point: int, key_up: bool) -> INPUT:
    return INPUT(
        type=INPUT_KEYBOARD,
        ki=KEYBDINPUT(
            wVk=0,
            wScan=code_point,
            dwFlags=KEYEVENTF_UNICODE | (KEYEVENTF_KEYUP if key_up else 0),
            time=0,
            dwExtraInfo=0,
        ),
    )


def type_text_win32(text: str) -> None:
    for char in text:
        code_point = ord(char)
        inputs = (INPUT * 2)(_keyboard_input(code_point, False), _keyboard_input(code_point, True))
        sent = SendInput(2, ctypes.cast(inputs, ctypes.POINTER(INPUT)), ctypes.sizeof(INPUT))
        if sent != 2:
            raise OSError(f"SendInput failed, sent={sent}, win32={ctypes.get_last_error()}")


def type_text_pynput(text: str) -> None:
    keyboard_controller.type(text)


def type_text(text: str, injector: str = "pynput") -> str:
    if not text:
        return injector
    if injector == "pynput":
        type_text_pynput(text)
        return "pynput"
    if injector == "win32":
        type_text_win32(text)
        return "win32"
    try:
        type_text_pynput(text)
        return "pynput"
    except Exception:
        type_text_win32(text)
        return "win32"


def build_header(message_type: int, message_flags: int, serialization: int, compression: int, version: int = 1, header_size: int = 1) -> bytes:
    return bytes(
        [
            ((version & 0x0F) << 4) | (header_size & 0x0F),
            ((message_type & 0x0F) << 4) | (message_flags & 0x0F),
            ((serialization & 0x0F) << 4) | (compression & 0x0F),
            0,
        ]
    )


def build_full_client_request(payload_obj: dict) -> bytes:
    payload = gzip.compress(json.dumps(payload_obj, ensure_ascii=False).encode("utf-8"))
    return build_header(0x1, 0x0, 0x1, 0x1) + len(payload).to_bytes(4, "big") + payload


def build_audio_request(audio_bytes: bytes, is_last: bool) -> bytes:
    payload = gzip.compress(audio_bytes)
    flags = 0x2 if is_last else 0x0
    return build_header(0x2, flags, 0x0, 0x1) + len(payload).to_bytes(4, "big") + payload


def decode_server_frame(frame: bytes) -> dict:
    version = frame[0] >> 4
    header_size = frame[0] & 0x0F
    message_type = frame[1] >> 4
    message_flags = frame[1] & 0x0F
    serialization = frame[2] >> 4
    compression = frame[2] & 0x0F
    header_bytes = header_size * 4

    if message_type == 0xF:
        code = int.from_bytes(frame[header_bytes : header_bytes + 4], "big")
        size = int.from_bytes(frame[header_bytes + 4 : header_bytes + 8], "big")
        payload = frame[header_bytes + 8 : header_bytes + 8 + size]
        if compression == 0x1:
            payload = gzip.decompress(payload)
        return {
            "message_type": message_type,
            "message_flags": message_flags,
            "error_code": code,
            "payload_text": payload.decode("utf-8", errors="replace"),
        }

    sequence = None
    size_offset = header_bytes
    if (message_type == 0x9 and message_flags != 0x0) or (message_type == 0xB and message_flags != 0x0):
        sequence = int.from_bytes(frame[header_bytes : header_bytes + 4], "big", signed=True)
        size_offset += 4
    elif message_type not in (0x9, 0xB):
        sequence = int.from_bytes(frame[header_bytes : header_bytes + 4], "big", signed=True)
        size_offset += 4

    size = int.from_bytes(frame[size_offset : size_offset + 4], "big")
    payload = frame[size_offset + 4 : size_offset + 4 + size]
    if compression == 0x1:
        payload = gzip.decompress(payload)

    body = payload
    if serialization == 0x1:
        text = payload.decode("utf-8", errors="replace").strip("\x00")
        body = json.loads(text) if text else None

    return {
        "message_type": message_type,
        "message_flags": message_flags,
        "sequence": sequence,
        "body": body,
    }


def extract_text(body: dict | None) -> str:
    if not body:
        return ""
    result = body.get("result") or {}
    text = result.get("text")
    if text:
        return text
    utterances = result.get("utterances") or []
    parts = [item.get("text", "") for item in utterances if isinstance(item, dict)]
    return "".join(parts).strip()


LogCallback = Callable[[str], None]
TextCallback = Callable[[str], None]


def parse_hotkey(name: str):
    key_name = (name or "").strip().lower()
    if not key_name:
        return None
    if hasattr(keyboard.Key, key_name):
        return getattr(keyboard.Key, key_name)
    if len(key_name) == 1:
        return keyboard.KeyCode.from_char(key_name)
    return None


@dataclass
class SessionState:
    audio_queue: queue.Queue[bytes | None] = field(default_factory=queue.Queue)
    typed_text: str = ""
    latest_text: str = ""
    final_text: str = ""
    previous_partial: str = ""
    mode: str = "dictation"


class DictationEngine:
    def __init__(
        self,
        api_key: str,
        resource_id: str = DEFAULT_RESOURCE_ID,
        language: str = "zh-CN",
        injector: str = "pynput",
        stream_output: bool = True,
        ark_api_key: str = "",
        ark_base_url: str = "https://ark.cn-beijing.volces.com/api/v3",
        ark_model: str = "doubao-1-5-lite-32k-250115",
        polish_prompt: str = "",
        on_log: LogCallback | None = None,
        on_status: TextCallback | None = None,
        on_partial: TextCallback | None = None,
        on_final: TextCallback | None = None,
    ) -> None:
        self.api_key = api_key
        self.resource_id = resource_id
        self.language = language
        self.injector = injector
        self.stream_output = stream_output
        self.ark_api_key = ark_api_key
        self.ark_base_url = ark_base_url
        self.ark_model = ark_model
        self.polish_prompt = polish_prompt
        self.on_log = on_log or (lambda text: None)
        self.on_status = on_status or (lambda text: None)
        self.on_partial = on_partial or (lambda text: None)
        self.on_final = on_final or (lambda text: None)
        self.is_recording = False
        self.is_busy = False
        self._stream: sd.InputStream | None = None
        self._session: SessionState | None = None
        self._lock = threading.Lock()

    def start_recording(self, mode: str = "dictation") -> None:
        with self._lock:
            if self.is_recording or self.is_busy:
                return
            self.is_recording = True
            self.is_busy = True
            self._session = SessionState(mode=mode)
            self._stream = sd.InputStream(
                samplerate=SAMPLE_RATE,
                channels=CHANNELS,
                dtype=DTYPE,
                blocksize=BLOCK_FRAMES,
                callback=self._audio_callback,
            )
            self._stream.start()
            threading.Thread(target=self._run_worker, args=(self._session,), daemon=True).start()
        status = "Listening for polish" if mode == "polish" else "Listening"
        self.on_status(status)
        self.on_log(f"Recording started ({mode})")

    def stop_recording(self) -> None:
        with self._lock:
            if not self.is_recording or self._stream is None or self._session is None:
                return
            self.is_recording = False
            stream = self._stream
            session = self._session
            self._stream = None
        stream.stop()
        stream.close()
        session.audio_queue.put(None)
        self.on_status("Finishing")
        self.on_log("Recording stopped; waiting for final result")

    def _audio_callback(self, indata, frames, time_info, status) -> None:
        del frames, time_info
        if status:
            self.on_log(f"Audio status: {status}")
        session = self._session
        if session is not None:
            session.audio_queue.put(bytes(indata))

    def _run_worker(self, session: SessionState) -> None:
        try:
            final_text = asyncio.run(self._streaming_session(session))
            final_text = final_text.strip()
            if final_text:
                if session.mode == "polish":
                    final_text = self._polish_final_text(final_text)
                    self._emit_suffix(session, final_text)
                elif not self.stream_output and final_text:
                    self._emit_suffix(session, final_text)
                elif self.stream_output and final_text.startswith(session.typed_text):
                    self._emit_suffix(session, final_text)
                session.final_text = final_text
                self.on_final(final_text)
                self.on_status("Ready")
                self.on_log(f"Final: {final_text}")
            else:
                self.on_status("Ready")
                self.on_log("Empty result")
        except Exception as exc:
            self.on_status("Error")
            self.on_log(f"Error: {exc}")
        finally:
            with self._lock:
                self.is_busy = False
                self._session = None

    def _polish_final_text(self, text: str) -> str:
        if not self.ark_api_key.strip():
            raise RuntimeError("F7 polish mode needs an Ark API key in settings.")
        self.on_status("Polishing")
        self.on_log("Sending transcript to Ark for polish")
        polished = polish_text(
            api_key=self.ark_api_key.strip(),
            base_url=self.ark_base_url.strip(),
            model=self.ark_model.strip(),
            system_prompt=self.polish_prompt.strip()
            or "请将下面这段口述整理为通顺、自然、可直接使用的中文文本。不要解释，不要加标题，只输出最终文本。",
            text=text,
        )
        return polished or text

    async def _streaming_session(self, session: SessionState) -> str:
        connect_id = str(uuid.uuid4())
        headers = {
            "X-Api-Key": self.api_key,
            "X-Api-Resource-Id": self.resource_id,
            "X-Api-Connect-Id": connect_id,
        }

        async with websockets.connect(WS_URL, additional_headers=headers, max_size=None) as ws:
            initial_request = {
                "user": {"uid": f"voice-input-{connect_id}"},
                "audio": {
                    "format": "pcm",
                    "codec": "raw",
                    "rate": SAMPLE_RATE,
                    "bits": 16,
                    "channel": CHANNELS,
                    "language": self.language,
                },
                "request": {
                    "model_name": "bigmodel",
                    "enable_itn": True,
                    "enable_punc": True,
                    "enable_ddc": False,
                    "show_utterances": True,
                },
            }
            await ws.send(build_full_client_request(initial_request))
            receiver = asyncio.create_task(self._receive_loop(ws, session))
            sender = asyncio.create_task(self._send_loop(ws, session))
            await asyncio.wait({receiver, sender}, return_when=asyncio.FIRST_EXCEPTION)
            await sender
            return await receiver

    async def _send_loop(self, ws, session: SessionState) -> None:
        while True:
            item = await asyncio.to_thread(session.audio_queue.get)
            if item is None:
                await ws.send(build_audio_request(b"", is_last=True))
                return
            await ws.send(build_audio_request(item, is_last=False))

    async def _receive_loop(self, ws, session: SessionState) -> str:
        while True:
            message = await asyncio.wait_for(ws.recv(), timeout=20)
            frame = decode_server_frame(message)
            if frame["message_type"] == 0xF:
                raise RuntimeError(f'Server error {frame["error_code"]}: {frame["payload_text"]}')
            body = frame.get("body")
            text = extract_text(body)
            if text:
                session.latest_text = text
                self.on_partial(text)
                if self.stream_output and session.mode == "dictation":
                    self._emit_stable_prefix(session, text)
            if frame.get("message_flags", 0) in (0x2, 0x3):
                if self.stream_output and session.mode == "dictation" and text:
                    self._emit_remaining_final(session, text)
                return text or session.latest_text

    def _emit_stable_prefix(self, session: SessionState, text: str) -> None:
        if not text:
            return
        previous = session.previous_partial
        session.previous_partial = text

        if not previous:
            return

        stable_len = self._common_prefix_len(previous, text)
        if stable_len <= len(session.typed_text):
            return

        stable_text = text[:stable_len]
        self._emit_suffix(session, stable_text)

    def _emit_remaining_final(self, session: SessionState, final_text: str) -> None:
        if not final_text:
            return
        if len(final_text) <= len(session.typed_text):
            return
        self._emit_suffix(session, final_text)

    def _emit_suffix(self, session: SessionState, full_text: str) -> None:
        delta = full_text[len(session.typed_text) :]
        if not delta:
            return
        method = type_text(delta, injector=self.injector)
        session.typed_text = full_text
        self.on_log(f"Injected via {method}: {delta}")

    @staticmethod
    def _common_prefix_len(left: str, right: str) -> int:
        limit = min(len(left), len(right))
        index = 0
        while index < limit and left[index] == right[index]:
            index += 1
        return index


class GlobalHotkeyController:
    def __init__(
        self,
        engine: DictationEngine,
        dictation_hotkey: str = "f8",
        polish_hotkey: str = "f7",
        exit_hotkey: str = "f9",
        on_exit: Callable[[], None] | None = None,
    ) -> None:
        self.engine = engine
        self.dictation_hotkey_name = dictation_hotkey
        self.polish_hotkey_name = polish_hotkey
        self.exit_hotkey_name = exit_hotkey
        self.dictation_hotkey = parse_hotkey(dictation_hotkey)
        self.polish_hotkey = parse_hotkey(polish_hotkey)
        self.exit_hotkey = parse_hotkey(exit_hotkey)
        self.on_exit = on_exit or (lambda: None)
        self.listener: keyboard.Listener | None = None
        self.active_mode: str | None = None

    def start(self) -> None:
        if self.listener is not None:
            return

        def on_press(key):
            if self.dictation_hotkey is not None and key == self.dictation_hotkey and self.active_mode is None:
                self.active_mode = "dictation"
                self.engine.start_recording("dictation")
            elif self.polish_hotkey is not None and key == self.polish_hotkey and self.active_mode is None:
                self.active_mode = "polish"
                self.engine.start_recording("polish")
            elif self.exit_hotkey is not None and key == self.exit_hotkey:
                self.on_exit()
                return False

        def on_release(key):
            if self.dictation_hotkey is not None and key == self.dictation_hotkey and self.active_mode == "dictation":
                self.engine.stop_recording()
                self.active_mode = None
            elif self.polish_hotkey is not None and key == self.polish_hotkey and self.active_mode == "polish":
                self.engine.stop_recording()
                self.active_mode = None

        self.listener = keyboard.Listener(on_press=on_press, on_release=on_release)
        self.listener.start()

    def stop(self) -> None:
        if self.listener is not None:
            self.listener.stop()
            self.listener = None
