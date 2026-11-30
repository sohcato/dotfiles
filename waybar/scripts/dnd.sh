#!/usr/bin/env bash
# Waybar DND button backed by mako's "dnd" mode.
#   dnd.sh         -> print status JSON for waybar
#   dnd.sh toggle  -> toggle mode and refresh the module (signal 8)

if [[ $1 == toggle ]]; then
    makoctl mode -t dnd >/dev/null
    pkill -RTMIN+8 waybar
    exit
fi

if makoctl mode | grep -qx dnd; then
    echo '{"text": "󰽥", "class": "on", "tooltip": "Do not disturb: on"}'
else
    echo '{"text": "", "class": "off", "tooltip": "Do not disturb: off"}'
fi
