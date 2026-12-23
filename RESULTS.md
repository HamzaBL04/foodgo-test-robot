# Results

Goal `order_dar_lella`: sign in as Yasmine, order one dish from Dar Lella, pay cash.
PASS and FAIL come from the FoodGO database. "Human-like" is a separate check: did the agent use only a real mouse and keyboard?

## Before: JavaScript clicks allowed

**3 of 4 runs passed, 0 of those 3 human-like.**

| Date (UTC) | Model | Result | Steps | Time | Cost | Human-like | Steps that acted through JavaScript |
|---|---|---|---|---|---|---|---|
| 2026-12-23 15:37 | gemini-3.5-flash | SKIPPED | – | – | – | – | – |
| 2026-12-23 15:56 | gemini-3.5-flash | FAIL | 15 | 784.8 s | $0.0574 | yes | none |
| 2026-12-23 16:13 | gemini-3.5-flash-lite | PASS | 15 | 135.0 s | $0.0226 | no | 5, 6, 7, 8, 10, 11, 12, 13, 14 |
| 2026-12-23 16:17 | gemini-3.5-flash-lite | PASS | 17 | 171.4 s | $0.0282 | no | 5, 6, 7, 8, 12, 13, 14 |
| 2026-12-23 16:20 | gemini-3.5-flash-lite | PASS | 10 | 94.9 s | $0.0147 | no | 2, 3, 5, 6, 7, 8, 9 |

- **Why 15:56 failed:** Google's free daily quota ran out (error 429, limit of 20 requests per day), so the agent stopped before placing an order. The database showed 0 new orders. Its clicks were real mouse clicks, so clicking was not the reason.
- **Why 15:37 is not counted:** there was no Google key yet, so the agent never ran.
- **What the 3 passes prove:** FoodGO accepts the order. They do not prove that a customer can click every button, because a hidden or covered button still "works" when JavaScript clicks it.

The last two columns were added afterwards by running the checker (`robot/human_check.py`) on the saved steps of these runs. Their `run.json` files were not changed.
