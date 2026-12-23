#!/usr/bin/env bash
# Runs on the throwaway runner VM. Containers may reach two public DNS servers, and public HTTP and HTTPS.
# Cloud metadata, the runner itself, private networks and all IPv6 are off limits.
# Any command that fails stops the job before a single guide step runs.
set -euo pipefail
NET=$1
# Match on the network interface, not the source address, which a container could spoof.
BR=$(docker network inspect -f '{{index .Options "com.docker.network.bridge.name"}}' "$NET")
[ -n "$BR" ] || BR="br-$(docker network inspect -f '{{.Id}}' "$NET" | cut -c1-12)"
ip link show "$BR" > /dev/null

# Our rules are useless if nothing sends traffic through them.
sudo iptables -C FORWARD -j DOCKER-USER

sudo iptables -F DOCKER-USER
r() { sudo iptables -A DOCKER-USER "$@"; }
# Into the containers: answers only.
r -o "$BR" -m conntrack --ctstate ESTABLISHED,RELATED -j RETURN
r -o "$BR" -j REJECT
# Out of the containers. DNS goes to the two servers runner.py sets, so port 53 is not a way out to anywhere.
for d in 1.1.1.1 8.8.8.8; do
  r -i "$BR" -d "$d" -p udp --dport 53 -j RETURN
  r -i "$BR" -d "$d" -p tcp --dport 53 -j RETURN
done
for d in 0.0.0.0/8 10.0.0.0/8 100.64.0.0/10 127.0.0.0/8 168.63.129.16/32 169.254.0.0/16 172.16.0.0/12 \
         192.168.0.0/16 198.18.0.0/15 224.0.0.0/4 240.0.0.0/4; do
  r -i "$BR" -d "$d" -j REJECT
done
r -i "$BR" -p tcp -m multiport --dports 80,443 -j RETURN
r -i "$BR" -j REJECT
# Traffic from a container to the runner VM itself goes through INPUT, not DOCKER-USER.
sudo iptables -I INPUT 1 -i "$BR" -j REJECT

# IPv6 link-local addresses exist even on an IPv4-only network, and would reach the runner.
sudo ip6tables -I INPUT 1 -i "$BR" -j REJECT
sudo ip6tables -I FORWARD 1 -i "$BR" -j REJECT
sudo ip6tables -I FORWARD 1 -o "$BR" -j REJECT

sudo iptables -S DOCKER-USER
