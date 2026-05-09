import argparse
import base64
import json
import os
import sys
import urllib.request
import uuid


URL = "https://openspeech.bytedance.com/api/v3/auc/bigmodel/recognize/flash"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--api-key", default=os.getenv("VOLC_API_KEY"))
    parser.add_argument("--app-key", default=os.getenv("VOLC_APP_KEY"))
    parser.add_argument("--access-key", default=os.getenv("VOLC_ACCESS_KEY"))
    parser.add_argument("--resource-id", default=os.getenv("VOLC_RESOURCE_ID", "volc.bigasr.auc_turbo"))
    parser.add_argument("--file", default="silence_2s.wav")
    parser.add_argument("--uid", default="codex-smoke-test")
    return parser.parse_args()


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def main() -> None:
    args = parse_args()
    if not args.api_key and not (args.app_key and args.access_key):
        fail("Provide either --api-key or both --app-key and --access-key.")
    if not os.path.exists(args.file):
        fail(f"Audio file not found: {args.file}")

    with open(args.file, "rb") as f:
        audio_b64 = base64.b64encode(f.read()).decode("ascii")

    body = {
        "user": {"uid": args.uid},
        "audio": {"data": audio_b64},
        "request": {
            "model_name": "bigmodel",
            "enable_itn": True,
            "enable_punc": True,
            "enable_ddc": False,
        },
    }

    headers = {
        "Content-Type": "application/json",
        "X-Api-Resource-Id": args.resource_id,
        "X-Api-Request-Id": str(uuid.uuid4()),
        "X-Api-Sequence": "-1",
    }
    if args.api_key:
        headers["X-Api-Key"] = args.api_key
    else:
        headers["X-Api-App-Key"] = args.app_key
        headers["X-Api-Access-Key"] = args.access_key

    req = urllib.request.Request(
        URL,
        data=json.dumps(body).encode("utf-8"),
        headers=headers,
        method="POST",
    )

    try:
        with urllib.request.urlopen(req, timeout=20) as resp:
            response_body = resp.read().decode("utf-8")
            print(f"HTTP_STATUS={resp.status}")
            for key in ("X-Api-Status-Code", "X-Api-Message", "X-Tt-Logid"):
                print(f"{key}={resp.headers.get(key, '')}")
            print(response_body)
    except urllib.error.HTTPError as exc:
        print(f"HTTP_STATUS={exc.code}")
        for key in ("X-Api-Status-Code", "X-Api-Message", "X-Tt-Logid"):
            print(f"{key}={exc.headers.get(key, '')}")
        print(exc.read().decode("utf-8", errors="replace"))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
