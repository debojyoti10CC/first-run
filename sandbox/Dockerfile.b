# Machine B: deliberately different. Debian, python.org-style Python, compilers and dev headers.
FROM python:3.13-bookworm
ENV DEBIAN_FRONTEND=noninteractive
RUN apt-get update && apt-get install -y --no-install-recommends \
      ca-certificates curl wget git sudo unzip xz-utils bsdutils procps build-essential \
      nodejs npm \
 && useradd -m -s /bin/bash newcomer \
 && echo 'newcomer ALL=(ALL) NOPASSWD:ALL' > /etc/sudoers.d/newcomer
USER newcomer
WORKDIR /home/newcomer
