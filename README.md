# alexa-cntrl

A CLI-first Python tool to control Alexa-connected devices from your terminal.

This project supports:
- Listing Alexa devices
- Listing automations/routines
- Triggering routines by name or ID
- Sending announcement/TTS requests (account/device dependent reliability)

## Important Reality Check

Based on real testing in this project:
- Routine triggering works reliably when routine type is compatible.
- Direct `announce` / `speak` may return `ok` but produce no audio on some accounts/devices.

If you need dependable voice output, use routine-based speech (details below).

## Requirements

- macOS/Linux shell
- Python 3.9+
- Internet access
- Alexa account signed in on web + app

## Project Layout

- `src/cli.py` - command-line entrypoint
- `src/alexa_client.py` - orchestration/retry/auth bootstrap
- `src/backends/alexapy_backend.py` - alexapy adapter
- `src/config.py` - `.env` + alias resolution
- `src/auth_store.py` - persisted session storage
- `config/devices.json` - alias-to-device-id map

## Setup (Clean Install)

Run from project root:

```bash
cd /Users/adityasingh/Documents/Projects/Wifi-Control
python3 -m venv .venv
source .venv/bin/activate
pip install -e .
```

### Why this project installs with Python 3.9

This repository is pinned for Python 3.9 compatibility:
- `alexapy>=1.26.0,<1.27`
- `aiohttp>=3.8.4,<3.10`

These pins are intentional to avoid known breakages seen during setup.

## Configure `.env`

Create `/Users/adityasingh/Documents/Projects/Wifi-Control/.env`:

```env
ALEXA_EMAIL=you@example.com
ALEXA_REGION=us
```

### Region values

Use the region that matches where you authenticated and where your Alexa account is hosted:
- `us` -> amazon.com
- `in` -> amazon.in
- `uk` -> amazon.co.uk
- `de`, `jp`, `ca`, `au` also supported

If region mismatches your cookie origin, commands may silently no-op.

## Device Aliases

Copy template:

```bash
cp config/devices.example.json config/devices.json
```

Example `config/devices.json`:

```json
{
  "bedroom_echo": "G6G22H072472253H",
  "dot_2": "G090XG1002330FJP"
}
```

## How to Collect Cookie + CSRF

### Security first

Cookie + csrf are account session credentials. Treat them like passwords.
If exposed, revoke Amazon sessions and generate fresh values.

### Chrome steps

1. Open Alexa web and login:
- https://alexa.amazon.com (or your region domain)

2. Open DevTools:
- `Option + Command + I`
- go to `Network`

3. Trigger activity in page (open Devices etc), then select a request to Alexa/Amazon domains.

4. Collect values:
- `cookie` (full cookie string)
- csrf value from cookie named `csrf` (in Application/Cookies tab if not in request headers)

5. Ensure both match:
- cookie string includes `csrf=<same-value>`
- pass the same value to `--csrf`

### Login command

```bash
alexa login --cookie 'session-id=...; ...; csrf=1234567890; ...' --csrf '1234567890'
```

On success:
- session persisted to `.runtime/session.json`

## Core Commands

```bash
alexa --help
alexa devices
alexa --json devices
alexa routines
alexa --json routines
alexa announce --to bedroom_echo --text "Dinner is ready"
alexa speak --to bedroom_echo --text "This is a test"
alexa routine --name "Goodnight"
alexa routine --id amzn1.alexa.automation.xxxxx
```

## How to Get Device IDs

```bash
alexa --json devices
```

Example row:

```json
{
  "id": "G6G22H072472253H",
  "name": "ADITYA's US echo",
  "type": "A4ZXE0RM7LQ7A"
}
```

Use `id` as the device ID.

## Routine Setup for Reliable Voice Output

Direct speak/announce may not play audio on some accounts even when CLI returns `ok`.

Most reliable pattern:

1. In Alexa app create routine `CLI Speak Test`
2. Trigger: **When you say** phrase (for example: `cli speak test`)
3. Action: **Alexa says** your desired sentence
4. Device: set specifically to your intended Echo (not `This Device`, not group unless intended)

Then trigger from CLI:

```bash
alexa routine --name "CLI Speak Test"
```

### Important routine limitation

`alexapy` routine execution depends on routines that include a voice-utterance trigger.
Time-based/sunset/sunrise routines may be listed but are not always triggerable via this API path.

## Known Behavior and What It Means

### `Announcement sent. request_id=ok` but no sound

Means API call returned without exception, not guaranteed audible playback.
Likely reasons:
- account/device path drops direct announcement/TTS
- wrong target device context
- routine/device settings/DND/volume

Use routine-based speech with explicit target device for reliability.

### Routine reports `ok` but nothing happened

Usually one of:
- routine has no utterance trigger (not compatible with `run_routine` path)
- routine action/device target not what you expect

## Troubleshooting Guide

### 1) `Package ... requires a different Python`

Symptom:
- Python version mismatch during `pip install -e .`

Fix:
- use Python 3.9+ (project currently compatible with 3.9)

### 2) `alexapy is not installed`

Symptom:
- command runs but claims alexapy missing

Checks:
```bash
source .venv/bin/activate
which alexa
which python
pip show alexapy wifi-control-alexa
```

Expected:
- binaries under `.venv/bin/...`

### 3) `ImportError ... ALLOWED_CLOSE_CODES`

Cause:
- incompatible `aiohttp` version

Fix (already pinned, but force if needed):
```bash
pip install "aiohttp>=3.8.4,<3.10" --force-reinstall
pip install -e . --force-reinstall
```

### 4) `Underlying error: 'maintainer'`

Cause:
- alexapy metadata compatibility bug with newer importlib metadata behavior

Status:
- handled by runtime compatibility patch in backend

### 5) `Timeout context manager should be used inside a task`

Cause:
- event loop mismatch

Status:
- fixed in backend by dedicated event loop for alexapy operations

### 6) `AlexaLogin session is missing required token: 'csrf'`

Cause:
- cookie jar missing valid csrf for required domain/path

Fix:
- refresh cookie/csrf from browser and relogin
- ensure `ALEXA_REGION` matches cookie origin
- ensure `--cookie` contains `csrf=<value>` and same value used for `--csrf`

### 7) `Routine '<name>' not found`

Fix:
```bash
alexa routines
```
Copy exact routine name or use ID.

### 8) No voice output but light routines work

Interpretation:
- CLI control path works; voice playback path is the limited part.

Practical workaround:
- trigger routines that contain explicit `Alexa says` action on specific Echo.

## Validation Commands

Use this short checklist after setup:

```bash
source .venv/bin/activate
alexa devices
alexa routines
alexa routine --name "<existing routine name>"
```

If you want audio validation:
- create a dedicated voice routine and trigger it from CLI.

## Session Storage and Security

- Session file: `.runtime/session.json`
- `.gitignore` excludes secrets/session artifacts

If cookie/csrf is exposed:
1. Sign out/revoke active Amazon sessions
2. Generate fresh cookie/csrf
3. Run `alexa login` again

## Development / Tests

Run tests:

```bash
python3 -m unittest discover -s tests -p 'test_*.py'
```

## Current Recommendation

For your environment:
- Keep using CLI for device/routine control.
- For Alexa voice output, prefer routine-trigger mode with explicit target Echo.
- Treat direct `announce`/`speak` as best-effort, not guaranteed.
