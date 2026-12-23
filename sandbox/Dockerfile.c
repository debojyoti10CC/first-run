# Machine C: the same Ubuntu as A with nearly nothing on it, plus only what the guide says to have first.
# If a guide works on A and fails here on a missing command, the guide forgot to mention that command.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
# Comes from the fixed table in runner.py, never straight from a guide.
ARG PACKAGES=""
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl git sudo $PACKAGES \
 && useradd -m -s /bin/bash newcomer \
 && echo 'newcomer ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/newcomer
# The stock .bashrc stops at once in a non-interactive shell, so `source ~/.bashrc` in a guide would do nothing.
RUN sed -i '/^case \$- in/,/^esac/d' /home/newcomer/.bashrc
USER newcomer
WORKDIR /home/newcomer
