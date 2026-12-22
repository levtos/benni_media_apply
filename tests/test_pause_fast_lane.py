"""#47 — Schnellspur für HomePods-Pausen: 0,5 s statt 5 bis 13 s."""
from __future__ import annotations

import asyncio
import sys
import types
from dataclasses import replace

import pytest

import bma_const as C
import bma_logic as L
from tests.test_resume_reconciliation import runtime as _runtime

runtime = _runtime

PAUSE = dict(
    action=C.ACTION_PAUSE, homepods_should_pause=True, homepods_state="playing",
    homepods_configured=True, homepods_volume=0.3, homepods_target=0.3,
    homepods_resume_allowed=False, tv_player_state="on", tv_power_on=True,
    audio_owner="tv_denon",
)
WITHDRAWN = {**PAUSE, "action": C.ACTION_NONE, "homepods_should_pause": False}
RESUME = {
    **WITHDRAWN, "action": C.ACTION_RESUME, "homepods_state": "idle",
    "homepods_resume_allowed": True,
}
VOLUME = {**WITHDRAWN, "homepods_target": 0.6}
# TV-Ausschalten: LG aus, Master meldet noch an / schon aus.
RESIDUAL = dict(tv_player_state="off", tv_power_on=True)
TV_OFF = dict(tv_player_state="off", tv_power_on=False)


def _plan(action=C.ACTION_NONE, **kw):
    return L.ApplyPlan(execute=True, homepods_action=action, **kw)


@pytest.fixture
def replay(runtime, monkeypatch):
    """Spielt (Zeit, Inputs) durch den echten Coordinator; Rückgabe: Ausführungen."""
    coord = runtime.coord
    module = sys.modules["bma_pure_pkg.coordinator"]
    timers, executed = [], []

    def later(_hass, delay, callback):
        timer = types.SimpleNamespace(at=runtime.now + delay, callback=callback, live=True)
        timers.append(timer)
        return lambda: setattr(timer, "live", False)

    monkeypatch.setattr(module, "async_call_later", later)

    async def execute(plan):
        executed.append((round(runtime.now, 3), plan))

    monkeypatch.setattr(coord, "_execute", execute)
    base = replace(runtime.inputs, action=C.ACTION_NONE)

    async def advance(until):
        while True:
            due = [
                t for t in timers
                if t.live and t.at <= until + 1e-9 and t.callback == coord._fire_debounce
            ]
            if not due:
                break
            timer = min(due, key=lambda t: t.at)
            timer.live = False
            runtime.now = timer.at
            timer.callback(None)
            await asyncio.sleep(0)
            await asyncio.sleep(0)
        runtime.now = until

    def run(*steps, until=30.0):
        async def _run():
            runtime.now = 0.0
            for at, changes in steps:
                await advance(at)
                runtime.inputs = replace(base, **changes)
                coord._compute()
                await asyncio.sleep(0)
            await advance(until)

        asyncio.run(_run())
        return executed

    return run


def _pauses(executed):
    return [at for at, plan in executed if plan.homepods_action == C.ACTION_PAUSE]


# ----------------------------------------------------------- Coordinator-Zeiten
def test_pause_and_subwoofer_run_after_half_a_second(replay):
    executed = replay(
        (0.0, {**PAUSE, "subwoofer_configured": True, "subwoofer_state": "off",
               "subwoofer_allowed": True}),
        until=0.5,
    )
    assert _pauses(executed) == [0.5]
    assert executed[0][1].subwoofer_set is True


def test_repeated_pause_does_not_extend_but_updates_the_plan(replay):
    executed = replay(
        (0.0, PAUSE), (0.2, PAUSE),
        (0.4, {**PAUSE, "subwoofer_configured": True, "subwoofer_state": "off",
               "subwoofer_allowed": True}),
        until=0.5,
    )
    assert _pauses(executed) == [0.5]
    assert executed[0][1].subwoofer_set is True


def test_pause_withdrawn_after_12_ms_never_runs(replay):
    assert _pauses(replay((0.0, PAUSE), (0.012, WITHDRAWN))) == []


def test_new_pause_after_withdrawal_gets_its_own_full_window(replay):
    """Sonst liefe eine Pause, die 15 ms später wieder entfällt, im Altfenster."""
    assert _pauses(replay((0.0, PAUSE), (0.01, WITHDRAWN), (0.49, PAUSE), (0.505, WITHDRAWN))) == []


@pytest.mark.parametrize("pause_at", [1.0, 4.99])
def test_running_normal_window_is_shortened_to_half_a_second(replay, pause_at):
    executed = replay((0.0, VOLUME), (pause_at, PAUSE))
    assert [at for at, _ in executed] == [pytest.approx(pause_at + 0.5)]


def test_grind_race_is_still_covered_at_the_end_of_a_normal_window(replay):
    executed = replay((0.0, VOLUME), (4.995, PAUSE), (5.007, WITHDRAWN))
    assert _pauses(executed) == []


@pytest.mark.parametrize("other", [RESUME, VOLUME])
def test_other_work_after_a_withdrawn_pause_waits_five_seconds(replay, other):
    executed = replay((0.0, PAUSE), (0.3, other))
    assert [at for at, _ in executed] == [5.3]
    assert _pauses(executed) == []


def test_other_work_does_not_inherit_the_age_of_an_older_window(replay):
    """Der max_wait-Deckel des alten Fensters darf die 5 s nicht abschneiden."""
    executed = replay(
        (0.0, VOLUME), (4.0, VOLUME), (8.0, VOLUME), (8.1, PAUSE), (8.4, RESUME),
    )
    assert [(at, plan.homepods_action) for at, plan in executed] == [(13.4, C.ACTION_RESUME)]


def test_shutdown_of_20_december_does_not_pause(replay):
    """Reale Folge: Pause bei LG aus/Master an, Master aus nach 0,9 s, Rücknahme
    nach 4,9 s. Der Master geht vor der Rücknahme aus — die Pause bleibt gehalten."""
    executed = replay(
        (0.0, {**PAUSE, **RESIDUAL}),
        (0.013, {**PAUSE, **RESIDUAL, "media_device": "tv"}),
        (0.906, {**PAUSE, **TV_OFF}),
        (4.912, {**WITHDRAWN, **TV_OFF}),
    )
    assert _pauses(executed) == []


def test_shutdown_is_checked_again_inside_a_running_fast_window(replay):
    executed = replay(
        (0.0, PAUSE), (0.3, {**PAUSE, **RESIDUAL}), (4.9, {**WITHDRAWN, **TV_OFF}),
    )
    assert _pauses(executed) == []


def test_lasting_pause_during_shutdown_still_runs_after_the_normal_window(replay):
    assert _pauses(replay((0.0, {**PAUSE, **RESIDUAL}))) == [5.0]


def test_tv_back_on_releases_the_shutdown_hold(replay):
    executed = replay((0.0, {**PAUSE, **RESIDUAL}), (1.0, PAUSE), until=1.5)
    assert _pauses(executed) == [1.5]


def test_stash_on_pc_with_tv_off_uses_the_fast_lane(replay):
    executed = replay((0.0, {**PAUSE, **TV_OFF, "media_device": "pc"}), until=0.5)
    assert _pauses(executed) == [0.5]


def test_configured_shorter_debounce_is_not_prolonged(runtime, replay):
    runtime.coord.entry.options[C.CONF_DEBOUNCE_SECONDS] = 0.2
    assert _pauses(replay((0.0, PAUSE), until=0.5)) == [0.2]


def test_shadow_drops_a_buffered_pause(replay):
    assert replay((0.0, PAUSE), (0.2, {**PAUSE, "apply_enabled": False})) == []


def test_quiet_still_runs_immediately(replay):
    executed = replay((0.0, PAUSE), (0.2, {**PAUSE, "quiet_mode": True}))
    assert executed[0][0] == 0.2
    assert len(executed) == 1


def test_status_names_the_running_lane(runtime, replay):
    replay((0.0, PAUSE), until=0.1)
    assert runtime.coord.status()["debounce"]["lane"] == C.LANE_PAUSE_FAST


# ----------------------------------------------------------------- Pure Logik
def test_withdrawal_reaches_a_plan_that_waits_for_the_lock():
    decision = L.window_decision(_plan(), None, has_pending=True)
    assert decision.update_pending is True
    assert decision.restart is False


def test_noop_without_window_or_buffer_is_inert():
    assert L.window_decision(_plan(), None) == L.WindowDecision()


@pytest.mark.parametrize("lane", [None, C.LANE_NORMAL])
@pytest.mark.parametrize("age", [None, 1.0, 9.0])
def test_plans_without_pause_follow_the_old_rules(lane, age):
    plan = _plan(C.ACTION_RESUME)
    decision = L.window_decision(plan, lane, window_age_s=age, max_wait_s=8.0)
    assert (decision.update_pending, decision.restart) == L.debounce_decision(
        plan, lane is not None, window_age_s=age, max_wait_s=8.0
    )
    assert decision.lane == C.LANE_NORMAL


@pytest.mark.parametrize(("inputs", "lane", "held"), [
    (RESIDUAL, None, True),
    (RESIDUAL, C.LANE_PAUSE_FAST, True),
    (TV_OFF, None, False),
    (TV_OFF, C.LANE_NORMAL, False),
    (TV_OFF, C.LANE_PAUSE_SHUTDOWN, True),
    (dict(tv_player_state=None, tv_power_on=True), C.LANE_PAUSE_SHUTDOWN, True),
    (dict(tv_player_state="on", tv_power_on=True), C.LANE_PAUSE_SHUTDOWN, False),
])
def test_shutdown_hold_needs_residual_evidence_first(inputs, lane, held):
    assert L.pause_held_by_shutdown(L.Inputs(**inputs), lane) is held
