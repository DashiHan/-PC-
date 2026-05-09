import argparse
import sys
import wave

import numpy as np
import sounddevice as sd


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--duration", type=float, default=4.0)
    parser.add_argument("--samplerate", type=int, default=16000)
    parser.add_argument("--channels", type=int, default=1)
    parser.add_argument("--device", type=int, default=None)
    parser.add_argument("--output", default="mic_4s.wav")
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    frames = int(args.duration * args.samplerate)
    print(f"Recording {args.duration:.1f}s from device={args.device if args.device is not None else 'default'} ...")
    audio = sd.rec(
        frames,
        samplerate=args.samplerate,
        channels=args.channels,
        dtype="int16",
        device=args.device,
    )
    sd.wait()
    peak = int(np.abs(audio).max())
    rms = float(np.sqrt(np.mean(np.square(audio.astype(np.float32)))))
    with wave.open(args.output, "wb") as wav_file:
        wav_file.setnchannels(args.channels)
        wav_file.setsampwidth(2)
        wav_file.setframerate(args.samplerate)
        wav_file.writeframes(audio.tobytes())
    print(f"Wrote {args.output}")
    print(f"PEAK={peak}")
    print(f"RMS={rms:.2f}")
    if rms < 20:
        print("Warning: audio energy is very low; the microphone may have been silent.", file=sys.stderr)


if __name__ == "__main__":
    main()
