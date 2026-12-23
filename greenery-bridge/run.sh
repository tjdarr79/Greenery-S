#!/usr/bin/with-contenv bashio
# ---------------------------------------------------------------------------
# Greenery S Farm Bridge - add-on entrypoint
#
# The whole point of running this as an add-on: Supervisor already knows the
# MQTT broker's address and credentials, so the operator never types them.
# That single fact removes the most failure-prone step in the manual setup -
# the homeassistant.local / wrong-password problem that the Windows installer
# needs a third of its code to defend against.
# ---------------------------------------------------------------------------

set -e

bashio::log.info "Greenery S Farm Bridge starting..."

# --- Farm identity --------------------------------------------------------
# Becomes the HA device name, so it decides a fresh install's entity IDs.
export FARM_NAME="$(bashio::config 'farm_name')"
bashio::log.info "Farm name: ${FARM_NAME}"

# --- Farm endpoint --------------------------------------------------------
FARM_HOST=$(bashio::config 'farm_host')
FARM_PORT=$(bashio::config 'farm_port')
export FARM_SSE_URL="http://${FARM_HOST}:${FARM_PORT}/farm-data"
# Task Mode commands go to the same controller. Without this the bridge falls
# back to its built-in 192.168.200.200, and a farm on any other address would
# get working sensors but Task Mode buttons that POST to the wrong host.
export FARM_CONTROL_URL="http://${FARM_HOST}:${FARM_PORT}/farm-control"
bashio::log.info "Farm endpoint: ${FARM_SSE_URL}"

# --- MQTT: Supervisor first, manual override second -----------------------
MQTT_HOST=$(bashio::config 'mqtt_host')

if bashio::var.has_value "${MQTT_HOST}"; then
    bashio::log.info "Using the MQTT broker configured in the add-on options"
    export FARM_MQTT_HOST="${MQTT_HOST}"
    export FARM_MQTT_PORT="$(bashio::config 'mqtt_port')"
    export FARM_MQTT_USER="$(bashio::config 'mqtt_user')"
    export FARM_MQTT_PASS="$(bashio::config 'mqtt_password')"

    if [ "${FARM_MQTT_PORT}" = "0" ] || [ -z "${FARM_MQTT_PORT}" ]; then
        export FARM_MQTT_PORT="1883"
    fi

elif bashio::services.available "mqtt"; then
    bashio::log.info "Using the MQTT broker supplied by Home Assistant"
    export FARM_MQTT_HOST="$(bashio::services mqtt 'host')"
    export FARM_MQTT_PORT="$(bashio::services mqtt 'port')"
    export FARM_MQTT_USER="$(bashio::services mqtt 'username')"
    export FARM_MQTT_PASS="$(bashio::services mqtt 'password')"

else
    bashio::log.fatal "No MQTT broker found."
    bashio::log.fatal ""
    bashio::log.fatal "Fix it one of these two ways:"
    bashio::log.fatal "  1. Install and START the Mosquitto broker add-on."
    bashio::log.fatal "     Nothing else needed - this add-on picks it up."
    bashio::log.fatal "  2. Or fill in mqtt_host / mqtt_user / mqtt_password"
    bashio::log.fatal "     in this add-on's Configuration tab."
    bashio::exit.nok
fi

bashio::log.info "MQTT broker: ${FARM_MQTT_HOST}:${FARM_MQTT_PORT}"

# --- Reachability check ---------------------------------------------------
# Checked here rather than left to the bridge's retry loop, because "cannot
# reach the farm" and "broker refused us" look identical in a reconnect log
# and send people hunting the wrong problem.
if command -v nc >/dev/null 2>&1 && ! nc -z -w 5 "${FARM_HOST}" "${FARM_PORT}" 2>/dev/null; then
    bashio::log.warning "Cannot reach the farm at ${FARM_HOST}:${FARM_PORT}"
    bashio::log.warning "The bridge will keep retrying. Check that the hub"
    bashio::log.warning "controller is powered and on this network, and that"
    bashio::log.warning "farm_host in the Configuration tab is correct."
fi

# --- Log level ------------------------------------------------------------
case "$(bashio::config 'log_level')" in
    debug)   export FARM_LOG_LEVEL="DEBUG" ;;
    warning) export FARM_LOG_LEVEL="WARNING" ;;
    error)   export FARM_LOG_LEVEL="ERROR" ;;
    *)       export FARM_LOG_LEVEL="INFO" ;;
esac

# Investigation only: log the first events of /farm-monitoring. The bridge
# reads that stream either way.
if bashio::config.true 'log_farm_monitoring'; then
    export FARM_LOG_MONITORING="1"
fi

# --- Dosing tank level sensors -------------------------------------------
# The three per-tank lists go over as JSON, so a tank name may hold any
# character. The bridge falls back to each default if one is missing.
OPTIONS=/data/options.json
export FARM_DOSING_TANK_NAMES="$(jq -c '.dosing_tank_names // empty' "${OPTIONS}")"
export FARM_DOSING_TANK_INPUTS="$(jq -c '.dosing_tank_inputs // empty' "${OPTIONS}")"
export FARM_DOSING_TANKS_ENABLED="$(jq -c '.dosing_tanks_enabled // empty' "${OPTIONS}")"
export FARM_DOSING_LEVEL_LOW_VALUE="$(bashio::config 'dosing_level_low_value')"
export FARM_DOSING_LEVEL_WINDOW_S="$(bashio::config 'dosing_level_window_s')"
export FARM_DOSING_SENSOR_FAULT_CHANGES_PER_HOUR="$(bashio::config 'dosing_sensor_fault_changes_per_hour')"
export FARM_DOSING_SILENT_DAYS="$(bashio::config 'dosing_silent_days')"

# --- Board IDs -------------------------------------------------------------
# Each as FARM_<OPTION>, e.g. FARM_OUTPUT_ID. Read with jq so a blank or
# missing option arrives as an empty string, never "null": blank means the
# bridge finds the board itself, or for the dosing boards logs the candidates.
for opt in environmental_id input_id output_id cultivation_dosing_id \
           nursery_dosing_id dosing_tank_level_id; do
    export "FARM_${opt^^}=$(jq -r --arg k "${opt}" '.[$k] // empty' "${OPTIONS}")"
done

bashio::log.info "Starting bridge"
exec /opt/venv/bin/python3 -u /app/farm_bridge.py
