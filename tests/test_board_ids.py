"""Board IDs from the app options, or auto-detected from /farm-data.

Frames are built the way farmhand sends them: payload["state"][<board id>]
with connected, last_update (epoch s) and state. IDs are 3 Corners Farm's,
from farmhand's read_modules reply, plus made-up replacements.
"""
import json
import logging
import time

import pytest

from conftest import fb

# Real time: publish_states reads the clock itself. Ages are what matter.
NOW = time.time()

ENV_OLD = "94E68607D090"      # replaced environmental board, still listed
ENV_NEW = "94E68607AAAA"
DEPTH = "8C4B14715024"        # input: depth and send pressure
TANKS = "E831CDC7E680"        # input: dosing tank levels
CULT = "94E68607D218"
NURS = "244CAB0FD624"
OUT = "244CAB0FC00C"


def board(age, state, connected=True, kind=None):
    entry = {"connected": connected, "last_update": NOW - age, "state": state}
    if kind:
        entry["type"] = kind
    return entry


def env(co2=800, age=5, **kw):
    return board(age, {"CO2": co2, "RH": 70.0, "temp": 21.5}, **kw)


def dosing(ec, ph, age=5, **kw):
    return board(age, {"ec": ec, "pH": ph, "temp": 20.0}, **kw)


def depth_board(age=5, **kw):
    return board(age, {"analog_1": 61.0, "analog_2": 72.0, "analog_3": 40.0,
                       "analog_4": 41.0, "digital_1": 0, "digital_2": 0}, **kw)


def tank_board(age=5, analog=False, **kw):
    state = {"digital_1": 0, "digital_2": 0, "digital_3": 1, "digital_4": 0}
    if analog:
        state.update({"analog_1": 0.0, "analog_2": 0.0, "analog_3": 0.0, "analog_4": 0.0})
    return board(age, state, **kw)


def relay_board(age=5, **kw):
    return board(age, {"output_1": True, "output_2": False}, **kw)


def ids(**configured):
    return fb.BoardIds(configured, fb.BOARD_ROLE_KEYS)


def frame(**boards):
    return {"state": boards}


def records(caplog, level):
    return [r.getMessage() for r in caplog.records if r.levelno == level]


@pytest.fixture
def quiet_globals(monkeypatch):
    """publish_states touches the output board and tank state: start clean."""
    monkeypatch.setattr(fb, "LATEST_MODES", {})
    monkeypatch.setattr(fb, "LATEST_OUTPUTS", {})
    monkeypatch.setattr(fb, "_BOARD_FRAME_AT", None)
    monkeypatch.setattr(fb, "DOSING", fb.DosingMonitor(
        list(fb.DOSING_DEFAULT_NAMES), list(fb.DOSING_DEFAULT_INPUTS),
        [True] * 4, farm_name="Test Farm"))


# --- Auto-detect: stale and live boards of one type ----------------------

def test_auto_detect_picks_the_live_board_over_a_stale_one(mqtt, caplog):
    caplog.set_level(logging.INFO, logger="farm_bridge")
    b = ids()
    stale = {ENV_OLD: env(age=fb.BOARD_LIVE_SECONDS + 100)}       # still connected
    gone = {"94E68607BBBB": env(age=1, connected=False)}          # newest, not connected
    b.on_frame(mqtt, frame(**stale, **gone, **{ENV_NEW: env(age=30)}), now=NOW)

    assert b.get("environmental") == ENV_NEW
    chosen = [m for m in records(caplog, logging.INFO) if "auto-detected" in m]
    assert chosen == [f"Environmental board: {ENV_NEW} (auto-detected; "
                      f"environmental_id was blank, 1 live environmental board)"]


def test_auto_detect_newest_live_board_wins_and_is_kept(mqtt, caplog):
    caplog.set_level(logging.INFO, logger="farm_bridge")
    b = ids()
    b.on_frame(mqtt, frame(**{ENV_OLD: env(age=200), ENV_NEW: env(age=3)}), now=NOW)
    assert b.get("environmental") == ENV_NEW

    # Later the other board is newer: no silent swap, and no second log line.
    b.on_frame(mqtt, frame(**{ENV_OLD: env(age=1), ENV_NEW: env(age=400)}), now=NOW)
    assert b.get("environmental") == ENV_NEW
    assert sum("auto-detected" in m for m in records(caplog, logging.INFO)) == 1


def test_auto_detected_board_feeds_the_sensors(mqtt, quiet_globals, monkeypatch):
    monkeypatch.setattr(fb, "BOARDS", ids(cultivation_dosing=CULT, nursery_dosing=NURS))
    fb.publish_states(mqtt, frame(**{
        ENV_OLD: env(co2=111, age=fb.BOARD_LIVE_SECONDS + 1),
        ENV_NEW: env(co2=987, age=2),
    }))
    assert mqtt.payloads("farm/farm_co2/state") == [987]


def test_no_live_board_keeps_looking_then_logs_the_pick(mqtt, caplog):
    caplog.set_level(logging.INFO, logger="farm_bridge")
    b = ids()
    b.on_frame(mqtt, frame(**{OUT: relay_board(age=fb.BOARD_LIVE_SECONDS + 5)}), now=NOW)
    b.on_frame(mqtt, frame(**{OUT: relay_board(age=fb.BOARD_LIVE_SECONDS + 5)}), now=NOW)
    assert b.get("output") is None
    waiting = [m for m in records(caplog, logging.WARNING) if "Output (relays)" in m]
    assert len(waiting) == 1 and "still looking" in waiting[0]

    b.on_frame(mqtt, frame(**{OUT: relay_board(age=1)}), now=NOW)
    assert b.get("output") == OUT


def test_frame_type_field_wins_over_key_inference():
    # Reports pH and ec, but farmhand says it is an input board.
    assert fb.board_type(board(1, {"pH": 6, "ec": 1}, kind="input")) == "input"
    assert fb.board_type(board(1, {"pH": 6, "ec": 1}, kind="module")) == "dosing"
    assert fb.board_type(env()) == "environmental"
    assert fb.board_type(relay_board()) == "output"
    assert fb.board_type(tank_board()) == "input"
    assert fb.board_type(board(1, {})) is None


# --- Input boards: never a coin flip between two ------------------------

def test_input_auto_detect_skips_the_tank_level_board(mqtt):
    b = ids()
    b.on_frame(mqtt, frame(**{DEPTH: depth_board(age=20), TANKS: tank_board(age=1)}), now=NOW)
    assert b.get("input") == DEPTH
    assert b.get("dosing_tank_level") == TANKS


def test_two_input_boards_with_depth_inputs_are_not_guessed(mqtt, caplog):
    b = ids()
    b.on_frame(mqtt, frame(**{DEPTH: depth_board(age=20),
                              TANKS: tank_board(age=1, analog=True)}), now=NOW)
    assert b.get("input") is None
    # Only the tank board reports all four tank inputs: that one is certain.
    assert b.get("dosing_tank_level") == TANKS
    errors = records(caplog, logging.ERROR)
    input_err = next(m for m in errors if m.startswith("Input (depth, send pressure)"))
    assert "not guessing" in input_err and DEPTH in input_err and TANKS in input_err
    assert "analog_1 61.0" in input_err
    assert ("farm/board/input/available", "offline", 1, True) in mqtt.published


def test_tank_level_id_set_settles_the_input_board(mqtt):
    b = ids(dosing_tank_level=TANKS)
    b.on_frame(mqtt, frame(**{DEPTH: depth_board(age=20),
                              TANKS: tank_board(age=1, analog=True)}), now=NOW)
    assert b.get("input") == DEPTH


# --- Blank dosing IDs: an ERROR, never a guess ---------------------------

def test_blank_dosing_ids_log_every_live_dosing_board_and_do_not_crash(
        mqtt, caplog, quiet_globals, monkeypatch):
    b = ids(environmental=ENV_NEW)
    monkeypatch.setattr(fb, "BOARDS", b)
    payload = frame(**{
        ENV_NEW: env(age=2),
        CULT: dosing(1810, 5.92, age=3),
        NURS: dosing(1205, 6.08, age=4),
        "94E68607CCCC": dosing(999, 7.0, age=fb.BOARD_LIVE_SECONDS + 60),  # stale
    })
    fb.publish_states(mqtt, payload)
    fb.publish_states(mqtt, payload)          # a second frame logs nothing new

    errors = records(caplog, logging.ERROR)
    assert len(errors) == 2
    for opt, err in zip(("cultivation_dosing_id", "nursery_dosing_id"), errors):
        assert f"{opt} is blank" in err
        assert f"{CULT} (EC 1810, pH 5.92)" in err
        assert f"{NURS} (EC 1205, pH 6.08)" in err
        assert "94E68607CCCC" not in err

    # Nothing published for the dosing sensors; their board reads offline.
    for uid in ("cultivation_ph", "cultivation_ec", "nursery_ph", "nursery_water_temp"):
        assert mqtt.payloads(f"farm/{uid}/state") == []
    for role in ("cultivation_dosing", "nursery_dosing"):
        assert mqtt.payloads(fb.board_available_topic(role)) == ["offline"]
    assert mqtt.payloads("farm/farm_co2/state") == [800, 800]

    # Module Online is unavailable, not OFF: automation 17 fires on "off".
    assert mqtt.payloads("farm/cultivation_dosing_module_online/state") == []
    assert mqtt.payloads("farm/nursery_dosing_module_online/state") == []


def test_one_dosing_id_set_marks_it_in_the_other_error(mqtt, caplog):
    b = ids(cultivation_dosing=CULT)
    b.on_frame(mqtt, frame(**{CULT: dosing(1810, 5.9), NURS: dosing(1205, 6.1)}), now=NOW)
    (err,) = records(caplog, logging.ERROR)
    assert "nursery_dosing_id is blank" in err
    assert f"{CULT} (EC 1810, pH 5.9, already cultivation_dosing_id)" in err
    assert b.get("cultivation_dosing") == CULT and b.get("nursery_dosing") is None


def test_blank_dosing_ids_with_no_live_board_still_log(mqtt, caplog):
    ids().on_frame(mqtt, frame(**{ENV_NEW: env()}), now=NOW)
    errors = [m for m in records(caplog, logging.ERROR) if "dosing" in m]
    assert len(errors) == 2 and all(m.endswith("Live dosing boards: none") for m in errors)


# --- A configured ID that is not in the frame ---------------------------

def test_configured_id_missing_from_frame_warns_with_the_alternatives(mqtt, caplog):
    b = ids(environmental="94E68607DEAD")
    b.on_frame(mqtt, frame(**{
        ENV_NEW: env(age=2),
        ENV_OLD: env(age=fb.BOARD_LIVE_SECONDS + 1),   # stale: not an alternative
        CULT: dosing(1800, 6.0),
    }), now=NOW)

    (warning,) = [m for m in records(caplog, logging.WARNING) if "Environmental" in m]
    assert warning == ("Environmental board 94E68607DEAD (environmental_id) is not in "
                       f"the farm's data. Live environmental boards: {ENV_NEW}")
    assert b.get("environmental") == "94E68607DEAD"        # never swapped for it


def test_configured_id_present_logs_no_warning(mqtt, caplog):
    b = ids(environmental=ENV_NEW, input=DEPTH, output=OUT, cultivation_dosing=CULT,
            nursery_dosing=NURS, dosing_tank_level=TANKS)
    b.on_frame(mqtt, frame(**{ENV_NEW: env(), DEPTH: depth_board(), OUT: relay_board(),
                              CULT: dosing(1, 6), NURS: dosing(1, 6),
                              TANKS: tank_board()}), now=NOW)
    assert records(caplog, logging.WARNING) == [] and records(caplog, logging.ERROR) == []
    assert all(mqtt.payloads(fb.board_available_topic(r)) == ["online"]
               for r in fb.BOARD_ROLES)


# --- Options and discovery ------------------------------------------------

def test_options_come_from_the_environment(monkeypatch):
    monkeypatch.setenv("FARM_OUTPUT_ID", "  244CAB0FC00C ")
    monkeypatch.setenv("FARM_NURSERY_DOSING_ID", "")
    b = fb.BoardIds.from_env(fb.BOARD_ROLE_KEYS)
    assert b.get("output") == OUT and b.get("nursery_dosing") is None


def test_sensor_discovery_waits_for_bridge_and_board(mqtt):
    fb.publish_discovery(mqtt)
    cfg = json.loads(mqtt.payloads("homeassistant/sensor/cultivation_ph/config")[0])
    assert cfg["unique_id"] == "greenery_s_cultivation_ph"
    assert cfg["state_topic"] == "farm/cultivation_ph/state"
    assert cfg["availability_mode"] == "all"
    assert [a["topic"] for a in cfg["availability"]] == [
        "farm/bridge/status", "farm/board/cultivation_dosing/available"]
    mod = json.loads(mqtt.payloads(
        "homeassistant/binary_sensor/nursery_dosing_module_online/config")[0])
    assert mod["unique_id"] == "greenery_s_nursery_dosing_module_online"
    assert mod["availability"][1]["topic"] == "farm/board/nursery_dosing/available"
    rollup = json.loads(mqtt.payloads(
        "homeassistant/binary_sensor/any_module_offline/config")[0])
    assert rollup["availability_topic"] == "farm/bridge/status"


def test_live_means_connected_and_at_most_600_s_old():
    assert fb.board_live_at(env(age=599), NOW) is not None
    assert fb.board_live_at(env(age=600), NOW) is not None
    assert fb.board_live_at(env(age=601), NOW) is None
    assert fb.board_live_at(env(age=1, connected=False), NOW) is None
    assert fb.board_live_at({"connected": True, "state": {}}, NOW) is None   # no last_update
