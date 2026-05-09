# Volc Voice Input

A Windows voice input tool built around Volcengine streaming ASR.

Inspired by the feeling of using Doubao's mobile voice input and then not wanting to type on a keyboard anymore.

It supports:

- `F8` hold-to-talk direct dictation
- `F7` hold-to-talk then polish with Doubao / Ark
- global hotkeys
- live streaming recognition
- direct text injection into the current input box
- a desktop GUI instead of terminal-only operation
- a floating status pill while recording / polishing

This project is designed for the practical workflow:

- speak into any text field
- release the hotkey
- get usable text immediately

---

## What It Does

There are two main modes:

### 1. Direct Dictation

Hold the dictation hotkey, speak, then release.

The app:

1. records microphone audio
2. streams audio to Volcengine ASR in real time
3. receives partial and final text
4. injects the recognized text at the current cursor position

### 2. Polish With Doubao

Hold the polish hotkey, speak, then release.

The app:

1. records and transcribes speech
2. sends the final transcript to Doubao / Ark
3. returns a polished version
4. injects the polished result into the current input target

---

## Current Status

This project is already usable as a daily Windows voice typing tool.

What works now:

- streaming Volcengine ASR 2.0
- direct dictation
- Doubao polish mode
- configurable `F8 / F7 / F9` hotkeys
- GUI app
- packaged Windows `.exe`
- floating status overlay

Known limitations:

- text injection is currently most reliable through `pynput`
- raw Win32 `SendInput` is still unstable on this machine
- streaming output uses a stable-prefix strategy, so it prioritizes correctness over the most aggressive character-by-character effect

---

## Tech Stack

- Python
- `sounddevice` for microphone capture
- `websockets` for Volcengine streaming ASR
- `pynput` for hotkeys and text injection
- `tkinter` for desktop UI
- `PyInstaller` for packaging

---

## Project Structure

- `voice_input_core.py`  
  Shared streaming engine, audio pipeline, hotkeys, incremental commit logic, text injection.

- `voice_input_app.py`  
  Desktop GUI.

- `ark_client.py`  
  Ark / Doubao polish request client.

- `app_config.py`  
  Local app config storage.

- `push_to_talk.py`  
  CLI wrapper around the same engine.

- `build_exe.ps1`  
  Windows build script for the standalone executable.

- `asr_smoke_test.mjs`  
  Low-level streaming ASR verification tool.

- `flash_smoke_test.py`  
  HTTP flash recognition verification tool.

---

## Requirements

- Windows
- a working microphone
- a Volcengine ASR 2.0 API key
- an Ark / Doubao API key if you want to use polish mode

Recommended ASR resource:

- `volc.seedasr.sauc.duration`

---

## Configuration

The GUI stores local configuration at:

```text
%APPDATA%\VolcVoiceInput\config.json
```

Important fields:

- ASR API key
- Ark API key
- Ark base URL
- Ark model
- polish prompt
- dictation hotkey
- polish hotkey
- exit hotkey
- injector mode
- stream output on/off

---

## Run From Source

Use the bundled Python path or your own Python environment.

### Start the GUI

```powershell
python .\voice_input_app.py
```

### Start the CLI version

```powershell
$env:VOLC_API_KEY = "<YOUR_ASR_KEY>"
python .\push_to_talk.py
```

---

## Build the Windows Executable

```powershell
.\build_exe.ps1
```

The built executable will appear in:

```text
.\dist\
```

Recent build artifact:

- `VolcVoiceInput_v3.exe`

---

## Hotkeys

Default hotkeys:

- `F8` direct dictation
- `F7` polish with Doubao
- `F9` disable / stop hotkey mode

These can be changed in the GUI.

---

## How Streaming Output Works

The app does not blindly append every partial result.

Instead, it:

- compares consecutive ASR partials
- commits only the stable prefix
- waits for final confirmation before adding the unstable tail

This matters because the model can revise earlier words based on later context.

That strategy makes the tool feel much more reliable during long sentences.

---

## Notes About Injection

There are multiple text injection paths:

- `pynput`
- `win32`
- `auto`

Right now:

- `pynput` is the most reliable default
- `win32` can fail with Win32 error `87` on some systems

So the GUI defaults to the safer path.

---

## Smoke Tests

These files are kept in the repo because they were useful during development and protocol validation:

- `asr_smoke_test.mjs`
- `flash_smoke_test.py`
- `record_mic.py`
- `record_and_transcribe.ps1`

They are optional for normal use.

---

## Security Reminder

Do not commit real API keys to GitHub.

Before publishing:

- remove any keys from local config
- make sure screenshots do not expose secrets
- avoid hardcoding tokens in source files

---

## Next Good Improvements

- tray icon + always-on background mode
- richer floating overlay
- selectable rewrite styles for `F7`
- text selection rewrite workflow
- better packaging polish and app icon
- configurable punctuation / formatting behavior

---

## License

MIT License.
