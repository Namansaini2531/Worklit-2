# Worklet

Safe, portable, auditable agentic workflows for Windows (INCURSION 2027 · track ROGUE PROTOCOL · problem statement RP-3).

> **Engine note:** This prototype runs exclusively on Worklet's own local execution engine (`engine: "worklet"`). Rings access is reserved for Round 3 finalists; [rings.py](src/worklet/rings.py) defines an unimplemented `RingsAdapter` boundary with no invented Rings API or format.

## Quick start

```powershell
# 1. Run tests (Python 3.11+; verified on Python 3.14.0)
python -m pytest -v

# 2. Build the React + TypeScript + Vite UI
npm --prefix frontend install
npm --prefix frontend run build

# 3. Start Worklet (127.0.0.1:8765, opens browser automatically)
python -m worklet

# 4. In a second terminal, start the local synthetic mock portal (127.0.0.1:8099)
python -m worklet.mock_portal
```

Mock portal demo credentials (strictly synthetic): `demo_student` / `synthetic-demo-only`.

## Optional packages for full Windows runtime

`requirements.txt` lists optional runtime/build packages not pre-installed in minimal environments:

```powershell
pip install playwright keyring python-pptx pyinstaller
```

- `playwright` uses the installed Microsoft Edge browser (`channel="msedge"`).
- `keyring` stores AI API keys in Windows Credential Manager (never in logs, SQLite, `.kitbag` packages, or the frontend).
- `pyinstaller` builds `dist\Worklet.exe` via:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\build_windows.ps1
```

## Non-negotiable safety design

- Model outputs JSON drafts only — never runs shell commands, Python code, or raw Playwright scripts.
- Strict 18-step catalogue enforced on save, import, load, and run.
- Role-based Windows path sandbox (`{lab_folder}`, `{output_folder}`, etc.) blocking traversal, UNC/drive paths, reserved names, ADS colons, and escaping symlinks/junctions.
- Domain allowlist enforced on every navigation and redirect.
- File contents and web page text are isolated as untrusted data (`injection_guard.py`).
- Explicit approval (default `No`) for destructive, upload, submit, send, payment, and chain actions — no "approve everything" switch.
- Write-ahead fsynced JSONL journal with English and Hindi logs and non-overwriting reverse-order Undo.
- Verified `.kitbag` zip packages with SHA-256 checksums, size/bomb limits, secret scanning, and two-stage permission review.
- Loopback-only server (`127.0.0.1`) with random per-launch token, strict `Origin` checking, `no-store` SPA header, and `frame-ancestors 'none'`.
