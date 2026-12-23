"""Place orders through FoodGO's HTTP API (no browser, no AI) to prove the judge works."""

from __future__ import annotations

import json
import urllib.error
import urllib.request


def call(base: str, method: str, path: str, body: dict | None = None, token: str | None = None):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(
        base + "/api/v1" + path, method=method, headers=headers, data=json.dumps(body).encode() if body else None
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def sign_in(base: str, phone: str) -> str:
    status, otp = call(base, "POST", "/auth/otp/request", {"phoneNumber": phone})
    assert status == 201, otp
    status, session = call(base, "POST", "/auth/otp/verify", {"challengeId": otp["challengeId"], "code": otp["demoCode"]})
    assert status == 200, session
    return session["token"]


def restaurant_id(base: str, token: str, name: str) -> str:
    _, data = call(base, "GET", "/customer/restaurants", token=token)
    return next(r["restaurantId"] for r in data["restaurants"] if r["name"] == name)


def menu_item_ids(base: str, token: str, rid: str) -> list[str]:
    _, data = call(base, "GET", f"/customer/restaurants/{rid}/menu", token=token)
    return [i["menuItemId"] for i in data["items"] if i.get("available", True)]


def place_order(base: str, token: str, rid: str, lines: list[tuple[str, int]], method: str):
    return call(
        base,
        "POST",
        "/customer/orders",
        {"restaurantId": rid, "items": [{"menuItemId": m, "quantity": q} for m, q in lines], "paymentMethod": method},
        token,
    )
