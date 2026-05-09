import json
import os
from pathlib import Path


APP_DIR = Path(os.getenv("APPDATA", Path.home())) / "VolcVoiceInput"
CONFIG_PATH = APP_DIR / "config.json"


DEFAULT_CONFIG = {
    "api_key": "",
    "ark_api_key": "",
    "ark_base_url": "https://ark.cn-beijing.volces.com/api/v3",
    "ark_model": "doubao-1-5-lite-32k-250115",
    "polish_prompt": "请将下面这段口述整理为通顺、自然、可直接使用的中文文本。不要解释，不要加标题，只输出最终文本。",
    "injector": "pynput",
    "stream_output": True,
    "resource_id": "volc.seedasr.sauc.duration",
    "language": "zh-CN",
    "dictation_hotkey": "f8",
    "polish_hotkey": "f7",
    "exit_hotkey": "f9",
}


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        return DEFAULT_CONFIG.copy()
    try:
        data = json.loads(CONFIG_PATH.read_text(encoding="utf-8"))
    except Exception:
        return DEFAULT_CONFIG.copy()
    result = DEFAULT_CONFIG.copy()
    result.update({k: v for k, v in data.items() if k in result})
    return result


def save_config(config: dict) -> None:
    APP_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
