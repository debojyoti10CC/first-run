#!/usr/bin/env bash
# Builds the clean machines and the closed network on a throwaway runner. Usage: setup.sh "packages for machine c"
set -euo pipefail
[ "${GITHUB_ACTIONS:-}" = true ] && [ "${RUNNER_ENVIRONMENT:-}" = github-hosted ] || { echo "Only for a GitHub-hosted runner."; exit 1; }
cd "$(dirname "$0")"
packages= tools=
for w in ${1:-}; do case $w in +*) tools+=" ${w#+}" ;; *) packages+=" $w" ;; esac; done
docker build -q -t fr-a -f Dockerfile.a . &
docker build -q -t fr-b -f Dockerfile.b . &
docker build -q -t fr-c -f Dockerfile.c --build-arg PACKAGES="$packages" --build-arg TOOLS="$tools" . &
wait
docker image inspect fr-a fr-b fr-c > /dev/null
docker network create --opt com.docker.network.bridge.name=fr0 --opt com.docker.network.bridge.enable_icc=false fr-net
bash firewall.sh fr-net
