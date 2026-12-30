FROM debian:trixie-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
    chromium openbox xvfb x11vnc novnc python3-aiohttp tini ca-certificates \
    fonts-liberation fonts-noto-cjk xauth x11-utils dbus-x11 util-linux \
 && rm -rf /var/lib/apt/lists/* \
 && install -d -m 1777 /tmp/.X11-unix && useradd -u 1000 -m browser && install -d -o browser /profile
COPY app.py start /opt/browser/
ENV DISPLAY=:9 HOME=/home/browser
USER 1000:1000
ENTRYPOINT ["/usr/bin/tini","-g","--","/bin/bash","/opt/browser/start"]
