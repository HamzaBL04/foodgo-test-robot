"""The judge. Success is decided here, from the FoodGO database, never from what the agent says.

The database is opened read-only. Before the run we remember which orders already exist
(the seed creates four weeks of history); afterwards only orders that are NEW count.
"""

from __future__ import annotations

import sqlite3
from dataclasses import asdict, dataclass, field
from pathlib import Path


@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""


@dataclass
class Verdict:
    passed: bool
    checks: list[Check] = field(default_factory=list)
    new_orders: int | None = None  # how many orders appeared during the run

    def to_dict(self) -> dict:
        return {"passed": self.passed, "new_orders": self.new_orders, "checks": [asdict(c) for c in self.checks]}

    def summary(self) -> str:
        return "\n".join(f"[{'PASS' if c.passed else 'FAIL'}] {c.name}: {c.detail}" for c in self.checks)


def open_readonly(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(f"{Path(db_path).resolve().as_uri()}?mode=ro", uri=True, timeout=10)
    conn.row_factory = sqlite3.Row
    return conn


def snapshot_order_ids(db_path: Path) -> set[str]:
    """Every order that exists right now."""
    conn = open_readonly(db_path)
    try:
        return {r["order_id"] for r in conn.execute("SELECT order_id FROM orders")}
    finally:
        conn.close()


def verify_one_cash_order(db_path: Path, before: set[str], *, phone: str, restaurant: str) -> Verdict:
    """Passes only if exactly ONE new order exists and it is: this customer, this restaurant,
    one dish (one line, quantity 1), paid cash on delivery, with a total that matches the dish price."""
    checks: list[Check] = []

    def add(name: str, ok: bool, detail: str = "") -> bool:
        checks.append(Check(name, bool(ok), detail))
        return bool(ok)

    conn = open_readonly(db_path)
    try:
        new = [r for r in conn.execute("SELECT * FROM orders ORDER BY created_at") if r["order_id"] not in before]
        if not add("exactly one new order in the whole database", len(new) == 1, f"{len(new)} new order(s)"):
            return Verdict(False, checks, new_orders=len(new))
        order = new[0]
        oid = order["order_id"]

        who = conn.execute(
            "SELECT c.phone_number, c.full_name FROM customer c WHERE c.customer_id = ?", (order["customer_id"],)
        ).fetchone()
        add("customer is the expected person", who and who["phone_number"] == phone,
            f"{who['full_name']} {who['phone_number']}" if who else "unknown customer")

        rest = conn.execute(
            "SELECT name FROM restaurant WHERE restaurant_id = ?", (order["restaurant_id"],)
        ).fetchone()
        add("restaurant is the expected one", rest and rest["name"] == restaurant, rest["name"] if rest else "unknown")

        add("order status is SUBMITTED", order["status"] == "SUBMITTED", order["status"])

        items = conn.execute("SELECT * FROM order_item WHERE order_id = ?", (oid,)).fetchall()
        add("exactly one dish, quantity 1", len(items) == 1 and items[0]["quantity"] == 1,
            ", ".join(f"{i['quantity']} x {i['name_snapshot']}" for i in items) or "no items")

        if items:
            owner = conn.execute(
                "SELECT restaurant_id FROM menu_item WHERE menu_item_id = ?", (items[0]["menu_item_id"],)
            ).fetchone()
            add("the dish is on that restaurant's menu", owner and owner["restaurant_id"] == order["restaurant_id"])
            expected_total = sum(i["quantity"] * i["unit_price_millimes"] for i in items)
            add("order total matches the dish price", order["total_millimes"] == expected_total,
                f"total {order['total_millimes']} vs items {expected_total} (millimes)")

        pays = conn.execute("SELECT * FROM payment WHERE order_id = ?", (oid,)).fetchall()
        add("paid cash on delivery", len(pays) == 1 and pays[0]["method"] == "CASH_ON_DELIVERY"
            and order["payment_method"] == "CASH_ON_DELIVERY",
            f"order says {order['payment_method']}; payment rows: {[p['method'] for p in pays]}")
        if pays:
            add("payment amount matches the order total", pays[0]["amount_millimes"] == order["total_millimes"],
                f"{pays[0]['amount_millimes']} vs {order['total_millimes']}")
    finally:
        conn.close()
    return Verdict(all(c.passed for c in checks), checks, new_orders=len(new))
