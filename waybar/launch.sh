#!/usr/bin/env bash

# Terminate existing waybar instances
pkill waybar

# Wait until previous waybar processes have fully terminated
while [ pgrep waybar >/dev/null ]; do 
    sleep 0.1
done

# Run waybar as a background process
waybar &
