"""Trigger engine. The first tests are ported from Japheth's tests/test_zonebot.py (commit
23f2eb1) with his permission, his EAT times converted to UTC through eat()."""

import pandas as pd
import pytest

from vundi_zones.news import Calendar, Event
from vundi_zones.signals import SignalRules, ZoneTrigger
from vundi_zones.zones import Zone

JAPHETH = SignalRules(min_r=1.5)  # his playbook minimum, to check the port is faithful


def eat(h, m=0):
    """A 20 Nov 2026 EAT clock time, as the UTC timestamp the bot uses."""
    return pd.Timestamp(2026, 11, 20, h, m) - pd.Timedelta(hours=3)


def short_zone(**kw):
    base = dict(
        id="S1",
        instrument="XAUUSD",
        side="short",
        near=3573.47,
        far=3590.57,
        stop=3593.79,
        main=3514.56,
        valid_from=eat(9, 46),
    )
    base.update(kw)
    return Zone(**base)


def long_zone(**kw):
    base = dict(
        id="L1",
        instrument="XAUUSD",
        side="long",
        near=3525.99,
        far=3514.56,
        stop=3511.34,
        main=3565.84,
        valid_from=eat(9, 46),
    )
    base.update(kw)
    return Zone(**base)


def test_t14_condition_and_levels():
    s = ZoneTrigger("XAUUSD", [short_zone()], JAPHETH).on_m30(eat(11), 3575.42, 3541.32, 3568.30, 32.2)
    assert len(s) == 1
    s = s[0]
    assert s.tradable and s.b_entry == 3573.47 and s.stop == 3593.79
    assert s.f_entry == pytest.approx(3541.22)
    assert s.b_r == pytest.approx((3573.47 - 3514.56) / (3593.79 - 3573.47))
    assert s.expiry == eat(13)


def test_no_signal_without_test_or_without_rejection():
    eng = ZoneTrigger("XAUUSD", [short_zone()], JAPHETH)
    assert eng.on_m30(eat(10), 3570.0, 3550.0, 3560.0, 30) == []
    assert eng.on_m30(eat(10, 30), 3580.0, 3560.0, 3576.0, 30) == []


def test_default_stop_is_far_plus_atr():
    s = ZoneTrigger("XAUUSD", [short_zone(stop=None)], JAPHETH).on_m30(eat(11), 3575, 3560, 3568, 30.0)[0]
    assert s.stop == pytest.approx(3590.57 + 3.0)


def test_long_zone_mirror():
    s = ZoneTrigger("XAUUSD", [long_zone()], JAPHETH).on_m30(eat(12), 3540, 3522, 3530, 30)[0]
    assert s.b_entry == 3525.99 and s.f_entry == pytest.approx(3540.10)
    assert s.b_r == pytest.approx((3565.84 - 3525.99) / (3525.99 - 3511.34))


def test_zone_death_rules():
    z = short_zone()
    eng = ZoneTrigger("XAUUSD", [z], JAPHETH)
    eng.on_m30(eat(10), 3595, 3585, 3591.0, 32)
    assert z.dead_at is None and z.beyond_run == 1
    eng.on_m30(eat(10, 30), 3595, 3585, 3589.0, 32)
    assert z.beyond_run == 0
    eng.on_m30(eat(11), 3595, 3585, 3591.0, 32)
    eng.on_m30(eat(11, 30), 3595, 3585, 3592.0, 32)
    assert z.dead_at == eat(11, 30)
    assert eng.on_m30(eat(12), 3576, 3560, 3568, 32) == []
    z2 = short_zone()
    ZoneTrigger("XAUUSD", [z2], JAPHETH).on_m30(eat(10), 3600, 3585, 3590.57 + 8.1, 32)
    assert z2.dead_at == eat(10)


def test_one_entry_per_setup_and_rearm():
    z = short_zone()
    eng = ZoneTrigger("XAUUSD", [z], JAPHETH)
    assert len(eng.on_m30(eat(11), 3575, 3560, 3568, 32)) == 1
    assert eng.on_m30(eat(12, 30), 3576, 3560, 3572, 32) == []
    assert len(eng.on_m30(eat(13, 30), 3576, 3560, 3572, 32)) == 1
    eng.filled(z)
    assert eng.on_m30(eat(16), 3576, 3560, 3572, 32) == []


def test_min_r_skip_and_entry_window():
    s = ZoneTrigger("XAUUSD", [short_zone(main=3560.0)], JAPHETH).on_m30(eat(11), 3575, 3565, 3568, 32)[0]
    assert not s.b_ok and not s.f_ok and not s.tradable

    def gu():
        return Zone(
            id="S1",
            instrument="GBPUSD",
            side="short",
            near=1.31203,
            far=1.31318,
            stop=1.3133,
            main=1.3090,
            valid_from=eat(1) - pd.Timedelta(days=1),
        )

    for t, inside in [(eat(22, 30), False), (eat(1, 30), False), (eat(4, 30), True)]:
        s = ZoneTrigger("GBPUSD", [gu()], JAPHETH).on_m30(t, 1.3121, 1.3110, 1.3115, 0.001)[0]
        assert (s.blocked is None) == inside


def test_expiry_cut_by_news_and_cutoff():
    cal = Calendar([Event(eat(12), "USD", "CPI")])  # blackout from 11:30 EAT
    s = ZoneTrigger("XAUUSD", [short_zone()], JAPHETH, cal).on_m30(eat(11), 3575, 3560, 3568, 32)[0]
    assert s.expiry == eat(11, 30) and s.expiry_reason == "news blackout"
    s = ZoneTrigger("XAUUSD", [short_zone()], JAPHETH).on_m30(eat(21), 3575, 3560, 3568, 32)[0]
    assert s.expiry == eat(22) and s.expiry_reason == "cutoff"


def test_news_blackout_blocks_entry():
    cal = Calendar([Event(eat(11, 15), "USD", "NFP")])
    s = ZoneTrigger("XAUUSD", [short_zone()], JAPHETH, cal).on_m30(eat(11), 3575, 3560, 3568, 32)[0]
    assert s.blocked.startswith("news blackout") and not s.tradable
    cal = Calendar([Event(eat(11, 15), "EUR", "ECB")])  # EUR news does not block gold
    s = ZoneTrigger("XAUUSD", [short_zone()], JAPHETH, cal).on_m30(eat(11), 3575, 3560, 3568, 32)[0]
    assert s.blocked is None


def test_strong_rejection_close_entry():
    z = short_zone()
    eng = ZoneTrigger("XAUUSD", [z], JAPHETH)
    s = eng.on_m30(eat(11), 3575, 3560, 3566.0, 20.0)[0]
    assert s.strong and s.strong_price == pytest.approx(3567.47) and s.mode == "close"
    assert s.c_r == pytest.approx((3566.0 - 3514.56) / (3593.79 - 3566.0))
    assert s.tradable and z.spent
    assert eng.on_m30(eat(14), 3575, 3560, 3566.0, 20.0) == []


def test_normal_rejection_just_short_of_strong():
    z = short_zone()
    s = ZoneTrigger("XAUUSD", [z], JAPHETH).on_m30(eat(11), 3575, 3560, 3567.48, 20.0)[0]
    assert not s.strong and s.mode == "limit" and not z.spent


def test_long_strong_close_and_r_fallback():
    s = ZoneTrigger("XAUUSD", [long_zone(main=3600.0)], JAPHETH).on_m30(eat(12), 3540, 3522, 3535.0, 20.0)[0]
    assert s.mode == "close" and s.strong_price == pytest.approx(3531.99)
    s = ZoneTrigger("XAUUSD", [long_zone(main=3560.0)], JAPHETH).on_m30(eat(12), 3540, 3522, 3535.0, 20.0)[0]
    assert s.strong and not s.c_ok and s.mode == "limit" and s.b_ok and s.tradable
    assert any("B/F instead" in n for n in s.notes)


def test_spread_aware_touch_for_shorts_only():
    """30 Nov GBPUSD case: bid high 1.30913 is 0.3 pip under the 1.30916 near edge; the
    ask (~1.30930) reached it and the M30 closed 1.30830 -> a signal, with a note."""

    def gu_short():
        return Zone(
            id="S1", instrument="GBPUSD", side="short", near=1.30916, far=1.30966, stop=1.30976, main=1.30735
        )

    t = pd.Timestamp("2026-11-30 09:30")
    s = ZoneTrigger("GBPUSD", [gu_short()], JAPHETH).on_m30(
        t, 1.30913, 1.30750, 1.30830, 0.0012, ask_high=1.30930
    )
    assert len(s) == 1 and any(n.startswith("touched on ask only") for n in s[0].notes)
    assert ZoneTrigger("GBPUSD", [gu_short()], JAPHETH).on_m30(t, 1.30913, 1.30750, 1.30830, 0.0012) == []
    off = SignalRules(min_r=1.5, spread_touch=False)
    assert (
        ZoneTrigger("GBPUSD", [gu_short()], off).on_m30(
            t, 1.30913, 1.30750, 1.30830, 0.0012, ask_high=1.30930
        )
        == []
    )
    lz = Zone(id="L1", instrument="GBPUSD", side="long", near=1.30745, far=1.30700, stop=1.30690, main=1.3100)
    assert (
        ZoneTrigger("GBPUSD", [lz], JAPHETH).on_m30(t, 1.3080, 1.30747, 1.3078, 0.0012, ask_high=1.30760)
        == []
    )


# ---- Bot 2's own rules
def test_default_minimum_is_two_r():
    assert SignalRules().min_r == 2.0
    z = short_zone(main=3573.47 - 1.8 * (3593.79 - 3573.47))  # 1.8R from B
    s = ZoneTrigger("XAUUSD", [z]).on_m30(eat(11), 3575, 3560, 3568, 32)[0]
    assert s.b_r == pytest.approx(1.8) and not s.b_ok
    s = ZoneTrigger("XAUUSD", [short_zone()]).on_m30(eat(11), 3575, 3560, 3568, 32)[0]
    assert s.b_ok  # 2.9R


def test_zone_rejects_far_edge_on_wrong_side():
    with pytest.raises(ValueError):
        Zone(id="X", instrument="XAUUSD", side="short", near=100.0, far=99.0)
    with pytest.raises(ValueError):
        Zone(id="X", instrument="XAUUSD", side="flat", near=100.0, far=101.0)
