"""R24 inputs, attribution, and scheduling through the real coordinator."""
from __future__ import annotations

import asyncio
import json
import sys
from dataclasses import replace
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

import bma_const as C
import bma_logic as L
from tests.test_resume_reconciliation import runtime  # noqa: F401


VOLUME = "media_player.test_avr"
MOTION = "binary_sensor.test_motion"
REFERENCE = datetime.fromtimestamp(100, timezone.utc).isoformat()


@pytest.fixture
def env(runtime, monkeypatch):  # noqa: F811
    coord = runtime.coord
    runtime.now = 200
    coord.entry.options.update({
        C.CONF_DENON_PLAYER: VOLUME,
        C.CONF_SLEEP_TV_MOTION: MOTION,
    })
    runtime.states[runtime.bio_entity].state = "provisional_sleep"
    runtime.states[runtime.bio_entity].attributes["sleep_reference_start"] = REFERENCE
    runtime.inputs = replace(
        runtime.inputs, bio_state="provisional_sleep", sleep_reference_start=REFERENCE,
        action=C.ACTION_NONE, media_device="denon", tv_power_on=True, tv_player_state="on",
    )
    module = sys.modules[type(coord).__module__]
    monkeypatch.setattr(module.dt_util, "utcnow", lambda: datetime.fromtimestamp(runtime.now, timezone.utc))
    runtime.context = module.Context
    for name in (
        "_schedule_execute", "_apply_nachlauf", "_dispatch_private_exit",
        "_persist_sleep_tv", "_schedule_stuck_mute_recovery", "_schedule_sleep_tv",
        "_schedule_sleep_tv_confirmation", "_cancel_sleep_tv",
    ):
        monkeypatch.setattr(coord, name, Mock())
    coord.async_set_updated_data(coord._compute())
    return runtime


def state(env, value, *, volume=None, restored=False, context=None):
    return SimpleNamespace(
        state=value, attributes={"volume_level": volume, "restored": restored},
        context=context or env.context(),
    )


def event(env, entity, old, new):
    return SimpleNamespace(
        data={"entity_id": entity, "old_state": old, "new_state": new},
        time_fired=datetime.fromtimestamp(env.now, timezone.utc),
    )


def volume_change(env, before, after, *, context=None):
    env.coord._on_state_change(event(
        env, VOLUME, state(env, "on", volume=before),
        state(env, "on", volume=after, context=context),
    ))


def test_repeated_device_and_ha_changes_replace_deadline_and_reschedule(env):
    coord = env.coord
    assert coord._sleep_tv_state.deadline == 2900
    env.now = 500
    volume_change(env, 0.30, 0.35)
    assert coord._sleep_tv_state.deadline == 3200
    assert coord._sleep_tv_state.last_wake_origin == "device"
    coord._sleep_tv_state.warned_for_deadline = 3200
    env.now = 800
    volume_change(env, 0.35, 0.38, context=env.context(user_id="user"))
    assert coord._sleep_tv_state.deadline == 3500
    assert coord._sleep_tv_state.warned_for_deadline is None
    coord._schedule_sleep_tv.assert_called_with(3500)
    attrs = coord._sleep_tv_evidence_attrs("tv_active")
    assert attrs["last_wake_signal"] == attrs["timer_source"] == "manual_volume"
    assert attrs["last_wake_origin"] == "ha_user"
    assert attrs["last_wake_at"] == "1970-01-01T00:13:20+00:00"


def test_own_context_automation_and_out_of_order_denon_echo_survive_restore(env, monkeypatch):
    coord = env.coord
    dispatch = AsyncMock()
    monkeypatch.setattr(coord.hass.services, "async_call", dispatch)
    env.now = 300
    asyncio.run(coord._execute_denon_volume(0.347))
    context = dispatch.call_args.kwargs["context"]
    volume_change(env, 0.3, 0.345, context=context)
    assert coord._sleep_tv_volume_rejection == "own_volume_context"
    env.now = 310
    asyncio.run(coord._execute_denon_volume(0.42))
    coord._sleep_tv_state = L.SleepTvState.from_dict(json.loads(json.dumps(coord._sleep_tv_state.as_dict())))
    env.now = 380
    volume_change(env, 0.41, 0.34)
    assert coord._sleep_tv_volume_rejection == "own_volume_echo"
    env.now = 400
    volume_change(env, 0.34, 0.42)
    assert coord._sleep_tv_volume_rejection == "own_volume_echo"
    volume_change(env, 0.42, 0.5, context=env.context(parent_id="automation"))
    assert coord._sleep_tv_volume_rejection == "automation_context"
    assert coord._sleep_tv_state.deadline == 2900
    volume_change(env, 0.5, 0.42, context=env.context(user_id="user"))
    assert coord._sleep_tv_state.deadline == 3100


def test_ramp_records_volume_commands_for_configured_player(env, monkeypatch):
    coord = env.coord
    coord.entry.options[C.CONF_SLEEP_TV_VOLUME] = "media_player.pod1"
    dispatch = AsyncMock()
    monkeypatch.setattr(coord.hass.services, "async_call", dispatch)
    asyncio.run(coord._run_ramp(["media_player.pod1", "media_player.pod2"], [0.2, 0.25], 0))
    assert dispatch.await_count == 2
    for request in dispatch.await_args_list:
        assert request.kwargs["context"].id in coord._sleep_tv_state.volume_commands


@pytest.mark.parametrize(
    ("before", "after", "restored"),
    [("on", "on", False), ("unknown", "on", False), ("unavailable", "on", False),
     (None, "on", False), ("off", "on", True), ("on", "off", False)],
)
def test_motion_requires_fresh_off_to_on(env, before, after, restored):
    env.now = 700
    old = state(env, before) if before is not None else None
    env.coord._on_state_change(event(env, MOTION, old, state(env, after, restored=restored)))
    assert env.coord._sleep_tv_state.deadline == 2900


@pytest.mark.parametrize(
    ("before", "after", "initial", "level", "restored"),
    [("on", "on", 0.3, 0.3, False), ("unavailable", "on", 0.3, 0.5, False),
     ("on", "unavailable", 0.3, 0.5, False), ("off", "on", 0.3, 0.5, False),
     ("on", "on", None, 0.5, False), ("on", "on", 0.3, 0.5, True)],
)
def test_volume_requires_two_usable_distinct_reports(env, before, after, initial, level, restored):
    env.now = 700
    env.coord._on_state_change(event(
        env, VOLUME, state(env, before, volume=initial),
        state(env, after, volume=level, restored=restored),
    ))
    assert env.coord._sleep_tv_state.deadline == 2900


def test_motion_during_off_confirmation_restarts_window_without_wol(env):
    coord = env.coord
    env.now = 600
    env.inputs = replace(env.inputs, tv_power_on=False, tv_player_state="off")
    coord.async_set_updated_data(coord._compute())
    coord._schedule_sleep_tv_confirmation.assert_called_with(1200)
    env.now = 1199
    env.inputs = replace(env.inputs, media_device="tv")
    coord._on_state_change(event(env, MOTION, state(env, "off"), state(env, "on")))
    assert coord._sleep_tv_state.deadline == 3899
    assert coord._sleep_tv_state.timer_source == "hall_motion"
    assert coord._sleep_tv_state.off_confirmed_since == 1199
    assert not coord._sleep_tv_state.armed
    assert not coord._tv_wol_state.pending
    assert coord._tv_wol_state.suppressed_reason == "r12:presleep_wake_tv_stays_off"
    coord._schedule_sleep_tv_confirmation.assert_called_with(1799)
    coord._sleep_tv_state = L.SleepTvState.from_dict(coord._sleep_tv_state.as_dict())
    env.now = 1200
    env.inputs = replace(env.inputs, media_device="denon")
    assert coord._compute()["sleep_tv_evidence"] == "confirming_off"
    env.now = 1799
    env.inputs = replace(env.inputs, media_device="tv")
    assert coord._compute()["sleep_tv_evidence"] == "off_confirmed"
    assert not coord._tv_wol_state.pending
    assert coord._tv_wol_state.suppressed_reason == "r12:presleep_wake_tv_stays_off"



def test_reactivated_tv_resumes_reset_deadline_after_unavailable(env):
    coord = env.coord
    env.now = 500
    env.inputs = replace(env.inputs, tv_power_on=False, tv_player_state="off")
    volume_change(env, 0.3, 0.4)
    assert not coord._sleep_tv_state.armed
    env.now = 510
    env.inputs = replace(env.inputs, tv_power_on=None, tv_player_state=None)
    assert coord._compute()["sleep_tv_evidence"] == "unavailable"
    env.now = 520
    env.inputs = replace(env.inputs, tv_power_on=True, tv_player_state="on")
    coord._compute()
    assert coord._sleep_tv_state.armed
    assert coord._sleep_tv_state.deadline == 3200
    coord._schedule_sleep_tv.assert_called_with(3200)


def test_confirmed_sleep_keeps_own_deadline_despite_both_signals(env):
    coord = env.coord
    env.now = 500
    env.states[env.bio_entity].state = "sleep"
    env.inputs = replace(env.inputs, bio_state="sleep", bio_sleep=True, sleep_source="manual")
    coord._compute()
    assert coord._sleep_tv_state.deadline == 3200
    env.now = 550
    volume_change(env, 0.3, 0.4)
    coord._on_state_change(event(env, MOTION, state(env, "off"), state(env, "on")))
    assert coord._sleep_tv_state.deadline == 3200
    assert coord._sleep_tv_state.last_wake_at is None


def test_stale_off_task_rechecks_deadline_after_store_write(env, monkeypatch):
    coord = env.coord
    env.now = 2900
    coord._sleep_tv_state.warned_for_deadline = 2900

    async def reset_while_saving():
        env.now = 2901
        volume_change(env, 0.3, 0.4)

    monkeypatch.setattr(coord, "_async_persist_sleep_tv", reset_while_saving)
    call = AsyncMock()
    monkeypatch.setattr(coord, "_svc", call)
    asyncio.run(coord._run_sleep_tv(2900))
    call.assert_not_awaited()
    assert coord._sleep_tv_state.deadline == 5601
