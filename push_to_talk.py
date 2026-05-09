import argparse
import os
import threading
import time

from voice_input_core import DictationEngine, GlobalHotkeyController


def parse_args():
    parser = argparse.ArgumentParser()
    parser.add_argument("--injector", choices=("auto", "pynput", "win32"), default="pynput")
    parser.add_argument("--no-stream-output", action="store_true", help="Only type after the final ASR result arrives.")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    api_key = os.getenv("VOLC_API_KEY", "").strip()
    if not api_key:
        raise SystemExit("Set VOLC_API_KEY in the environment before running.")

    stop_event = threading.Event()

    def log(message: str) -> None:
        print(message, flush=True)

    engine = DictationEngine(
        api_key=api_key,
        injector=args.injector,
        stream_output=not args.no_stream_output,
        on_log=log,
        on_status=lambda text: log(f"[status] {text}"),
        on_partial=lambda text: log(f"[partial] {text}"),
        on_final=lambda text: log(f"[final] {text}"),
    )
    controller = GlobalHotkeyController(engine, on_exit=stop_event.set)
    controller.start()

    print("Push-to-talk ready.", flush=True)
    print("Hold F8 to record, release F8 to transcribe and type.", flush=True)
    print("Press F9 to exit.", flush=True)
    print(f"Injector backend: {args.injector}", flush=True)
    print(f"Streaming output: {not args.no_stream_output}", flush=True)

    try:
        while not stop_event.is_set():
            time.sleep(0.1)
    finally:
        controller.stop()


if __name__ == "__main__":
    main()
