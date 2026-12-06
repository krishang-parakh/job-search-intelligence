#!/bin/bash
set -u
cd -- "$(dirname -- "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1; then
  echo 'Python 3 is required. No installation was attempted.'; exit 1
fi
python3 network_live_probe.py --output network_result.json
status=$?
echo "Network check exit: $status. Results saved alongside this script. No paid services, credentials or jobs submitted."
exit "$status"
