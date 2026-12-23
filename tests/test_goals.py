"""Small checks on goal rules and settings (no FoodGO, no AI)."""

from datetime import datetime, timezone

from robot.goals import ORDER_DAR_LELLA
from robot.settings import load_settings


def utc(h, m):  # Tunis is UTC+1 all year
    return datetime(2026, 12, 23, h, m, tzinfo=timezone.utc)


def test_goal_can_run_at_lunch_time():
    assert ORDER_DAR_LELLA.skip_reason(utc(11, 0)) is None


def test_goal_is_skipped_near_dar_lella_closing():
    # 22:25 UTC = 23:25 in Tunis, five minutes before the deadline
    assert ORDER_DAR_LELLA.skip_reason(utc(22, 25)) is not None


def test_goal_is_skipped_after_closing():
    assert ORDER_DAR_LELLA.skip_reason(utc(22, 45)) is not None


def test_test_database_lives_in_the_robot_repo():
    s = load_settings()
    assert s.db_path.is_absolute()
    assert s.root in s.db_path.parents
    assert s.foodgo_dir not in s.db_path.parents


def test_task_names_only_the_local_site():
    task = ORDER_DAR_LELLA.task(load_settings())
    assert "http://localhost:3001" in task


def test_task_asks_for_real_mouse_and_keyboard():
    task = ORDER_DAR_LELLA.task(load_settings())
    for helper in ("click_at_xy", "type_text", "press_key", "scroll"):
        assert helper in task
    assert "READING the page only" in task
