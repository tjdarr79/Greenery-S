#!/usr/bin/env python3
"""
verify-repo.py - confirm a Greenery-S clone is complete and correct.

    python verify-repo.py                     (run from inside the repo)
    python verify-repo.py C:\\Users\\Travis\\Documents\\GitHub\\Greenery-S

READ-ONLY. Changes nothing. Exits 0 if everything passes, 1 if not.

Checks file presence, content markers, YAML validity, Python syntax, and the
absence of stale files - not byte-exact hashes, so Windows CRLF line endings
do not cause false failures.

Run this before telling anyone the repo is ready.
"""

import ast
import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:
    print("Needs PyYAML:  pip install pyyaml")
    sys.exit(2)

# ---------------------------------------------------------------------------
# Expected state
# ---------------------------------------------------------------------------

# Output switches that belong on the Controls card; every other switchable
# channel (the pumps) belongs on the Task Mode dashboard.
CONTROLS_CARD_CHANNELS = {12}

REQUIRED = [
    "README.md", "LICENSE", "requirements.txt", "requirements-dev.txt",
    "CONTRIBUTING.md",
    "farm_bridge.py", "farm-bridge.env.example", "farm-bridge.service",
    "farm-alerts-script.yaml", "dashboard-controls.yaml",
    "watchdog-helpers.yaml",
    "farm-dashboard.yaml", "farm-dashboard-mobile.yaml",
    "dashboard-cameras.yaml", "dashboard-task-mode.yaml",
    "dashboard-cooldown.yaml",
    "tools/README.md", "tools/dump-relay.py", "tools/discover-farmhand-api.py",
    "tools/render-farm-yaml.py",
    "tools/farmhand/README.md", "tools/farmhand/dump_settings.py",
    "tools/farmhand/set_24hr.py", "tools/farmhand/dosing_levels.py",
    "tools/farmhand/dump_cameras.py", "tools/farmhand/hvac_logger.py",
    "tests/test_dosing_tanks.py",
    "tests/conftest.py", "tests/test_cameras.py",
    "tests/test_duplicate_bridge.py",
    "tests/fixtures/farmhand/README.md",
    "tests/fixtures/farmhand/farm_images_sample.sse",
    "tests/fixtures/farmhand/camera_aliases.json",
    "tests/fixtures/farmhand/farmhand_replies_2026-10-15.json",
    "repository.yaml",
    "greenery-bridge/config.yaml", "greenery-bridge/Dockerfile",
    "greenery-bridge/run.sh", "greenery-bridge/farm_bridge.py",
    "greenery-bridge/requirements.txt", "greenery-bridge/DOCS.md",
    "greenery-bridge/CHANGELOG.md", "greenery-bridge/translations/en.yaml",
    # Retired Windows path, kept for reference and emergency fallback
    "legacy/windows-installer/README.md",
    "legacy/windows-installer/INSTALL-FARM-BRIDGE.bat",
    "legacy/windows-installer/UNINSTALL-FARM-BRIDGE.bat",
    "legacy/windows-installer/WINDOWS-INSTALL.md",
    "legacy/windows-installer/install/Install-FarmBridge.ps1",
    "legacy/windows-installer/install/Uninstall-FarmBridge.ps1",
    "legacy/windows-installer/install/README.md",
]

AUTOMATIONS = [
    "01-bridge-offline", "02-ph-out-of-range", "03-ec-critical",
    "04-co2-below-minimum", "05-air-temp-high", "06-humidity-high",
    "07-water-temp-high", "08-ec-low", "09-co2-high", "10-tank-depth-low",
    "11-recirc-pump-stopped", "12-task-mode-left-on",
    "13-equipment-not-responding", "14-cloudgate-watchdog",
    "15-missed-alerts-replay", "16-module-offline-critical",
    "17-module-offline-dosing", "18-air-temp-low",
    "19-hvac-cooling-stuck", "20-send-pump-pressure",
    "21-cool-down-fault", "22-farmhand-version-changed",
    "23-dosing-tank-alert", "24-camera-stale",
    "25-duplicate-bridge",
]

# Stale files that should have been removed or moved
SHOULD_NOT_EXIST = [
    ("notify-group.yaml", "superseded by farm-alerts-script.yaml"),
    ("dump-relay.py", "moved to tools/dump-relay.py"),
    ("discover-farmhand-api.py", "moved to tools/"),
    ("apply_relay_patch.py", "one-time migration, must not ship"),
    ("apply_control_patch.py", "one-time migration, must not ship"),
    ("relay_patch.py", "superseded - farm_bridge.py already contains it"),
    ("_READ-ME-FIRST.txt", "packaging note, not part of the repo"),
    ("greenery-alarm-fix.bundle", "transfer artifact, not part of the repo"),
    ("INSTALL-FARM-BRIDGE.bat", "retired to legacy/windows-installer/"),
    ("UNINSTALL-FARM-BRIDGE.bat", "retired to legacy/windows-installer/"),
    ("install", "retired to legacy/windows-installer/install/"),
    ("WINDOWS-INSTALL.md", "retired to legacy/windows-installer/"),
    ("tools/dump_settings.py", "moved to tools/farmhand/"),
    ("tools/set_24hr.py", "moved to tools/farmhand/"),
]

# Content that proves each feature actually landed
MARKERS = {
    "farm_bridge.py": [
        ("OUTPUT_MAP = {", "relay channel map"),
        ("TASK_MODE_EXCLUDE", "ch23 exclusion from Task Mode detection"),
        ("publish_binary_discovery", "binary sensor discovery"),
        ("publish_binary_states", "binary sensor publishing"),
        ("publish_button_discovery", "Task Mode button discovery"),
        ("handle_control_command", "Task Mode command handler"),
        ("farm-control", "farmhand control endpoint"),
        ("client.on_message = on_message", "MQTT command subscription wired"),
        ("LATEST_MODES", "mode cache used for command verification"),
        ("Nursery Recirc and Chiller Pump", "ch8 chiller interlock named"),
        ("MODULE_MAP = {", "module offline map"),
        ("MODULE_STALE_SECONDS", "5-minute staleness definition"),
        ("publish_module_states", "module offline publishing"),
        ("publish_module_discovery", "module offline discovery"),
        ('os.environ.get("FARM_NAME")', "farm name read from the environment"),
        ('LEGACY_FARM_NAME = "Greenery S Farm"', "unset farm name keeps today's device"),
        ('"name": FARM_NAME,', "device named after the farm"),
        ('"device": DEVICE_INFO,', "one shared device block"),
        ("MANUAL_CONTROL_CHANNELS = (", "pump switch channel allow-list"),
        ("/manual_control/available", "switches gated on Task Mode"),
        ('"availability_mode": "all"', "switch needs bridge AND Task Mode"),
        ("def handle_output_command", "pump switch command handler"),
        ("REFUSED - farm not in Task Mode", "Task Mode re-checked at command time"),
        ("OUTPUT_VERIFY_TIMEOUT", "switch result read back from the relay"),
        ("msg.retain", "retained commands never replayed"),
        ("_FARM_COMMAND_LOCK", "one farm command at a time"),
        ("run_farm_command(handler, c, *args)", "Task Mode and Cool-Down buttons off paho's thread"),
        ('(handle_control_command, "enter")', "Task Mode buttons dispatched to that thread"),
        ("FARM_LOG_MONITORING", "/farm-monitoring investigation flag"),
        ("async def watch_board_data", "switches kept through a routine stream reconnect"),
        ("COOL_DOWN_PUMPS = (", "Cool-Down pumps named"),
        ("def handle_start_cool_down", "Start Cool-Down handler"),
        ("def handle_end_cool_down", "End Cool-Down handler"),
        ("COOL_DOWN_PUMP_OFF_FAULT_SECONDS", "Cool-Down pump watchdog"),
        ("cool_down_retained", "Cool-Down Active re-checked after a restart"),
        ("async def stream_farm_monitoring", "persistent /farm-monitoring reader"),
        ("LATEST_FH_SETTINGS", "live farmhand settings cached"),
        ("def request_farm_info", "verify-after-write helper"),
        ("FH24_WRITABLE_KEYS = (", "settings write allow-list"),
        ("_check_settings_write(payload.get(\"settings\"))", "every command passes the allow-list"),
        ('"greenery_s_farmhand_version"', "farmhand Version sensor"),
        ('BOARDS.get("dosing_tank_level")', "tank levels read from the board ID option"),
        ("class BoardIds", "board IDs from the options or the frame"),
        ("BOARD_LIVE_SECONDS = 600", "a board over 10 minutes stale is never picked"),
        ("BOARDS.on_frame(client, payload)", "board IDs settled from the frames"),
        ("if role in DOSING_ROLES:", "dosing boards never auto-detected"),
        ("class DosingMonitor", "dosing tank debounce, fault, backstop, alerts"),
        ("DOSING_LOW_ON_PERCENT = 80", "low only from a mostly-low window"),
        ("# Never decided from a partial window.", "no decision from a partial window"),
        ("DOSING_STALE_SECONDS = 60", "tanks unavailable after 60 s, not on a reconnect"),
        ("async def watch_dosing_tanks", "time-driven availability and alert repeats"),
        ("DOSING_BACKSTOP_REPEAT_SECONDS", "silent-sensor backstop"),
        ("}), qos=1, retain=False)", "dosing alerts never retained"),
        ("DOSING.on_frame(client, payload)", "tank levels read from every frame"),
        ("DOSING.publish_discovery(client, availability_topic)", "dosing tank discovery"),
        ("DOSING.subscribe(c)", "Refilled buttons and tank memory subscribed"),
        ("DOSING.memory_retained(", "alert timers restored after a restart"),
        ("async def stream_farm_images", "persistent /farm-images reader"),
        ('{"command": "get_last_images_local_only"}', "photo request"),
        ("CAMERA_POLL_SECONDS = 1800", "photos asked for every 30 min"),
        ('"image_encoding": "b64"', "photo published as base64"),
        ('update_camera_names(response.get("camera_aliases"))', "camera names from farmhand"),
        ("CAMERA_FALLBACK = {", "camera table until camera_aliases arrives"),
        ("if _CAM.photo_time.get(alias) == photo_time:", "an unchanged photo never republished"),
        ("def camera_retained", "no republish after a restart"),
        ('"greenery_s_camera_photos_stale"', "Camera Photos Stale sensor"),
        ("CAMERA_STALE_CYCLES = 2.5", "stale after 2.5 photo cycles"),
        ("WITHOUT a request", "unprompted photos logged"),
        ("secrets.token_hex(3)", "MQTT client ID new to every start"),
        ("mqtt.Client(client_id=MQTT_CLIENT_ID,", "the bridge connects with that ID"),
        ('"greenery_s_duplicate_bridge_detected"', "Duplicate Bridge Detected sensor"),
        ("DUPLICATE.connected(c)", "every connect announced on farm/bridge/instance"),
        ("DUPLICATE.instance_message(c, msg.payload)", "another bridge's announcement read"),
        ("DUPLICATE.status_message(c, msg.payload, msg.retain)", "a stray offline set back to online"),
        ('self._signal(client, "foreign_online", now)', "a bridge older than 1.5.1 seen connecting"),
        ("self.echoes += 1", "our own online told apart by count, not by time"),
        ("DUPLICATE.disconnected(c, rc)", "disconnect bursts counted"),
        ("asyncio.create_task(watch_duplicate_bridge(", "the 10-minute clear runs"),
    ],
    "farm-alerts-script.yaml": [
        ("notify.send_message", "durable notify ENTITY path"),
        ("notify.farm_phone", "the phone entity"),
        ("persistent_notification.create", "audit-trail fallback"),
        ("input_boolean.farm_alert_missed", "missed-alert recording"),
        ("channel: alarm_stream", "Android critical payload"),
        ("states('input_text.farm_name')", "farm name read for alert titles"),
    ],
    "watchdog-helpers.yaml": [
        ("input_text.farm_name", "Farm Name helper documented"),
        ("KNOWN ROUGH EDGE", "helper vs app option mismatch flagged"),
    ],
    "README.md": [
        ("New install", "fresh-install path"),
        ("What is in this repo", "file inventory"),
        ("/config/tools/", "HA 2026.2 navigation paths"),
        ("Output board mapping", "relay documentation"),
        ("Task Mode control", "control documentation"),
        ("Single point of failure: CloudGate", "the CloudGate dependency, stated"),
        ("Module offline detection", "module offline documentation"),
        ("Coverage against farmhand", "built-in alert parity table"),
        ("run it on Home Assistant itself", "add-on install path"),
        ("MQTT \u2192 Greenery S Farm", "where entities actually live"),
        ("Greenery-S#stable", "customer farms told to use the stable branch"),
        ("Never commit to or work from `stable`", "developers told to stay off stable"),
        ("Pump switches (Task Mode only)", "pump switch documentation"),
        ("farmhand's reply proves nothing", "the HTTP reply is not confirmation"),
        ("### Adding a channel", "physical test before a channel is added"),
        ("## Cool-Down (phone only)", "Cool-Down documentation"),
        ("not for cleanouts", "Cool-Down kept out of cleanouts"),
        ("## 24-hour settings switches", "24-hour switches documentation"),
        ("## farmhand reply stream", "/farm-monitoring reader documented"),
        ("## Dosing tank levels", "dosing tank levels documentation"),
        ("### Acceptance test — on the farm", "dosing tank acceptance test"),
        ("`23-dosing-tank-alert.yaml`", "dosing tank alert in the automation table"),
        ("## Cameras (latest photo only)", "cameras documentation"),
        ("**No other bridge on this farm's network.**", "install checklist: one bridge per farm"),
        ("`25-duplicate-bridge.yaml`", "duplicate bridge alert in the automation table"),
    ],
    "CONTRIBUTING.md": [
        ("git merge --ff-only main", "stable only fast-forwards to main"),
        ("Never commit to `stable`", "stable is release-only"),
        ("CHANGELOG", "every release carries a changelog entry"),
    ],
    "greenery-bridge/run.sh": [
        ("bashio::services mqtt", "auto MQTT credentials from Supervisor"),
        ("No MQTT broker found", "clear failure message"),
        ("FARM_SSE_URL", "farm endpoint exported"),
        ("export FARM_NAME=\"$(bashio::config 'farm_name')\"", "farm name passed to the bridge"),
        ("FARM_CONTROL_URL", "Task Mode endpoint follows farm_host"),
        ("FARM_LOG_MONITORING", "monitoring investigation reachable from the app"),
        ("export FARM_DOSING_TANK_NAMES=", "tank names passed to the bridge"),
        ("export FARM_DOSING_LEVEL_LOW_VALUE=", "tank polarity passed to the bridge"),
        ("export FARM_DOSING_SILENT_DAYS=", "backstop days passed to the bridge"),
    ],
    "greenery-bridge/Dockerfile": [
        ("ENV FARM_BRIDGE_VERSION=${BUILD_VERSION}", "app version announced by the bridge"),
    ],
    "greenery-bridge/config.yaml": [
        ("mqtt:want", "MQTT service declared"),
        ("aarch64", "HA Green architecture"),
        ("farm_name: Greenery S Farm", "legacy default - upgrades are not renamed"),
        ("farm_name: str(1,)", "farm name can never be blank"),
        ("log_farm_monitoring: false", "monitoring investigation off by default"),
        ("dosing_level_low_value: 1", "tank low reads 1 by default"),
        ("dosing_level_low_value: int(0,1)", "polarity option is 0 or 1"),
        ("- match(^digital_[0-9]+$)", "tank inputs are digital inputs"),
    ],
    "greenery-bridge/translations/en.yaml": [
        ("farm_name:", "farm name is a labelled field"),
        ("log_farm_monitoring:", "monitoring option is a labelled field"),
        ("dosing_tank_names:", "tank names are a labelled field"),
        ("dosing_level_low_value:", "polarity option is a labelled field"),
        ("dosing_silent_days:", "backstop option is a labelled field"),
    ],
    "greenery-bridge/DOCS.md": [
        ("`farm_name`", "farm name documented"),
        ("before the first start", "set-once instruction"),
        ("render-farm-yaml.py", "per-farm YAML step documented"),
        ("Greenery-S#stable", "customer install URL"),
        ("If either check fails", "fallback if branch selection does not work"),
        ("## Pump switches (Task Mode only)", "pump switches documented"),
        ("`log_farm_monitoring`", "monitoring option documented"),
        ("## Cool-Down (phone only)", "Cool-Down documented"),
        ("## 24-hour settings", "24-hour switches documented"),
        ("## Dosing tank levels", "dosing tank levels documented"),
        ("### A dead sensor reads OK", "a dead sensor reads ok, stated"),
        ("### If Home Assistant reads backwards", "polarity flip documented"),
        ("### Flicker and Sensor Fault", "flicker and fault documented"),
        ("## Cameras", "cameras documented"),
        ("Only the latest photo is kept", "no photo history, stated"),
        ("- camera", "recorder exclude documented"),
        ("**Every entity keeps going unavailable / database growing fast**",
         "duplicate bridge troubleshooting"),
        ("already connected, closing old connection", "the Mosquitto log line to look for"),
        ("## Database health check", "rows-per-entity check documented"),
        ("< /config/dbcheck4.sql", "query run from a file, not inline"),
    ],
    "tools/render-farm-yaml.py": [
        ("ENTITY_REF.subn", "entity IDs rewritten"),
        ("old entity IDs survived", "self-check of its own output"),
        ('"dashboard-cameras.yaml"', "Cameras card rendered per farm"),
    ],
    "legacy/windows-installer/install/Install-FarmBridge.ps1": [
        ("Greenery S Farm Bridge", "scheduled task name"),
        ("Register-ScheduledTask", "startup task creation"),
        ("AsSecureString", "password not echoed"),
        ("SetAccessRuleProtection", "env file locked down"),
        ("Test-TcpPort", "connectivity self-test"),
        ("homeassistant", "rejects the mDNS name"),
        ('Join-Path $PSScriptRoot "..\\..\\.."', "finds the bridge files at the repo root"),
    ],
    "legacy/windows-installer/README.md": [
        ("Do not use this for a new install", "marked as retired"),
        ("Do not run alongside the Home Assistant app", "warned off running beside the app"),
        ("UNINSTALL-FARM-BRIDGE.bat", "how to remove it"),
    ],
    "legacy/windows-installer/WINDOWS-INSTALL.md": [
        ("Do not run alongside the Home Assistant app", "warned off running beside the app"),
        ("UNINSTALL-FARM-BRIDGE.bat", "how to remove it"),
    ],
    "legacy/windows-installer/install/Uninstall-FarmBridge.ps1": [
        ('$knownNames = @($taskName, "FarmBridge")', "also removes the manual guide's task"),
        ('-match "farm_bridge|run-bridge\\.cmd"', "and any task that runs the bridge"),
        ("Get-CimInstance Win32_Process", "stops the bridge by command line"),
        ("What this did", "reports what it removed"),
    ],
    "automations/25-duplicate-bridge.yaml": [
        ("binary_sensor.greenery_s_farm_duplicate_bridge_detected", "watches the sensor"),
        ('from: "off"', "never fires on a restart"),
        ("critical: true", "critical alert"),
        ("other_host", "names the other computer"),
    ],
    "dashboard-controls.yaml": [
        ("confirmation:", "confirmation guard"),
        ("button.press", "correct action - not automation.trigger"),
        ("EMERGENCY — Task Mode", "Task Mode button is first on the card"),
        ("Return the farm to automatic recipe control?", "Return to Auto confirmation"),
        ("title: Exhaust Fan (Task Mode only)", "exhaust fan switch card"),
        ("Turn the Exhaust Fan on/off?", "Exhaust Fan confirmation"),
        ("title: 24-Hour Settings", "24-hour settings card"),
    ],
    "dashboard-cooldown.yaml": [
        ("confirmation:", "confirmation guard"),
        ("button.press", "correct action - not automation.trigger"),
        ("title: Cool-Down", "Cool-Down card"),
        ("Stop grow lights and start cool-down?", "Start Cool-Down confirmation"),
        ("End cool-down and resume the recipe?", "End Cool-Down confirmation"),
    ],
    "dashboard-cameras.yaml": [
        ("type: picture-entity", "camera photo cards"),
        ("show_state: false", "photo only, no state text"),
        ("action: more-info", "tap opens the photo full size"),
        ("binary_sensor.greenery_s_farm_camera_photos_stale", "stale row"),
    ],
    "farm-dashboard.yaml": [
        ("title: Dosing Tanks", "Dosing Tanks card"),
        ("# PANEL 1: ENVIRONMENTAL, with the dosing tanks below it", "tanks under Environmental"),
        ("state_color: true", "low tank shown red"),
    ],
    "farm-dashboard-mobile.yaml": [
        ("title: Dosing Tanks", "Dosing Tanks card"),
        ("state_color: true", "low tank shown red"),
        ("image: /local/farm-logo.png", "farm logo above Environmental"),
        ("camera.greenery_s_farm_nursery_top_camera", "nursery cameras above Nursery"),
        ("camera.greenery_s_farm_cultivation_right_camera", "cultivation cameras above Cultivation"),
    ],
    "dashboard-task-mode.yaml": [
        ("button.press", "correct action - not automation.trigger"),
        ("Put the farm in TASK MODE?", "Enter Task Mode confirmation"),
        ("Return the farm to automatic recipe control?", "Return to Auto confirmation"),
        ("title: Pump Status", "pump status card"),
        ("Pumps (Task Mode only)", "pump switches card"),
    ],
    "automations/23-dosing-tank-alert.yaml": [
        ("topic: farm/dosing_tanks/alert", "listens on the bridge's alert topic"),
        ("trigger.payload_json.message", "delivers the bridge's message"),
    ],
    "tools/farmhand/dosing_levels.py": [
        ('MODULE = "E831CDC7E680"', "reads the dosing tank module"),
        ("/farm-data", "reads the data stream only"),
    ],
    "tools/farmhand/set_24hr.py": [
        ("bulk_update_settings", "the 24-hour write command"),
        ("Type yes to send", "every write asks first"),
    ],
}


def _module_literal(tree, name):
    """The literal value assigned to a module-level name, or None."""
    for node in tree.body:
        if (isinstance(node, ast.Assign) and len(node.targets) == 1
                and isinstance(node.targets[0], ast.Name) and node.targets[0].id == name):
            try:
                return ast.literal_eval(node.value)
            except ValueError:
                return None
    return None

ok = True
def check(passed, label, detail=""):
    global ok
    if not passed:
        ok = False
    print(f"  {'PASS' if passed else 'FAIL'}  {label}" + (f"  ({detail})" if detail and not passed else ""))


def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else ".").resolve()
    if not root.is_dir():
        print(f"Not a directory: {root}")
        return 2

    print(f"Verifying: {root}\n")

    print("--- Required files ---")
    for rel in REQUIRED:
        check((root / rel).is_file(), rel)

    print(f"\n--- Automations (expect {len(AUTOMATIONS)}) ---")
    adir = root / "automations"
    for name in AUTOMATIONS:
        check((adir / f"{name}.yaml").is_file(), f"automations/{name}.yaml")
    if adir.is_dir():
        extra = sorted(p.name for p in adir.glob("*.yaml")
                       if p.stem not in AUTOMATIONS)
        if extra:
            check(False, "no unexpected automation files", ", ".join(extra))
        else:
            check(True, "no unexpected automation files")

    print("\n--- Stale files removed ---")
    for rel, why in SHOULD_NOT_EXIST:
        check(not (root / rel).exists(), f"{rel} absent", why)

    print("\n--- Feature markers ---")
    for rel, markers in MARKERS.items():
        f = root / rel
        if not f.is_file():
            check(False, f"{rel} (missing, cannot check markers)")
            continue
        text = f.read_text(encoding="utf-8", errors="replace")
        for needle, label in markers:
            check(needle in text, f"{rel}: {label}")

    print("\n--- No automation names a phone directly ---")
    if adir.is_dir():
        for p in sorted(adir.glob("*.yaml")):
            t = p.read_text(encoding="utf-8", errors="replace")
            check("script.farm_alerts" in t, f"{p.name} routes via script")
            check("notify.mobile_app" not in t, f"{p.name} has no hardcoded phone")

    print("\n--- Every alert title carries the farm name ---")
    # Three delivery paths: persistent notification, notify entity, legacy
    # critical service. One missed means one banner with no farm on it.
    fa = root / "farm-alerts-script.yaml"
    if fa.is_file():
        t = fa.read_text(encoding="utf-8", errors="replace")
        n = t.count('title: "{{ alert_title }}"')
        check(n == 3, f"farm-alerts-script.yaml: {n}/3 delivery titles use alert_title",
              "a notification path skips the farm-name prefix")
        check('title: "{{ title }}"' not in t, "farm-alerts-script.yaml: no bare title left")

    print("\n--- Pump switches are guarded ---")
    # The bridge also refuses to start with a bad allow-list - but on a farm
    # that means no sensors and no alerts. Catch it here, before it ships.
    allowed = []
    try:
        tree = ast.parse((root / "farm_bridge.py").read_text(encoding="utf-8"))
        allowed = _module_literal(tree, "MANUAL_CONTROL_CHANNELS")
        excluded = _module_literal(tree, "TASK_MODE_EXCLUDE")
        output_map = _module_literal(tree, "OUTPUT_MAP")
        readable = None not in (allowed, excluded, output_map)
        check(readable, "MANUAL_CONTROL_CHANNELS, TASK_MODE_EXCLUDE, OUTPUT_MAP are literals")
        if readable:
            check(not set(allowed) & set(excluded),
                  f"MANUAL_CONTROL_CHANNELS {tuple(allowed)} has no TASK_MODE_EXCLUDE channel",
                  f"remove {sorted(set(allowed) & set(excluded))}")
            check(set(allowed) <= set(output_map), "every switchable channel is mapped")
        cool = _module_literal(tree, "COOL_DOWN_PUMPS")
        check(cool is not None and allowed is not None and set(cool) <= set(allowed),
              f"COOL_DOWN_PUMPS {cool} are all switchable (physically tested) channels")
    except (OSError, SyntaxError) as e:
        check(False, "farm_bridge.py readable for the allow-list check", str(e)[:70])
        allowed, output_map = [], {}

    print("\n--- Settings writes are allow-listed ---")
    # The bridge may write these six farmhand settings and nothing else. A new
    # key here is a decision, not an edit - so it fails until this list moves.
    expected = {
        "nursery_top_red_24hr_enable", "nursery_top_blue_24hr_enable",
        "nursery_bottom_red_24hr_enable", "nursery_bottom_blue_24hr_enable",
        "cultivation_left_water_24hr_enable", "cultivation_right_water_24hr_enable",
    }
    fh24_switches = {}
    try:
        tree = ast.parse((root / "farm_bridge.py").read_text(encoding="utf-8"))
        writable = _module_literal(tree, "FH24_WRITABLE_KEYS")
        groups = _module_literal(tree, "FH24_GROUPS") or {}
        fh24_switches = _module_literal(tree, "FH24_SWITCHES") or {}
        check(writable is not None and set(writable) == expected,
              "FH24_WRITABLE_KEYS is exactly the six 24-hour flags", str(writable)[:70])
        check(bool(groups) and {k for v in groups.values() for k in v} <= expected,
              "every FH24_GROUPS key is a 24-hour flag")
        tool = ast.parse((root / "tools/farmhand/set_24hr.py").read_text(encoding="utf-8"))
        tool_groups = _module_literal(tool, "GROUPS") or {}
        check(bool(tool_groups) and {k for v in tool_groups.values() for k in v} == expected,
              "tools/farmhand/set_24hr.py writes the same six keys")
    except (OSError, SyntaxError) as e:
        check(False, "allow-lists readable", str(e)[:70])

    print("\n--- Dosing tank defaults and alert topic in step ---")
    # The app's option defaults and the bridge's own must agree, and automation
    # 23 must listen where the bridge sends - a mismatch there drops every
    # dosing alert without an error.
    dosing_names = []
    try:
        tree = ast.parse((root / "farm_bridge.py").read_text(encoding="utf-8"))
        dosing_names = list(_module_literal(tree, "DOSING_DEFAULT_NAMES") or [])
        inputs = list(_module_literal(tree, "DOSING_DEFAULT_INPUTS") or [])
        opts = yaml.safe_load((root / "greenery-bridge/config.yaml").read_text(encoding="utf-8"))["options"]
        check(len(dosing_names) == 4 and opts.get("dosing_tank_names") == dosing_names,
              "dosing_tank_names default matches the bridge", f"{opts.get('dosing_tank_names')}")
        check(opts.get("dosing_tank_inputs") == inputs,
              "dosing_tank_inputs default matches the bridge", f"{opts.get('dosing_tank_inputs')}")
        check(opts.get("dosing_tanks_enabled") == [True] * 4, "every dosing tank enabled by default")
        base = _module_literal(tree, "MQTT_BASE_TOPIC")
        auto = yaml.safe_load((root / "automations/23-dosing-tank-alert.yaml").read_text(encoding="utf-8"))
        topics = [t.get("topic") for t in auto.get("triggers", [])]
        check(topics == [f"{base}/dosing_tanks/alert"],
              "automation 23 listens on the bridge's DOSING_ALERT_TOPIC", f"{topics}")
    except (OSError, SyntaxError, KeyError, TypeError, yaml.YAMLError) as e:
        check(False, "dosing tank defaults readable", str(e)[:70])

    print("\n--- Board IDs come from the options ---")
    # Each farm's boards have their own IDs. One left in code works on 3
    # Corners Farm and nowhere else; an option missing from config.yaml,
    # run.sh or the labels reaches the bridge blank on every farm.
    try:
        tree = ast.parse((root / "farm_bridge.py").read_text(encoding="utf-8"))
        roles = _module_literal(tree, "BOARD_ROLES") or {}
        opts_needed = [opt for opt, _kind, _label in roles.values()]
        check(len(opts_needed) == 6, f"BOARD_ROLES names {len(opts_needed)} options")
        # CAMERA_FALLBACK is exempt: camera ids, replaced at runtime by
        # get_farm_info's camera_aliases on any farm.
        doc = ast.get_docstring(tree, clean=False)
        code = [node for node in tree.body
                if not (isinstance(node, ast.Assign) and len(node.targets) == 1
                        and isinstance(node.targets[0], ast.Name)
                        and node.targets[0].id == "CAMERA_FALLBACK")]
        hard = sorted({n.value for node in code for n in ast.walk(node)
                       if isinstance(n, ast.Constant) and isinstance(n.value, str)
                       and n.value != doc and re.fullmatch(r"[0-9A-F]{12}", n.value)})
        check(not hard, "farm_bridge.py has no board ID in its code", ", ".join(hard))
        cfg = yaml.safe_load((root / "greenery-bridge/config.yaml").read_text(encoding="utf-8"))
        labels = yaml.safe_load((root / "greenery-bridge/translations/en.yaml")
                                .read_text(encoding="utf-8"))["configuration"]
        run_sh = (root / "greenery-bridge/run.sh").read_text(encoding="utf-8")
        for opt in opts_needed:
            check(cfg["options"].get(opt) == "", f"config.yaml: {opt} defaults to blank",
                  f"{cfg['options'].get(opt)!r}")
            check(cfg["schema"].get(opt) == "str?", f"config.yaml: {opt} is an optional string",
                  f"{cfg['schema'].get(opt)!r}")
            check(opt in labels, f"translations: {opt} is a labelled field")
            check(re.search(rf"\b{opt}\b", run_sh) is not None, f"run.sh passes {opt} to the bridge")
    except (OSError, SyntaxError, KeyError, TypeError, yaml.YAMLError) as e:
        check(False, "board ID options readable", str(e)[:70])

    print("\n--- Dashboard switches are guarded ---")
    # A switch shown without a confirmation toggles a pump on one pocket-tap.
    # Tiles also toggle on an ICON tap by default, so both actions need one.
    # A bare switch row in an entities card is a toggle with no confirmation.
    dash_text = {}
    for rel in ["dashboard-controls.yaml", "dashboard-task-mode.yaml",
                "dashboard-cooldown.yaml",
                "farm-dashboard.yaml", "farm-dashboard-mobile.yaml"]:
        p = root / rel
        try:
            doc = yaml.safe_load(p.read_text(encoding="utf-8", errors="replace"))
        except (OSError, yaml.YAMLError):
            continue   # reported by the parse checks
        text = p.read_text(encoding="utf-8", errors="replace")
        dash_text[rel] = text
        bare, unguarded, n = [], [], 0
        presses, unconfirmed = 0, []

        def walk(node):
            nonlocal n, presses
            if isinstance(node, dict):
                if node.get("perform_action") == "button.press":
                    presses += 1
                    if not node.get("confirmation"):
                        unconfirmed.append(str((node.get("target") or {}).get("entity_id")))
                ent = node.get("entity")
                if isinstance(ent, str) and ent.startswith("switch."):
                    n += 1
                    if not all(isinstance(node.get(a), dict) and node[a].get("confirmation")
                               for a in ("tap_action", "icon_tap_action")):
                        unguarded.append(ent)
                for v in node.values():
                    walk(v)
            elif isinstance(node, list):
                for v in node:
                    if isinstance(v, str) and v.startswith("switch."):
                        bare.append(v)
                    walk(v)

        walk(doc)
        if presses:
            check(not unconfirmed, f"{rel}: every button press asks for confirmation",
                  ", ".join(unconfirmed))
        # Farm dashboards must show every tank's level and sensor fault. Refill
        # tracking (Days Since Refill, Refilled) is optional: farms that top the
        # tanks off daily leave it off the phone dashboard.
        if rel in ("farm-dashboard.yaml", "farm-dashboard-mobile.yaml") and dosing_names:
            for name in dosing_names:
                base = "greenery_s_farm_" + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
                for ent in (f"binary_sensor.{base}_level", f"binary_sensor.{base}_sensor_fault"):
                    check(ent in text, f"{rel}: {ent}")
        if n or bare:
            check(not unguarded and not bare,
                  f"{rel}: every switch tap and icon tap asks for confirmation",
                  ", ".join(unguarded + bare))
        if rel == "dashboard-controls.yaml":
            for name, _icon, _pair in fh24_switches.values():
                ent = "switch.greenery_s_farm_" + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")
                check(ent in text, f"{rel}: tile for {name}", f"expected {ent}")
            # Controls only - cameras live on the main mobile dashboard. A
            # camera entity or a link to the Cameras view sneaking back in
            # here is the decision from 2026-11-05 getting undone.
            check("camera." not in text and "farm-cameras" not in text,
                  f"{rel}: no cameras - they live on farm-dashboard-mobile.yaml")

    # Every switchable channel has a tile somewhere: pumps on the Task Mode
    # dashboard, the exhaust fan on Controls. Controls carries exactly what the
    # owner asked for (2026-11-05): Task Mode, Exhaust Fan, the three 24-hour
    # switches. No pump switches, status or equipment rows there.
    if output_map:
        controls = dash_text.get("dashboard-controls.yaml", "")
        task_mode = dash_text.get("dashboard-task-mode.yaml", "")
        for ch in allowed:
            name = output_map[ch][0]
            ent = "switch.greenery_s_farm_" + re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_") + "_switch"
            where = "dashboard-controls.yaml" if ch in CONTROLS_CARD_CHANNELS else "dashboard-task-mode.yaml"
            check(ent in dash_text.get(where, ""), f"{where}: tile for ch{ch} {name}", f"expected {ent}")
        extra = sorted(set(re.findall(r"(switch\.greenery_s_farm_[a-z0-9_]+_switch)", controls))
                       - {"switch.greenery_s_farm_" + re.sub(r"[^a-z0-9]+", "_", output_map[ch][0].lower()).strip("_") + "_switch"
                          for ch in CONTROLS_CARD_CHANNELS if ch in output_map})
        check(not extra, "dashboard-controls.yaml: no output switches beyond the exhaust fan", ", ".join(extra))
        for unwanted in ("sensor.greenery_s_farm_farm_control_status", "title: Key Equipment",
                         "Pumps (Task Mode only)"):
            check(unwanted not in controls, f"dashboard-controls.yaml: nothing extra ({unwanted})")

    print("\n--- Cameras: latest photo only ---")
    # The owner chose no photo history: nothing on disk, ever. A file write in
    # the bridge, or a history option or media map, is that decision undone.
    try:
        bridge_text = (root / "farm_bridge.py").read_text(encoding="utf-8")
        writes = sorted({m.group(0) for m in re.finditer(
            r"\bopen\(|write_bytes|write_text|\.mkdir\(|/media|/share|photo_history", bridge_text)})
        check(not writes, "farm_bridge.py writes no files", ", ".join(writes))
        cfg_text = (root / "greenery-bridge" / "config.yaml").read_text(encoding="utf-8")
        left = [k for k in ("photo_history", "photo_keep_days", "media:rw") if k in cfg_text]
        check(not left, "config.yaml has no photo history options or media map", ", ".join(left))
        cams = _module_literal(ast.parse(bridge_text), "CAMERA_FALLBACK") or {}
        card = (root / "dashboard-cameras.yaml").read_text(encoding="utf-8")
        want = ["camera.greenery_s_farm_" + re.sub(r"[^a-z0-9]+", "_", n.lower()).strip("_") + "_camera"
                for _module, n in cams.values()]
        found = re.findall(r"entity: (camera\.\S+)", card)
        check(len(cams) == 6 and found == want,
              "dashboard-cameras.yaml shows the six cameras in CAMERA_FALLBACK order",
              f"expected {want}")
    except (OSError, SyntaxError) as e:
        check(False, "camera checks readable", str(e)[:70])

    print("\n--- MQTT client ID is never fixed ---")
    # A fixed client ID ("farm-bridge" until 1.5.1) lets a second bridge take
    # this one's connection over, about once a second, for as long as both run:
    # every entity flaps and the database floods. Any literal client_id fails.
    fixed = []
    sources = [root / "farm_bridge.py", root / "greenery-bridge" / "farm_bridge.py",
               *sorted((root / "tools").rglob("*.py")), *sorted((root / "tests").rglob("*.py"))]
    for p in sources:
        try:
            tree = ast.parse(p.read_text(encoding="utf-8", errors="replace"))
        except (OSError, SyntaxError):
            continue   # reported by the presence and parse checks
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            ids = [kw.value for kw in node.keywords if kw.arg == "client_id"]
            if getattr(node.func, "attr", getattr(node.func, "id", None)) == "Client" and node.args:
                ids.append(node.args[0])
            if any(isinstance(v, (ast.Constant, ast.JoinedStr)) for v in ids):
                fixed.append(f"{p.relative_to(root).as_posix()}:{node.lineno}")
    check(not fixed, "no MQTT client is given a fixed client_id", ", ".join(fixed))
    try:
        tree = ast.parse((root / "farm_bridge.py").read_text(encoding="utf-8"))
        fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "make_client_id")
        check("secrets.token_hex" in ast.unparse(fn), "make_client_id() adds a random part every start")
    except (OSError, SyntaxError, StopIteration) as e:
        check(False, "make_client_id() present in farm_bridge.py", str(e)[:70])

    print("\n--- Legacy uninstaller removes what the installer registers ---")
    try:
        names = [re.search(r'^\$taskName = "([^"]+)"', (root / rel).read_text(encoding="utf-8"), re.M)
                 for rel in ("legacy/windows-installer/install/Install-FarmBridge.ps1",
                             "legacy/windows-installer/install/Uninstall-FarmBridge.ps1")]
        check(None not in names and names[0].group(1) == names[1].group(1),
              "Uninstall-FarmBridge.ps1 removes the task name Install-FarmBridge.ps1 registers",
              str([n.group(1) if n else None for n in names]))
    except OSError as e:
        check(False, "legacy installer scripts readable", str(e)[:70])

    print("\n--- YAML parses ---")
    bdir = root / "greenery-bridge"
    for p in (sorted(root.glob("*.yaml"))
              + sorted(adir.glob("*.yaml") if adir.is_dir() else [])
              + sorted(bdir.glob("*.yaml")) + sorted(bdir.glob("translations/*.yaml"))):
        try:
            yaml.safe_load(p.read_text(encoding="utf-8", errors="replace"))
            check(True, p.relative_to(root).as_posix())
        except Exception as e:
            check(False, p.relative_to(root).as_posix(), str(e)[:70])

    print("\n--- Python parses ---")
    for rel in ["farm_bridge.py", "tools/dump-relay.py", "tools/discover-farmhand-api.py",
                "tools/render-farm-yaml.py", "tools/farmhand/dump_settings.py",
                "tools/farmhand/set_24hr.py", "tools/farmhand/dosing_levels.py",
                "tools/farmhand/dump_cameras.py", "tools/farmhand/hvac_logger.py",
                "tests/test_dosing_tanks.py", "tests/conftest.py", "tests/test_cameras.py",
                "tests/test_duplicate_bridge.py"]:
        p = root / rel
        if not p.is_file():
            check(False, f"{rel} (missing)")
            continue
        try:
            ast.parse(p.read_text(encoding="utf-8", errors="replace"))
            check(True, rel)
        except SyntaxError as e:
            check(False, rel, f"line {e.lineno}: {e.msg}")

    print("\n--- Add-on bridge copy matches root ---")
    a = root / "farm_bridge.py"
    b = root / "greenery-bridge" / "farm_bridge.py"
    if a.is_file() and b.is_file():
        same = (a.read_bytes().replace(b"\r\n", b"\n") ==
                b.read_bytes().replace(b"\r\n", b"\n"))
        check(same, "greenery-bridge/farm_bridge.py is identical to the root copy",
              "they have DRIFTED - copy the root one over it")
    else:
        check(False, "both copies of farm_bridge.py present")

    print("\n--- Release metadata in sync ---")
    # Supervisor offers an update only when config.yaml's version rises, and
    # the CHANGELOG is what the update dialog shows. A version with no entry,
    # or an entry with no version bump, is a release nobody can read or get.
    cfg, log_md = bdir / "config.yaml", bdir / "CHANGELOG.md"
    try:
        version = str(yaml.safe_load(cfg.read_text(encoding="utf-8"))["version"])
        top = next((ln[3:].strip() for ln in log_md.read_text(encoding="utf-8").splitlines()
                    if ln.startswith("## ")), None)
        check(version == top,
              f"config.yaml version {version} is the top CHANGELOG entry",
              f"CHANGELOG starts at {top}")
    except (OSError, KeyError, TypeError, yaml.YAMLError) as e:
        check(False, "config.yaml version readable", str(e)[:70])

    print("\n--- Farm slug identical in bridge and render tool ---")
    # The render tool predicts the entity IDs the bridge's device name produces.
    # If the two slug functions disagree, rendered automations name entities
    # that do not exist - and a trigger on a missing entity never fires.
    bodies = []
    for rel in ["farm_bridge.py", "tools/render-farm-yaml.py"]:
        p = root / rel
        try:
            fn = next(n for n in ast.walk(ast.parse(p.read_text(encoding="utf-8")))
                      if isinstance(n, ast.FunctionDef) and n.name == "farm_slug")
            bodies.append(ast.dump(ast.Module(body=fn.body[1:], type_ignores=[])))
        except (OSError, SyntaxError, StopIteration):
            bodies.append(None)
    check(None not in bodies and bodies[0] == bodies[1],
          "farm_slug() matches in farm_bridge.py and tools/render-farm-yaml.py",
          "they have DRIFTED - rendered YAML would reference the wrong entity IDs")

    print("\n--- Size sanity ---")
    fb = root / "farm_bridge.py"
    if fb.is_file():
        n = len(fb.read_text(encoding="utf-8", errors="replace").splitlines())
        check(n >= 2865, f"farm_bridge.py is {n} lines (expect ~2903)",
              "too short - a patch is probably missing")
    rm = root / "README.md"
    if rm.is_file():
        n = len(rm.read_text(encoding="utf-8", errors="replace").splitlines())
        check(n >= 1355, f"README.md is {n} lines (expect ~1388)",
              "too short - doc updates missing")

    print("\n" + "=" * 62)
    if ok:
        print("ALL CHECKS PASSED - safe to tell people the repo is ready.")
    else:
        print("FAILURES ABOVE. Do not announce yet.")
        print("Send this output to Claude and it will tell you what is missing.")
    print("=" * 62)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
