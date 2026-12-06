#!/bin/bash

cd /home/dronenavcp/api.dronenav.org || exit 1

exec /bin/flock -n /tmp/dronenav-peripheral-collector.lock \
  /home/dronenavcp/virtualenv/api.dronenav.org/3.11/bin/python \
  -m app.navproxy.peripheral.collector \
  >> /home/dronenavcp/logs/peripheral_collector.log 2>&1
