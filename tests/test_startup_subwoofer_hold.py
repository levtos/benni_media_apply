"""Startschonfrist: nach Neustart/Reload wird der Subwoofer nicht ausgeschaltet."""
import bma_logic as L


def _plan(**kw):
    base = dict(apply_enabled=True, subwoofer_configured=True, subwoofer_state="on")
    base.update(kw)
    return L.decide_apply(L.Inputs(**base))[0]


def test_off_is_held_during_startup():
    plan = _plan(subwoofer_allowed=False, subwoofer_off_hold=True)
    assert plan.subwoofer_set is None
    assert "subwoofer:off_held_startup" in plan.reasons


def test_off_applies_after_startup():
    assert _plan(subwoofer_allowed=False).subwoofer_set is False


def test_switching_on_is_never_held():
    plan = _plan(subwoofer_state="off", subwoofer_allowed=True, subwoofer_off_hold=True)
    assert plan.subwoofer_set is True


def test_away_off_is_also_held_during_startup():
    assert _plan(away_gate=True, subwoofer_off_hold=True).subwoofer_set is None
    assert _plan(away_gate=True).subwoofer_set is False
