FROM node:24-bookworm-slim AS node
FROM rust:1-slim-bookworm AS rust
FROM ghcr.io/astral-sh/uv:0.12.5 AS uv

# Machine C: the same Ubuntu as A with nearly nothing on it, plus only what the guide says to have first.
# If a guide works on A and fails here on a missing command, the guide forgot to mention that command.
FROM ubuntu:24.04
ENV DEBIAN_FRONTEND=noninteractive
# Current tools as their makers ship them, kept off PATH until they are linked in.
COPY --from=node /usr/local/bin/ /opt/node/bin/
COPY --from=node /usr/local/lib/node_modules/ /opt/node/lib/node_modules/
COPY --from=rust /usr/local/cargo/bin/ /opt/rust/bin/
COPY --from=rust /usr/local/rustup/ /opt/rustup/
COPY --from=uv /uv /uvx /opt/uv/bin/
# Both come from the fixed table in runner.py, never straight from a guide.
ARG PACKAGES=""
ARG TOOLS=""
RUN apt-get update && apt-get install -y --no-install-recommends ca-certificates curl git sudo libatomic1 $PACKAGES \
 && useradd -m -s /bin/bash newcomer \
 && echo 'newcomer ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/newcomer \
 && rm -f /opt/node/bin/yarn* /opt/node/bin/docker-entrypoint.sh && chown -R newcomer /opt/rustup \
 && for t in $TOOLS; do ln -s /opt/$t/bin/* /usr/local/bin/; done
# The stock .bashrc stops at once in a non-interactive shell, so `source ~/.bashrc` in a guide would do nothing.
RUN sed -i '/^case \$- in/,/^esac/d' /home/newcomer/.bashrc
# Where a normal install puts a user's own commands.
ENV RUSTUP_HOME=/opt/rustup NPM_CONFIG_PREFIX=/home/newcomer/.npm-global \
    PATH=/home/newcomer/.local/bin:/home/newcomer/.npm-global/bin:/home/newcomer/.cargo/bin:/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin
USER newcomer
WORKDIR /home/newcomer
