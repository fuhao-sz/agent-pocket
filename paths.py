"""Per-user defaults, with opt-in overrides and compatibility with existing installations."""
import os
from pathlib import Path

VERSION="2.6.0"
BASE=Path(os.getenv("LOCALAPPDATA") or Path.home())/"AgentPocket"
LEGACY=Path("D:/AgentPocket/data")
DATA=Path(os.getenv("POCKET_DATA") or (LEGACY if (LEGACY/"devices.json").is_file() else BASE/"data")).resolve()
old_work=Path("D:/CodexWork")
WORK=Path(os.getenv("POCKET_WORK") or (old_work if (old_work/"Build/AgentPocket").is_dir() else BASE/"work")).resolve()
BUILD=WORK/"Build/AgentPocket"
RELEASE=WORK/"Releases/AgentPocket"/VERSION.rsplit(".",1)[0]
INSTALLER=Path(os.getenv("POCKET_INSTALLER") or RELEASE/"AgentPocket-Windows-x64.zip").resolve()
