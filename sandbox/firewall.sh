#!/usr/bin/env bash
# Runs on the throwaway runner VM. Containers may reach public DNS, HTTP and HTTPS only.
# Cloud metadata, the runner host and private networks are off limits.
set -euo pipefail
NET=$1
SUBNET=$(docker network inspect -f '{{(index .IPAM.Config 0).Subnet}}' "$NET")
sudo iptables -F DOCKER-USER
r() { sudo iptables -A DOCKER-USER -s "$SUBNET" "$@"; }
sudo iptables -A DOCKER-USER -d "$SUBNET" -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
for d in 169.254.0.0/16 168.63.129.16/32 10.0.0.0/8 172.16.0.0/12 192.168.0.0/16 100.64.0.0/10; do r -d "$d" -j REJECT; done
r -p udp --dport 53 -j RETURN
r -p tcp -m multiport --dports 53,80,443 -j RETURN
r -j REJECT
# Traffic from a container to the runner VM itself goes through INPUT, not DOCKER-USER.
sudo iptables -I INPUT -s "$SUBNET" -j REJECT
