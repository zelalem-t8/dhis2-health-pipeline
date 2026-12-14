#!/usr/bin/env bash
set -euo pipefail

UV_VERSION=0.12.1
export DEBIAN_FRONTEND=noninteractive

log() { echo "[dhis2-prepare] $*" >&2; }

log "installing packages"
apt-get update -y
apt-get install -y docker.io docker-compose-v2 postgresql-client make curl python3 sudo iptables-persistent
systemctl enable --now docker

if ! command -v uv >/dev/null || [[ "$(uv --version | awk '{print $2}')" != "$UV_VERSION" ]]; then
  log "installing uv $UV_VERSION"
  curl -LsSf "https://astral.sh/uv/$UV_VERSION/install.sh" | env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 INSTALLER_NO_MODIFY_PATH=1 sh
fi

mem_mb=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo)
swap_gb=2
if (( mem_mb < 2048 )); then swap_gb=4; fi
if [[ ! -f /swapfile ]]; then
  log "adding $swap_gb GB swap (memory: $mem_mb MB)"
  fallocate -l "${swap_gb}G" /swapfile
  chmod 600 /swapfile
  mkswap /swapfile >/dev/null
  if swapon /swapfile; then
    echo '/swapfile none swap sw 0 0' >> /etc/fstab
  else
    log "swap is not supported on this filesystem; continuing without it"
    rm -f /swapfile
  fi
fi

if ! id dhis2 >/dev/null 2>&1; then
  log "creating service user dhis2"
  useradd --system --home-dir /var/lib/dhis2 --create-home --shell /usr/sbin/nologin dhis2
fi

for port in 80 443; do
  if ! iptables -C INPUT -p tcp --dport "$port" -m state --state NEW -j ACCEPT 2>/dev/null; then
    log "opening port $port in the host firewall"
    reject=$(iptables -L INPUT --line-numbers -n | awk '/REJECT/ {print $1; exit}')
    if [[ -n "$reject" ]]; then
      iptables -I INPUT "$reject" -p tcp --dport "$port" -m state --state NEW -j ACCEPT
    else
      iptables -A INPUT -p tcp --dport "$port" -m state --state NEW -j ACCEPT
    fi
  fi
done
netfilter-persistent save >/dev/null

mkdir -p /opt/dhis2/releases /etc/dhis2-health
chmod 700 /etc/dhis2-health
log "host ready"
