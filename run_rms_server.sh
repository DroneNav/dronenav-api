#!/bin/bash

cd /home/dronenavcp/api.dronenav.org || exit 1

exec /bin/flock -n /home/dronenavcp/locks/dronenav-rms-server.lock \
  /home/dronenavcp/virtualenv/api.dronenav.org/3.11/bin/python \
  -m app.navproxy.rms.server \
  >> /home/dronenavcp/logs/rms_server.log 2>&1
