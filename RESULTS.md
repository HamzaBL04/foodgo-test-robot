# Results

Goal `order_dar_lella`: sign in as Yasmine, order one dish from Dar Lella, pay cash.
PASS and FAIL come from the FoodGO database. "Human-like" is a separate check: did the agent use only a real mouse and keyboard?
ERROR means the model provider (Google) failed before any order was placed, so the run says nothing about the robot or FoodGO.
A run is "completed" when it ended in PASS or FAIL. ERROR and SKIPPED runs are shown but are not part of the pass rate.

| | Passed, out of completed runs | Runs that ended in ERROR | Human-like, out of the passes |
|---|---|---|---|
| Before: JavaScript clicks allowed | 3 of 3 | 1 (plus 1 SKIPPED), see the doubt about 15:56 below | 0 of 3 |
| After: real mouse and keyboard only | 1 of 1 | 2 | 1 of 1 |

**One completed run is too few to speak of a success rate for "After".** More runs are needed.

## Before: JavaScript clicks allowed

**3 of 3 completed runs passed, 0 of those 3 human-like. 1 run ended in ERROR, 1 was SKIPPED.**

| Date (UTC) | Model | Result | Steps | Time | Cost | Human-like | Steps that acted through JavaScript |
|---|---|---|---|---|---|---|---|
| 2026-12-23 15:37 | gemini-3.5-flash | SKIPPED | – | – | – | – | – |
| 2026-12-23 15:56 | gemini-3.5-flash | ERROR | 15 | 784.8 s | $0.0574 | yes | none |
| 2026-12-23 16:13 | gemini-3.5-flash-lite | PASS | 15 | 135.0 s | $0.0226 | no | 5, 6, 7, 8, 10, 11, 12, 13, 14 |
| 2026-12-23 16:17 | gemini-3.5-flash-lite | PASS | 17 | 171.4 s | $0.0282 | no | 5, 6, 7, 8, 12, 13, 14 |
| 2026-12-23 16:20 | gemini-3.5-flash-lite | PASS | 10 | 94.9 s | $0.0147 | no | 2, 3, 5, 6, 7, 8, 9 |

- **Why 15:56 is an ERROR:** Google's free daily quota ran out (error 429, limit of 20 requests per day), so the agent stopped before placing an order. The database showed 0 new orders.
- **Doubt about 15:56:** it probably ran out of time as well. Judging by file times, the agent worked for about 778 seconds, and browser-use cuts it off at about 774. By our rule a time limit is a FAIL, which would make "Before" 3 of 4 completed runs passed and 0 ERROR. The saved `run.json` does not record the agent's own time, so this cannot be proven, and the table shows what the rule gives on the saved facts. New runs save `agent_seconds` and `time_limit_hit`.
- **Why 15:37 is not counted:** there was no Google key yet, so the agent never ran.
- **What the 3 passes prove:** FoodGO accepts the order. They do not prove that a customer can click every button, because a hidden or covered button still "works" when JavaScript clicks it.

The last two columns were added afterwards by running the checker (`robot/human_check.py`) on the saved steps of these runs.

## After: real mouse and keyboard only

**1 of 1 completed run passed, and it was human-like. 2 runs ended in ERROR.**

| Date (UTC) | Model | Result | Steps | Time | Cost | Human-like | Steps that acted through JavaScript |
|---|---|---|---|---|---|---|---|
| 2026-12-23 16:57 | gemini-3.5-flash-lite | PASS | 21 | 237.5 s | $0.0332 | yes | none |
| 2026-12-23 17:01 | gemini-3.5-flash-lite | ERROR | 30 | 168.9 s | $0.0396 | yes | none |
| 2026-12-23 17:03 | gemini-3.5-flash-lite | ERROR | 11 | 128.4 s | $0.0160 | yes | none |

- **Why 17:01 and 17:03 are ERRORs:** Google answered 503, "This model is currently experiencing high demand". The database showed 0 new orders in both runs.
- **What an ERROR does not tell us:** whether the robot would have placed the order. The 17:01 run was already at step 30 without one.

## How the results were decided

Every PASS and ERROR in both tables comes from the fixed rule in `robot/outcome.py`, run on the saved `run.json` files. ERROR was added after these runs, so the `run.json` files of 15:56, 17:01 and 17:03 still say `FAIL`. They were not edited.
