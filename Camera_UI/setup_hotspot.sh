#!/bin/bash
# Make the Raspberry Pi create its own Wi-Fi network, so a phone can connect to it in the
# field and open the camera web page at  http://10.42.0.1:8080
#
#   Turn on:   bash setup_hotspot.sh on  [network name]  [password]
#              e.g.  bash setup_hotspot.sh on NestCam bittern2026
#   Turn off:  bash setup_hotspot.sh off     (go back to joining normal Wi-Fi / phone hotspot)
#   Status:    bash setup_hotspot.sh status
#
# The hotspot stays on after a restart. The password needs at least 8 characters.
#
# NOTE: if you are connected to the Pi over Wi-Fi (SSH), the connection drops when the
# hotspot turns on. Join the new Wi-Fi network, then:  ssh <user>@10.42.0.1

set -e
CON=NestCamHotspot
ACTION="$1"

case "$ACTION" in
  on)
    SSID="${2:-NestCam}"
    PASS="${3:-}"
    if [ ${#PASS} -lt 8 ]; then
        echo "Please give a Wi-Fi password with at least 8 characters, e.g.:"
        echo "    bash setup_hotspot.sh on $SSID mypassword123"
        exit 1
    fi
    if ! command -v nmcli > /dev/null; then
        echo "NetworkManager (nmcli) is not installed on this system."
        exit 1
    fi
    # sharing the connection needs dnsmasq; install it now, while there is still internet
    if ! command -v dnsmasq > /dev/null; then
        echo "Installing dnsmasq-base (needed for the hotspot)..."
        sudo apt-get install -y dnsmasq-base
    fi
    sudo nmcli connection delete "$CON" > /dev/null 2>&1 || true
    sudo nmcli connection add type wifi ifname wlan0 con-name "$CON" ssid "$SSID" \
        802-11-wireless.mode ap 802-11-wireless.band bg \
        ipv4.method shared ipv6.method disabled \
        wifi-sec.key-mgmt wpa-psk wifi-sec.proto rsn wifi-sec.pairwise ccmp \
        wifi-sec.group ccmp wifi-sec.psk "$PASS" \
        connection.autoconnect yes connection.autoconnect-priority 100 > /dev/null
    echo
    echo "Turning the hotspot on now. If you are connected over Wi-Fi, this session will stop."
    echo "Then: join the Wi-Fi '$SSID' (password: $PASS) and open  http://10.42.0.1:8080"
    echo "      SSH:  ssh $(id -un)@10.42.0.1"
    sleep 2
    sudo nmcli connection up "$CON"
    ;;
  off)
    sudo nmcli connection modify "$CON" connection.autoconnect no > /dev/null 2>&1 || true
    echo "Hotspot off. The Pi will join its normal Wi-Fi again (this session may stop)."
    sleep 2
    sudo nmcli connection down "$CON" > /dev/null 2>&1 || true
    ;;
  status)
    nmcli -f NAME,TYPE,DEVICE,AUTOCONNECT connection show
    echo
    nmcli -f DEVICE,STATE,CONNECTION device status
    ;;
  *)
    echo "Usage: bash setup_hotspot.sh on <network name> <password> | off | status"
    exit 1
    ;;
esac
