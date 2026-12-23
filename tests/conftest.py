import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = ROOT / "tests" / "fixtures" / "farmhand"
sys.path.insert(0, str(ROOT))

import farm_bridge as fb  # noqa: E402


class FakeMqtt:
    """Records what the bridge publishes instead of sending it."""

    def __init__(self):
        self.published = []
        self.subscribed = []
        self.connected = True

    def is_connected(self):
        return self.connected

    def publish(self, topic, payload=None, qos=0, retain=False):
        self.published.append((topic, payload, qos, retain))

    def subscribe(self, topic, qos=0):
        self.subscribed.append(topic)

    def topics(self):
        return [t for t, *_ in self.published]

    def payloads(self, topic):
        return [p for t, p, *_ in self.published if t == topic]


@pytest.fixture
def mqtt():
    return FakeMqtt()


# 3 Corners Farm's boards, as farmhand's read_modules reply lists them
# (fixtures/farmhand/farmhand_replies_2026-10-15.json), set in every option.
FARM_BOARDS = {
    "environmental": "94E68607D090",
    "input": "8C4B14715024",
    "output": "244CAB0FC00C",
    "cultivation_dosing": "94E68607D218",
    "nursery_dosing": "244CAB0FD624",
    "dosing_tank_level": "E831CDC7E680",
}


@pytest.fixture(autouse=True)
def fresh_bridge_state(monkeypatch):
    """Every test starts like a fresh bridge with nothing from farmhand yet,
    on a farm with every board ID set."""
    monkeypatch.setattr(fb, "_CAM", fb._CameraState())
    monkeypatch.setattr(fb, "LATEST_FH_SETTINGS", {})
    monkeypatch.setattr(fb, "BOARDS", fb.BoardIds(FARM_BOARDS, fb.BOARD_ROLE_KEYS))
    yield


def load_json(name):
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


def sse_blocks(name):
    """The fixture's raw SSE events, each `data: ...` line plus its blank line."""
    text = (FIXTURES / name).read_text(encoding="utf-8")
    return [block + "\n\n" for block in text.split("\n\n") if block.strip()]


def image_events():
    return [json.loads(b[len("data:"):]) for b in sse_blocks("farm_images_sample.sse")]
