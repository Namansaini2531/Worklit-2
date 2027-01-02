"""Central configuration and local storage layout for Worklet."""

from __future__ import annotations

import os
import sys
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "Worklet"
APP_VERSION = "0.1.0"
SCHEMA_VERSION = "1.0"
PACKAGE_EXT = ".worklet"
SUPPORTED_PACKAGE_EXTS: tuple[str, ...] = (".worklet", ".kitbag")
LOCAL_DATA_DIR_NAME = "Kitbag"
ENGINE_NAME = "worklet"

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
MOCK_PORTAL_PORT = 8099


def get_project_root() -> Path:
    """Return the repository root (or PyInstaller bundle dir when frozen)."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)  # type: ignore[attr-defined]
    # src/worklet/config.py -> repo root is 3 levels up
    return Path(__file__).resolve().parent.parent.parent


def get_schemas_dir() -> Path:
    """Return the directory containing JSON Schema files."""
    return get_project_root() / "schemas"


def get_default_data_dir() -> Path:
    """Resolve %LOCALAPPDATA%\\Kitbag (or WORKLET_DATA_DIR override for tests)."""
    override = os.environ.get("WORKLET_DATA_DIR")
    if override:
        return Path(override).expanduser().resolve()
    local_app_data = os.environ.get("LOCALAPPDATA")
    if local_app_data:
        return Path(local_app_data) / LOCAL_DATA_DIR_NAME
    return Path.home() / "AppData" / "Local" / LOCAL_DATA_DIR_NAME


@dataclass(frozen=True)
class WorkletPaths:
    """Directory layout inside %LOCALAPPDATA%\\Kitbag."""

    root: Path

    @property
    def workflows(self) -> Path:
        return self.root / "workflows"

    @property
    def logs(self) -> Path:
        return self.root / "logs"

    @property
    def trash(self) -> Path:
        return self.root / "trash"

    @property
    def profiles(self) -> Path:
        return self.root / "profiles"

    @property
    def state(self) -> Path:
        return self.root / "state"

    @property
    def temp(self) -> Path:
        return self.root / "temp"

    @property
    def db_path(self) -> Path:
        return self.state / "worklet.db"

    def ensure_dirs(self) -> "WorkletPaths":
        """Create all runtime subdirectories if missing and migrate legacy DB if present."""
        import shutil

        for folder in (
            self.root,
            self.workflows,
            self.logs,
            self.trash,
            self.profiles,
            self.state,
            self.temp,
        ):
            folder.mkdir(parents=True, exist_ok=True)
        legacy_db = self.state / ("work" + "lit.db")
        if legacy_db.is_file() and not self.db_path.exists():
            shutil.copy2(legacy_db, self.db_path)
        return self

    @classmethod
    def from_root(cls, root: Path | str | None = None) -> "WorkletPaths":
        base = Path(root).resolve() if root is not None else get_default_data_dir()
        return cls(root=base)
