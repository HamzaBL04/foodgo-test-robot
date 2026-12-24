"""Settings: read from .env and the environment, with safe defaults.

This file only *loads* the key into the process. It never prints it or writes it anywhere.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent

# Load .env first, then force telemetry off before browser-use is imported anywhere.
load_dotenv(ROOT / ".env")
os.environ.setdefault("ANONYMIZED_TELEMETRY", "false")


@dataclass(frozen=True)
class Settings:
    root: Path
    foodgo_dir: Path
    port: int
    db_path: Path  # absolute: a relative path would land inside the FoodGO folder
    runs_dir: Path
    model: str
    max_steps: int
    time_limit_s: int
    cost_limit_usd: float
    max_requests_per_minute: int  # calls to the model, retries included; 0 = no pacing
    headless: bool

    @property
    def base_url(self) -> str:
        return f"http://localhost:{self.port}"

    @property
    def has_api_key(self) -> bool:
        return bool(os.environ.get("GOOGLE_API_KEY") or os.environ.get("GEMINI_API_KEY"))


def load_settings() -> Settings:
    foodgo_dir = Path(os.environ.get("FOODGO_DIR", "../foodgo"))
    if not foodgo_dir.is_absolute():
        foodgo_dir = ROOT / foodgo_dir
    return Settings(
        root=ROOT,
        foodgo_dir=foodgo_dir.resolve(),
        port=int(os.environ.get("FOODGO_PORT", "3001")),
        db_path=(ROOT / "test-data" / "foodgo-test.db").resolve(),
        runs_dir=(ROOT / "runs").resolve(),
        model=os.environ.get("GEMINI_MODEL", "gemini-3.5-flash"),
        max_steps=int(os.environ.get("MAX_STEPS", "30")),
        time_limit_s=int(os.environ.get("TIME_LIMIT_SECONDS", "300")),
        cost_limit_usd=float(os.environ.get("COST_LIMIT_USD", "0.50")),
        max_requests_per_minute=int(os.environ.get("MAX_REQUESTS_PER_MINUTE") or "12"),
        headless=os.environ.get("HEADLESS", "0") == "1",
    )
