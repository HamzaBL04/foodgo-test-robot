"""The judge must say PASS for a correct order and FAIL for everything else.
No browser and no AI here: orders are placed through FoodGO's own HTTP API.
"""

from datetime import datetime, timezone

import pytest

from robot.goals import ORDER_DAR_LELLA, YASMINE_PHONE
from robot.oracle import snapshot_order_ids, verify_one_cash_order

from api_helpers import menu_item_ids, place_order, restaurant_id, sign_in

pytestmark = pytest.mark.skipif(
    ORDER_DAR_LELLA.skip_reason(datetime.now(timezone.utc)) is not None,
    reason="Dar Lella is (almost) closed in Tunis time; orders would be refused",
)


def judge(settings, before):
    return verify_one_cash_order(settings.db_path, before, phone=YASMINE_PHONE, restaurant="Dar Lella")


@pytest.fixture()
def yasmine(foodgo, settings):
    base = settings.base_url
    token = sign_in(base, YASMINE_PHONE)
    rid = restaurant_id(base, token, "Dar Lella")
    return base, token, rid, menu_item_ids(base, token, rid)


def test_correct_cash_order_passes(foodgo, settings, yasmine):
    base, token, rid, items = yasmine
    before = snapshot_order_ids(settings.db_path)
    status, body = place_order(base, token, rid, [(items[0], 1)], "CASH_ON_DELIVERY")
    assert status == 201, body
    verdict = judge(settings, before)
    assert verdict.passed, verdict.summary()


def test_no_new_order_fails(foodgo, settings):
    # Old orders from the seed's history must never count.
    verdict = judge(settings, snapshot_order_ids(settings.db_path))
    assert not verdict.passed
    assert "exactly one new order" in verdict.checks[0].name


def test_paying_online_fails(foodgo, settings, yasmine):
    base, token, rid, items = yasmine
    before = snapshot_order_ids(settings.db_path)
    status, body = place_order(base, token, rid, [(items[0], 1)], "E_PAYMENT")
    assert status == 201, body
    verdict = judge(settings, before)
    assert not verdict.passed
    assert "paid cash on delivery" in [c.name for c in verdict.checks if not c.passed]


def test_two_of_the_same_dish_fails(foodgo, settings, yasmine):
    base, token, rid, items = yasmine
    before = snapshot_order_ids(settings.db_path)
    status, body = place_order(base, token, rid, [(items[0], 2)], "CASH_ON_DELIVERY")
    assert status == 201, body
    assert not judge(settings, before).passed


def test_two_different_dishes_fails(foodgo, settings, yasmine):
    base, token, rid, items = yasmine
    before = snapshot_order_ids(settings.db_path)
    status, body = place_order(base, token, rid, [(items[0], 1), (items[1], 1)], "CASH_ON_DELIVERY")
    assert status == 201, body
    assert not judge(settings, before).passed


def test_a_double_submit_fails(foodgo, settings, yasmine):
    base, token, rid, items = yasmine
    before = snapshot_order_ids(settings.db_path)
    for _ in range(2):
        assert place_order(base, token, rid, [(items[0], 1)], "CASH_ON_DELIVERY")[0] == 201
    assert not judge(settings, before).passed


def test_wrong_customer_fails(foodgo, settings):
    base = settings.base_url
    omar = "+21698333444"  # a different demo customer
    token = sign_in(base, omar)
    from api_helpers import call

    _, data = call(base, "GET", "/customer/restaurants", token=token)
    if not data["restaurants"]:
        pytest.skip("Omar has no restaurant in the demo data")
    rid = data["restaurants"][0]["restaurantId"]
    before = snapshot_order_ids(settings.db_path)
    status, body = place_order(base, token, rid, [(menu_item_ids(base, token, rid)[0], 1)], "CASH_ON_DELIVERY")
    if status != 201:
        pytest.skip(f"order refused for the other customer: {body}")
    assert not judge(settings, before).passed
