"""Settings and the app data folder."""
from __future__ import annotations

import json
import os
import sys
from dataclasses import asdict, dataclass, fields
from pathlib import Path


def app_home() -> Path:
    """%APPDATA%\\RecallForge on Windows, ~/.recallforge elsewhere (override: RECALLFORGE_HOME)."""
    if os.environ.get("RECALLFORGE_HOME"):
        p = Path(os.environ["RECALLFORGE_HOME"])
    elif sys.platform == "win32" and os.environ.get("APPDATA"):
        p = Path(os.environ["APPDATA"]) / "RecallForge"
    else:
        p = Path.home() / ".recallforge"
    p.mkdir(parents=True, exist_ok=True)
    return p


def resource_dir() -> Path:
    """Folder that holds ``samples/`` and ``eval/``: the repo root, or the PyInstaller bundle."""
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parents[2]


@dataclass
class Settings:
    desired_retention: float = 0.90
    maximum_interval: int = 36500        # days
    new_per_day: int = 20
    reviews_per_day: int = 400
    learning_steps: str = "1m 10m"
    relearning_steps: str = "10m"
    day_starts_hour: int = 4             # like Anki: a "day" starts at 4 am local time
    show_intervals: bool = True
    # card generation
    provider: str = "offline"            # offline | ollama | openai | anthropic | openai_compat
    model: str = ""
    base_url: str = ""
    api_key: str = ""
    temperature: float = 0.3
    cards_per_chunk: int = 6

    @classmethod
    def load(cls, path: Path) -> Settings:
        if path.exists():
            try:
                d = json.loads(path.read_text(encoding="utf-8"))
                names = {f.name for f in fields(cls)}
                return cls(**{k: v for k, v in d.items() if k in names})
            except (ValueError, TypeError):
                pass
        return cls()

    def save(self, path: Path) -> None:
        path.write_text(json.dumps(asdict(self), indent=2), encoding="utf-8")
