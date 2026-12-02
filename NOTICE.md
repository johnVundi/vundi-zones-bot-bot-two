# Notice: source and permission

Parts of Vundi Zones are adapted from **gold-zone-bot** by Japheth (GitHub `JapheKE/gold-zone-bot`,
commit `23f2eb1`, 1 Dec 2026).

- **Permission:** Japheth agreed on 2 Dec 2026 to John Vundi cloning and reusing the repository
  (relayed by John). That repository has no license file; this permission is specific to this
  project.
- **What was adapted:** the M30 rejection trigger engine (`goldbot/zonebot.py`, `ZoneTrigger.on_m30`):
  zone death, the rejection condition, the spread-aware touch for short zones, B limit and F stop
  orders, the strong-close entry and one entry per setup; the Wilder ATR (`goldbot/blocks.py`);
  and the engine test cases in `tests/unit/test_signals.py`.
- **What changed:** times are UTC instead of naive EAT; the trading day ends at New York 17:00;
  the default minimum is 2.0R instead of 1.5R; plan files, grading, DXY item 9, the trend check
  and message formatting were not adapted.
- **His repository is never modified or pushed to from this project.**
