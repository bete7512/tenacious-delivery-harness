#!/bin/bash
while true; do
  if ls /home/user/harness/state/orders | grep -v larkspur-order-1 | grep -q order.json; then
    /home/user/harness/change.sh > /home/user/harness/state/change.out 2>&1; exit 0
  fi
  sleep 3
done
