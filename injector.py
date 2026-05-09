import ctypes
import time
from pynput.keyboard import Controller as KeyboardController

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


def type_text_win32(text: str, delay: float = 0.0) -> None:
    for char in text:
        code_point = ord(char)
        inputs = (INPUT * 2)(_keyboard_input(code_point, False), _keyboard_input(code_point, True))
        sent = SendInput(2, ctypes.cast(inputs, ctypes.POINTER(INPUT)), ctypes.sizeof(INPUT))
        if sent != 2:
            error_code = ctypes.get_last_error()
            raise OSError(f"SendInput failed, sent={sent}, win32={error_code}")
        if delay > 0:
            time.sleep(delay)


def type_text(text: str, delay: float = 0.0) -> str:
    try:
        type_text_win32(text, delay=delay)
        return "win32"
    except Exception as exc:
        print(f"win32 failed: {exc}")
        keyboard_controller.type(text)
        return "pynput"


if __name__ == "__main__":
    time.sleep(2.0)
    method = type_text("这是 Win32 Unicode 注入测试。English is fine too.")
    print(f"typed via {method}")
