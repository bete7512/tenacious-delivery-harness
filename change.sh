#!/bin/bash
# Ship the change order: commit v2.1.0 to the product repo, gate on checks, switch, report, release held deliveries.
set -e
cd /home/user/harness
CID=$(ls state/orders | grep -v larkspur-order-1 | grep order.json | head -1 | sed 's/.order.json//')
RUN=$(python3 -c "import json;print(json.load(open('state/orders/$CID.order.json'))['run_id'])")
python3 tools/seal_checks.py verify || { echo GATE REFUSED: checks changed since sealing; exit 1; }
python3 checks/run_checks.py apps/v2_1_0/app.py --rules change > /tmp/gate.txt || { echo GATE FAILED; cat /tmp/gate.txt; exit 1; }
P=/home/user/larkspur-pantry-box-desk
mkdir -p $P/apps/v2_1_0 && cp apps/v2_1_0/app.py $P/apps/v2_1_0/app.py
cp apps/v2_0_0/app.py $P/apps/v2_0_0/app.py
cd $P && git add -A && git commit -qm "Change order $CID: v2.1.0 (approval over EUR 20 for missing refunds, spoiled with photo refunded to card, Thursday cutoff Tue 12:00) (issue #2, Sim Hours run $RUN)" && SHA=$(git rev-parse HEAD)
cd /home/user/harness
echo 2.1.0 > state/live_version.tmp && mv state/live_version.tmp state/live_version
python3 world.py report_change_live "{\"order_id\":\"$CID\",\"version\":\"2.1.0\",\"commit_sha\":\"$SHA\"}" | grep -E 'version|seq|error'
echo "{\"state\":\"live\",\"stage\":\"serve\",\"release\":\"2.1.0\"}" > state/orders/$CID.status.json
echo "{\"state\":\"live\",\"stage\":\"serve\",\"release\":\"2.1.0\"}" > state/orders/larkspur-order-1.status.json
rm -f state/HOLD
echo shipped $SHA
