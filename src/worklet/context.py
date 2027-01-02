"""Read-only Windows context discovery, OneDrive-aware known folders, indexing, and folder ranking."""

from __future__ import annotations

import ctypes
import ctypes.wintypes
import os
import platform
import re
import sys
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

import psutil

from .models import SandboxError
from .sandbox import PathSandbox
from .security import is_sensitive_filename

# Standard Windows KNOWNFOLDERID GUIDs (read-only SHGetKnownFolderPath).
_KNOWN_FOLDER_GUIDS: dict[str, str] = {
    "downloads": "{374DE290-123F-4565-9164-39C4925E467B}",
    "documents": "{FDD39AD0-238F-46AF-ADB4-6C85480369C7}",
    "desktop": "{B4BFCC3A-DB2C-424C-B029-7FE99A87C641}",
    "pictures": "{33E28130-4E1E-4676-835A-98395C3BC3BB}",
}


class _GUID(ctypes.Structure):
    _fields_ = [
        ("Data1", ctypes.wintypes.DWORD),
        ("Data2", ctypes.wintypes.WORD),
        ("Data3", ctypes.wintypes.WORD),
        ("Data4", ctypes.c_ubyte * 8),
    ]

    @classmethod
    def from_str(cls, guid_str: str) -> "_GUID":
        u = uuid.UUID(guid_str)
        data4 = (ctypes.c_ubyte * 8).from_buffer_copy(u.bytes[8:])
        return cls(u.time_low, u.time_mid, u.time_hi_version, data4)


def _sh_get_known_folder_path(guid_str: str) -> Path | None:
    if sys.platform != "win32":
        return None
    try:
        shell32 = ctypes.windll.shell32  # type: ignore[attr-defined]
        ole32 = ctypes.windll.ole32      # type: ignore[attr-defined]
        guid = _GUID.from_str(guid_str)
        out_ptr = ctypes.c_wchar_p()
        hr = shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(out_ptr))
        if hr != 0 or not out_ptr.value:
            return None
        path = Path(out_ptr.value)
        ole32.CoTaskMemFree(out_ptr)
        return path
    except Exception:
        return None


def detect_known_folders() -> dict[str, dict[str, Any]]:
    """Detect user known folders via Windows Known Folder APIs, flagging OneDrive redirection."""
    home = Path.home()
    onedrive_env = os.environ.get("OneDrive") or os.environ.get("OneDriveConsumer") or ""
    onedrive_norm = os.path.normcase(os.path.realpath(onedrive_env)) if onedrive_env else ""

    results: dict[str, dict[str, Any]] = {
        "home": {"path": str(home), "exists": home.is_dir(), "onedrive_redirected": False},
    }
    fallback_map = {
        "downloads": home / "Downloads",
        "documents": home / "Documents",
        "desktop": home / "Desktop",
        "pictures": home / "Pictures",
    }

    for name, guid in _KNOWN_FOLDER_GUIDS.items():
        detected = _sh_get_known_folder_path(guid) or fallback_map[name]
        path_norm = os.path.normcase(os.path.realpath(str(detected))) if detected else ""
        redirected = bool(
            (onedrive_norm and path_norm.startswith(onedrive_norm))
            or ("onedrive" in str(detected).lower())
        )
        results[name] = {
            "path": str(detected),
            "exists": detected.is_dir(),
            "onedrive_redirected": redirected,
        }
    return results


def detect_installed_browsers() -> list[dict[str, Any]]:
    """Read-only check for common installed browsers on Windows."""
    local_app = Path(os.environ.get("LOCALAPPDATA", ""))
    candidates: list[tuple[str, str, Path, bool]] = [
        ("msedge", "Microsoft Edge", Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / r"Microsoft\Edge\Application\msedge.exe", True),
        ("msedge", "Microsoft Edge", Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / r"Microsoft\Edge\Application\msedge.exe", True),
        ("chrome", "Google Chrome", Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / r"Google\Chrome\Application\chrome.exe", True),
        ("chrome", "Google Chrome", Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / r"Google\Chrome\Application\chrome.exe", True),
        ("chrome", "Google Chrome", local_app / r"Google\Chrome\Application\chrome.exe", True),
        ("brave", "Brave", Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / r"BraveSoftware\Brave-Browser\Application\brave.exe", True),
        ("brave", "Brave", Path(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)")) / r"BraveSoftware\Brave-Browser\Application\brave.exe", True),
        ("brave", "Brave", local_app / r"BraveSoftware\Brave-Browser\Application\brave.exe", True),
        ("firefox", "Mozilla Firefox", Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / r"Mozilla Firefox\firefox.exe", False),
    ]
    seen: set[str] = set()
    found: list[dict[str, Any]] = []
    for bid, name, exe, pw_ok in candidates:
        if bid in seen:
            continue
        if exe.is_file():
            seen.add(bid)
            found.append({"id": bid, "name": name, "path": str(exe), "playwright_supported": pw_ok})
    return found


def _detect_windows_default_browser_id() -> str | None:
    """Read-only lookup of Windows default HTTPS browser ProgId mapped to supported Chromium IDs."""
    if os.name != "nt":
        return None
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            r"Software\Microsoft\Windows\Shell\Associations\UrlAssociations\https\UserChoice",
        ) as key:
            prog_id, _ = winreg.QueryValueEx(key, "ProgId")
    except OSError:
        return None
    lower = str(prog_id).lower()
    if "msedge" in lower:
        return "msedge"
    if "chrome" in lower:
        return "chrome"
    if "brave" in lower:
        return "brave"
    return None


def resolve_browser_launch_spec(choice: str = "auto") -> tuple[str, str, dict[str, Any]]:
    """Resolve 'auto' | 'msedge' | 'chrome' | 'brave' to (id, name, Playwright launch kwargs)."""
    normalized = (choice or "auto").lower().strip()
    installed = {b["id"]: b for b in detect_installed_browsers() if b.get("playwright_supported")}

    if normalized == "auto":
        default_id = _detect_windows_default_browser_id()
        order = ([default_id] if default_id else []) + ["msedge", "chrome", "brave"]
        for bid in order:
            if bid in installed:
                normalized = bid
                break
        else:
            normalized = "msedge"

    if normalized in {"msedge", "chrome"}:
        if installed and normalized not in installed:
            return normalized, ("Microsoft Edge" if normalized == "msedge" else "Google Chrome"), {}
        return (
            normalized,
            "Microsoft Edge" if normalized == "msedge" else "Google Chrome",
            {"channel": normalized},
        )
    if normalized == "brave":
        info = installed.get("brave")
        if info is None:
            return "brave", "Brave", {}
        return "brave", "Brave", {"executable_path": info["path"]}
    return "msedge", "Microsoft Edge", {"channel": "msedge"}


def detect_installed_apps() -> list[str]:
    """Read-only detection of common developer/student tools on PATH."""
    import shutil

    probes = {
        "python": "Python",
        "node": "Node.js",
        "git": "Git",
        "code": "VS Code",
        "ollama": "Ollama",
    }
    found: list[str] = []
    for binary, label in probes.items():
        if shutil.which(binary):
            found.append(label)
    return found


def suggest_model_profile(total_ram_gb: float) -> dict[str, Any]:
    """Suggest a realistic local model size based on total system RAM."""
    if total_ram_gb < 8:
        return {
            "tier": "light",
            "suggested_local_model": "qwen2.5:1.5b-instruct",
            "recommendation": "Use a lightweight 1.5B local model or a cloud provider key.",
        }
    if total_ram_gb < 16:
        return {
            "tier": "balanced",
            "suggested_local_model": "qwen2.5:3b-instruct",
            "recommendation": "3B–4B quantized local models run comfortably on 8–15 GB RAM.",
        }
    if total_ram_gb < 32:
        return {
            "tier": "capable",
            "suggested_local_model": "qwen2.5:7b-instruct",
            "recommendation": "7B–8B quantized local models run well on 16–31 GB RAM.",
        }
    return {
        "tier": "workstation",
        "suggested_local_model": "qwen2.5:14b-instruct",
        "recommendation": "14B local models fit comfortably on 32+ GB RAM.",
    }


def collect_system_profile() -> dict[str, Any]:
    """Gather read-only system discovery, environment detection, and model recommendation."""
    vm = psutil.virtual_memory()
    ram_gb = round(vm.total / (1024**3), 1)
    avail_gb = round(vm.available / (1024**3), 1)
    return {
        "os": platform.system(),
        "os_version": platform.version(),
        "windows_release": platform.release(),
        "architecture": platform.machine(),
        "ram_total_gb": ram_gb,
        "ram_available_gb": avail_gb,
        "browsers": detect_installed_browsers(),
        "apps": detect_installed_apps(),
        "known_folders": detect_known_folders(),
        "model_profile": suggest_model_profile(ram_gb),
    }


def index_allowed_folders(allowed_roots: list[Path | str], *, max_files_per_root: int = 500) -> list[dict[str, Any]]:
    """Index names, sizes, and modified times strictly inside allowed_roots (no file contents)."""
    if not allowed_roots:
        raise SandboxError("At least one allowed folder is required to index.")
    sandbox = PathSandbox([Path(r) for r in allowed_roots])
    indexed: list[dict[str, Any]] = []

    for root in sandbox.allowed_roots:
        if not root.is_dir():
            continue
        count = 0
        for p in root.rglob("*"):
            if count >= max_files_per_root:
                break
            try:
                if not p.is_file():
                    continue
                real_p = sandbox.assert_allowed(p)
                st = real_p.stat()
            except (OSError, SandboxError):
                continue
            indexed.append(
                {
                    "name": real_p.name,
                    "path": str(real_p),
                    "folder": str(real_p.parent),
                    "ext": real_p.suffix.lower(),
                    "size_bytes": st.st_size,
                    "modified_ts": st.st_mtime,
                    "sensitive": is_sensitive_filename(real_p),
                }
            )
            count += 1
    return indexed


@dataclass(frozen=True)
class FolderCandidate:
    path: str
    score: float
    matched_hints: list[str]
    file_count: int

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def _tokenize_hint(text: str) -> list[str]:
    return [tok for tok in re.split(r"[^a-z0-9]+", text.lower()) if len(tok) >= 2]


def rank_folder_candidates(
    allowed_roots: list[Path | str],
    *,
    role_name: str,
    hints: list[str],
    expected_extensions: list[str] | None = None,
    ambiguity_margin: float = 0.2,
) -> dict[str, Any]:
    """Dynamically find and score candidate folders (handles renamed folders cleanly).

    Returns needs_confirmation=True whenever two top candidates are close OR when confidence is partial,
    so Worklet asks the user instead of guessing silently.
    """
    sandbox = PathSandbox([Path(r) for r in allowed_roots])
    hint_tokens = set(_tokenize_hint(" ".join([role_name, *hints])))
    exts = {e.lower() for e in (expected_extensions or [])}

    folders_to_check: list[Path] = []
    seen_dirs: set[str] = set()
    for root in sandbox.allowed_roots:
        if not root.is_dir():
            continue
        for candidate in [root, *(p for p in root.rglob("*") if p.is_dir())]:
            try:
                real = sandbox.assert_allowed(candidate)
            except SandboxError:
                continue
            key = os.path.normcase(str(real))
            if key in seen_dirs:
                continue
            seen_dirs.add(key)
            folders_to_check.append(real)

    scored: list[FolderCandidate] = []
    for folder in folders_to_check:
        try:
            direct_files = [p for p in folder.iterdir() if p.is_file() and not is_sensitive_filename(p)]
        except OSError:
            continue

        matched: list[str] = []
        score = 0.0
        folder_name_tokens = set(_tokenize_hint(folder.name))
        name_overlap = hint_tokens & folder_name_tokens
        exact_role_match = folder.name.lower() == role_name.lower()
        if exact_role_match:
            score += 0.85
            matched.append(f"exact_dir:{folder.name}")
        elif name_overlap:
            score += 0.35 * min(1.0, len(name_overlap) / max(1, len(hint_tokens)))
            matched.extend(sorted(f"dir:{t}" for t in name_overlap))

        # Skip empty folders unless their folder name matched the role/hints.
        if not direct_files and not name_overlap and not exact_role_match:
            continue

        file_hit_count = 0
        ext_hit_count = 0
        for f in direct_files:
            ftoks = set(_tokenize_hint(f.stem))
            f_overlap = hint_tokens & ftoks
            if f_overlap:
                file_hit_count += 1
                matched.extend(sorted(f"file:{f.name}:{t}" for t in f_overlap))
            if exts and f.suffix.lower() in exts:
                ext_hit_count += 1

        if file_hit_count > 0:
            score += min(0.55, 0.22 * file_hit_count)
        if ext_hit_count > 0:
            score += min(0.25, 0.08 * ext_hit_count)

        if score > 0:
            scored.append(
                FolderCandidate(
                    path=str(folder),
                    score=round(min(1.0, score), 3),
                    matched_hints=matched[:8],
                    file_count=len(direct_files),
                )
            )

    scored.sort(key=lambda c: (-c.score, -c.file_count, c.path))
    needs_confirmation = False
    if len(scored) == 0:
        needs_confirmation = True
    elif len(scored) >= 2 and (scored[0].score - scored[1].score) <= ambiguity_margin:
        needs_confirmation = True
    elif scored[0].score < 0.7:
        # Renamed folder matched by contents — confirm with the user rather than silently switching!
        needs_confirmation = True

    return {
        "role": role_name,
        "candidates": [c.to_dict() for c in scored[:5]],
        "best_match": scored[0].to_dict() if scored else None,
        "needs_confirmation": needs_confirmation,
    }


def check_step_preconditions(
    step: dict[str, Any],
    sandbox: PathSandbox,
    *,
    fallback_hints: list[str] | None = None,
) -> dict[str, Any]:
    """Verify required folder/file preconditions exist before executing a step (never invents missing files)."""
    params = step.get("params", {})
    missing_refs: list[str] = []
    ref_to_check = params.get("folder") or params.get("source_folder") or params.get("path")
    if isinstance(ref_to_check, str) and ref_to_check.startswith("{"):
        try:
            resolved = sandbox.resolve_role_ref(ref_to_check)
            if not resolved.exists():
                missing_refs.append(ref_to_check)
        except SandboxError:
            missing_refs.append(ref_to_check)

    if not missing_refs:
        return {"ok": True, "missing": [], "suggestions": []}

    role_name = missing_refs[0].strip("{}").split("/")[0]
    ranked = rank_folder_candidates(
        list(sandbox.allowed_roots),
        role_name=role_name,
        hints=fallback_hints or [role_name],
    )
    return {
        "ok": False,
        "missing": missing_refs,
        "suggestions": ranked["candidates"],
        "needs_confirmation": ranked["needs_confirmation"],
    }


def read_document_snippet(path: Path, *, max_chars: int = 1200) -> str:
    """Extract bounded plain text from txt/md/py/pdf/docx/pptx (graceful if optional lib missing)."""
    ext = path.suffix.lower()
    if ext in {".txt", ".md", ".py", ".csv", ".json"}:
        return path.read_text(encoding="utf-8", errors="replace")[:max_chars]
    if ext == ".pdf":
        try:
            from pypdf import PdfReader

            reader = PdfReader(str(path))
            chunks = [page.extract_text() or "" for page in reader.pages[:3]]
            return "\n".join(chunks)[:max_chars]
        except Exception:
            return ""
    if ext == ".docx":
        try:
            from docx import Document

            doc = Document(str(path))
            return "\n".join(p.text for p in doc.paragraphs[:40])[:max_chars]
        except Exception:
            return ""
    if ext == ".pptx":
        try:
            from pptx import Presentation  # type: ignore[import-not-found]

            prs = Presentation(str(path))
            texts: list[str] = []
            for slide in prs.slides[:5]:
                for shape in slide.shapes:
                    if hasattr(shape, "text"):
                        texts.append(shape.text)
            return "\n".join(texts)[:max_chars]
        except Exception:
            return ""
    return ""
