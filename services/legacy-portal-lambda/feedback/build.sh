#!/usr/bin/env bash
# Packages the handler as the Lambda deployment zip: build/feedback.zip (handler.py only; boto3 is in the runtime).
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
mkdir -p "${HERE}/build"
rm -f "${HERE}/build/feedback.zip"
(cd "${HERE}/src" && zip -q -X "${HERE}/build/feedback.zip" handler.py)
echo "${HERE}/build/feedback.zip"
