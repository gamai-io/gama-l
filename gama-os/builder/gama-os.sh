#!/usr/bin/env bash
# GAMA-OS BUILDER - one kernel, all roles
# usage: sudo ./gama-os.sh [build] <role> [--brand "NAME"] [--url http://...]
# role: kiosk | terminal | pro | node
# This is a provisioning script for an already-installed Linux, not an OS image.
set -e

if [ "${1:-}" = "build" ]; then shift; fi        # accept the form the README used to show
ROLE="${1:-kiosk}"
BRAND="${GAMA_BRAND:-GAMA TRADE}"
URL="${GAMA_URL:-http://127.0.0.1:9443}"

log()  { echo -e "\033[1;32m[GAMA-OS] $*\033[0m"; }
err()  { echo -e "\033[1;31m[GAMA-OS][ERR] $*\033[0m" >&2; exit 1; }

if command -v lsb_release >/dev/null; then DIST=$(lsb_release -si)
elif [ -f /etc/os-release ]; then . /etc/os-release; DIST="${NAME%% *}"
else DIST="unknown"; fi
log "GAMA-OS build | role=$ROLE | dist=$DIST | brand=$BRAND"

install_alpine_basics() {
  command -v apk >/dev/null || err "role $ROLE needs Alpine (apk not found on $DIST). Use 'pro' on Debian, or install the packages yourself and re-run."
  apk add --no-cache alpine-base bash curl iptables tailscale nodejs npm \
    freerdp firefox || err "apk add failed; nothing was left half-configured on purpose"
}

install_debian_basics() {
  export DEBIAN_FRONTEND=noninteractive
  apt-get update -qq
  apt-get install -y -qq curl openvpn iptables git python3-pip || err "apt-get failed"
}

provision_tailscale() {
  command -v tailscale >/dev/null || return 0
  tailscale up --accept-routes=false --shields-up=false --operator=$USER 2>/dev/null \
    || log "tailscale up is not automatic - do it manually: sudo tailscale up"
}

kiosk_setup() {
  log "Kiosk setup - locking onto: $URL"
  cat > /tmp/gama_kiosk.sh <<EOF
#!/bin/sh
# GAMA-OS KIOSK launcher
while true; do
  firefox --kiosk "$URL" --fullscreen --no-remote
  sleep 3
done
EOF
  mv /tmp/gama_kiosk.sh /usr/local/bin/gama-kiosk
  chmod +x /usr/local/bin/gama-kiosk
  # autostart (Alpine OpenRC or systemd)
  if command -v rc-service >/dev/null; then
    cat > /etc/init.d/gama-kiosk <<'SVC'
#!/sbin/openrc-run
command="/usr/local/bin/gama-kiosk"
pidfile="/run/gama-kiosk.pid"
SVC
    chmod +x /etc/init.d/gama-kiosk
    rc-update add gama-kiosk default 2>/dev/null || true
  else
    cat > /etc/systemd/system/gama-kiosk.service <<'SVC'
[Unit] Description=GAMA-OS Kiosk After=network-online.target
[Service] ExecStart=/usr/local/bin/gama-kiosk Restart=always User=${SUDO_USER:-$USER}
[Install] WantedBy=multi-user.target
SVC
    systemctl daemon-reload; systemctl enable gama-kiosk 2>/dev/null || true
  fi
}

terminal_setup() {
  log "Terminal setup - web UI + secured GUI"
  kiosk_setup
}

pro_setup() {
  log "PRO setup - full system (like our Linux3)"
  install_debian_basics
  install_alpine_basics
  provision_tailscale
}

node_setup() {
  log "NODE setup - service node (beszel, bus, semantic bridge)"
  provision_tailscale
  command -v curl >/dev/null || install_alpine_basics
  mkdir -p /opt/beszel-agent
}

case "$ROLE" in
  kiosk)     install_alpine_basics; provision_tailscale; kiosk_setup ;;
  terminal)  install_alpine_basics; provision_tailscale; terminal_setup ;;
  pro)       pro_setup ;;
  node)      node_setup ;;
  *) err "unknown role: $ROLE" ;;
esac

if [ "$ROLE" = "kiosk" ] || [ "$ROLE" = "terminal" ]; then
  command -v firefox >/dev/null || err "firefox is missing, so the $ROLE loop cannot start. Install it and re-run."
  command -v "$(command -v Xorg >/dev/null && echo Xorg || echo Xvfb)" >/dev/null \
    || log "warning: no X server found; the kiosk will not show until one runs"
fi

log "GAMA-OS ($ROLE) provisioned on $DIST. Brand: $BRAND"
log "This script provisions a host; it does not build an image. Next: pip install gama-l"
