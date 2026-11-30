#!/usr/bin/env bash
# Rofi Wi-Fi + VPN picker for the waybar network module (replaces nm-applet's
# unscrollable tray menu; nm-applet stays as the secret agent and for setup).
#
# Lists networks NetworkManager already knows about (instant), strongest first,
# with the connected one on top, followed by NetworkManager VPN profiles
# (select one to toggle it). Kicks off a background rescan so the next open is fresh.

theme=~/.config/rofi/themes/wifi.rasi
dim='#6c7086'

notify() { notify-send -a wifi-menu "${2:-Wi-Fi}" "$1"; }  # message [title]
escape_markup() { local s=${1//&/&amp;}; s=${s//</&lt;}; printf '%s' "${s//>/&gt;}"; }

nmcli device wifi rescan >/dev/null 2>&1 &

# One entry per SSID: keep the strongest signal, remember if we're on it.
declare -A signal security connected
while IFS=: read -r in_use sig sec ssid; do
    ssid=${ssid//\\:/:}       # nmcli -t escapes ':' as '\:'
    ssid=${ssid//\\\\/\\}     # ...and '\' as '\\'
    [[ -z $ssid ]] && continue  # hidden networks
    [[ $in_use == '*' ]] && connected[$ssid]=1
    if (( sig > ${signal[$ssid]:-0} )); then
        signal[$ssid]=$sig
        security[$ssid]=$sec
    fi
done < <(nmcli -t -f IN-USE,SIGNAL,SECURITY,SSID device wifi list --rescan no)

# Connected first, then by signal strength.
mapfile -t ssids < <(
    for s in "${!signal[@]}"; do
        printf '%d\t%03d\t%s\n' "${connected[$s]:-0}" "${signal[$s]}" "$s"
    done | sort -t $'\t' -k1,1nr -k2,2nr | cut -f3-
)
(( ${#ssids[@]} )) || { notify "No networks found"; exit; }

# NetworkManager VPN profiles (OpenVPN etc. and WireGuard), and which are up.
declare -A vpn_up
vpns_up=() vpns_down=()
while IFS=: read -r name type; do
    [[ $type == vpn || $type == wireguard ]] && vpn_up[${name//\\:/:}]=1
done < <(nmcli -t -f NAME,TYPE connection show --active)
while IFS=: read -r name type; do
    [[ $type == vpn || $type == wireguard ]] || continue
    name=${name//\\:/:}
    if [[ -n ${vpn_up[$name]} ]]; then vpns_up+=("$name"); else vpns_down+=("$name"); fi
done < <(nmcli -t -f NAME,TYPE connection show)

# Menu rows, with what each one refers to (kind + name) in parallel arrays.
kinds=() names=() rows=() active=()
add_row() {  # kind name row-markup is-active
    kinds+=("$1") names+=("$2") rows+=("$3")
    [[ -n $4 ]] && active+=("$(( ${#rows[@]} - 1 ))")
}
wifi_row() {
    local s=$1 sig=${signal[$1]} icon row
    if   (( sig >= 75 )); then icon=$'\U000f0928'
    elif (( sig >= 50 )); then icon=$'\U000f0925'
    elif (( sig >= 25 )); then icon=$'\U000f0922'
    else                       icon=$'\U000f091f'
    fi
    row="$icon  $(escape_markup "$s")"
    [[ -n ${security[$s]} ]] && row+="  <span color='$dim'>"$'\U000f033e'"</span>"
    [[ -n ${connected[$s]} ]] && row+="  <span color='$dim'>connected</span>"
    printf '%s' "$row"
}
vpn_row() {
    local row=$'\U000f0582'"  $(escape_markup "$1")  <span color='$dim'>vpn</span>"
    [[ -n ${vpn_up[$1]} ]] && row+="  <span color='$dim'>connected</span>"
    printf '%s' "$row"
}

# Order: connected Wi-Fi, VPNs (active first), then the other Wi-Fi networks.
for s in "${ssids[@]}"; do [[ -n ${connected[$s]} ]] && add_row wifi "$s" "$(wifi_row "$s")" 1; done
for v in "${vpns_up[@]}"; do add_row vpn "$v" "$(vpn_row "$v")" 1; done
for v in "${vpns_down[@]}"; do add_row vpn "$v" "$(vpn_row "$v")"; done
for s in "${ssids[@]}"; do [[ -z ${connected[$s]} ]] && add_row wifi "$s" "$(wifi_row "$s")"; done

choice=$(printf '%s\n' "${rows[@]}" |
    rofi -dmenu -i -no-custom -markup-rows -format i -p $'\U000f05a9' \
         ${active:+-a "$(IFS=,; echo "${active[*]}")"} -theme "$theme") || exit

# VPN: toggle it. Secrets prompts (if any) come from nm-applet's secret agent.
if [[ ${kinds[$choice]} == vpn ]]; then
    vpn=${names[$choice]}
    if [[ -n ${vpn_up[$vpn]} ]]; then
        nmcli connection down id "$vpn" >/dev/null 2>&1 &&
            notify "Disconnected from $(escape_markup "$vpn")" VPN
    elif out=$(nmcli connection up id "$vpn" 2>&1); then
        notify "Connected to $(escape_markup "$vpn")" VPN
    else
        notify "Couldn't connect to $(escape_markup "$vpn")"$'\n'"$(escape_markup "${out##*Error: }")" VPN
    fi
    exit
fi

ssid=${names[$choice]}
[[ -n ${connected[$ssid]} ]] && exit

# Saved profile (NetworkManager names them after the SSID by default): just bring it up.
# If it needs secrets it doesn't have, nm-applet (running as secret agent) will ask.
if nmcli -g NAME connection show | sed 's/\\:/:/g' | grep -qxF -- "$ssid"; then
    if out=$(nmcli connection up id "$ssid" 2>&1); then
        notify "Connected to $(escape_markup "$ssid")"
    else
        notify "Couldn't connect to $(escape_markup "$ssid")"$'\n'"$(escape_markup "${out##*Error: }")"
    fi
    exit
fi

case ${security[$ssid]} in
    *802.1X*)
        notify "$(escape_markup "$ssid") uses enterprise login (802.1X)."$'\n'"Set it up from the nm-applet tray icon."
        exit ;;
    '')
        args=() ;;
    *)
        # Note: the password is briefly visible in this process's command line
        # (/proc/PID/cmdline) while nmcli runs. Fine on a single-user laptop.
        pw=$(rofi -dmenu -password -p "Password" -theme "$theme" -theme-str 'listview { enabled: false; }' </dev/null) || exit
        args=(password "$pw") ;;
esac

if out=$(nmcli device wifi connect "$ssid" "${args[@]}" 2>&1); then
    notify "Connected to $(escape_markup "$ssid")"
else
    # Don't leave a broken profile (e.g. wrong password) behind.
    nmcli connection delete id "$ssid" >/dev/null 2>&1
    notify "Couldn't connect to $(escape_markup "$ssid")"$'\n'"$(escape_markup "${out##*Error: }")"
fi
