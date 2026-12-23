import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from robot.foodgo_server import FoodGoServer, foodgo_is_untouched  # noqa: E402
from robot.settings import load_settings  # noqa: E402


@pytest.fixture(scope="session")
def settings():
    return load_settings()


@pytest.fixture(scope="module")
def foodgo(settings, tmp_path_factory):
    """A freshly seeded FoodGO on the test database; stopped afterwards."""
    server = FoodGoServer(settings, log_path=tmp_path_factory.mktemp("log") / "foodgo.log")
    with server.fresh():
        yield server
    assert foodgo_is_untouched(settings) == [], "FoodGO folder was modified"
