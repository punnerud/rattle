#!/bin/bash
# SPDX-License-Identifier: Apache-2.0
# ci-macs.sh WORKFLOW: prints os=LIST, the macOS runners that this run of WORKFLOW should use, as JSON.
#
# A push gets one, and a run at night or by hand both. A run at night gets none if WORKFLOW's last pass at night was of
# the same commit. One that failed or that got no Mac is tried again the next night.
set -euo pipefail
case $GITHUB_EVENT_NAME in
  push) echo 'os=["macos-15"]' ;;
  schedule)
    last=$(gh api "repos/$GITHUB_REPOSITORY/actions/workflows/$1/runs?event=schedule&status=success&per_page=1" \
      --jq '.workflow_runs[0].head_sha // ""')
    if [ "$last" = "$GITHUB_SHA" ]; then echo 'os=[]'; else echo 'os=["macos-15","macos-26"]'; fi ;;
  *) echo 'os=["macos-15","macos-26"]' ;;
esac
