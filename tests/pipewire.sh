#!/bin/sh
# Run inside dbus-run-session with the installed venv python and application path.
set -eu
runtime=$(mktemp -d)
export XDG_RUNTIME_DIR="$runtime" PIPEWIRE_RUNTIME_DIR="$runtime" PULSE_RUNTIME_PATH="$runtime/pulse"
export XDG_CONFIG_HOME="$runtime/config" XDG_STATE_HOME="$runtime/state" XDG_CACHE_HOME="$runtime/cache"
export PULSE_SERVER="unix:$runtime/pulse/native"
mkdir -p "$PULSE_RUNTIME_PATH"
pipewire >"$runtime/core.log" 2>&1 & core=$!
wireplumber >"$runtime/policy.log" 2>&1 & policy=$!
pipewire-pulse >"$runtime/pulse.log" 2>&1 & server=$!
cleanup() {
    result=$?
    if [ "$result" != 0 ]; then tail -n 8 "$runtime/core.log" "$runtime/policy.log" "$runtime/pulse.log"; fi
    kill "$server" "$policy" "$core" 2>/dev/null || true
    wait || true
}
trap cleanup EXIT
i=0
until pactl info >/dev/null 2>&1; do
    i=$((i+1)); [ "$i" -lt 60 ] || exit 1
    sleep .15
done
pactl info | sed -n '/^Server Name:/p'
pactl load-module module-null-sink sink_name=sounddeck_baseline >/dev/null
i=0
until pactl set-default-sink sounddeck_baseline 2>/dev/null; do
    i=$((i+1)); [ "$i" -lt 60 ] || exit 1
    sleep .15
done
"$1" "$(dirname "$0")/smoke.py" "$2"
"$1" "$(dirname "$0")/pulse_route.py" "$2"
