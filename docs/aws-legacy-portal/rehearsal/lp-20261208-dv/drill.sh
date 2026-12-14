#!/usr/bin/env bash
# usage: drill.sh <ctx>
set -uo pipefail
ctx=$1; cd ~/repos/otterworks
export PATH=~/.local/bin:$PATH AWS_REGION=us-east-1 AWS_DEFAULT_REGION=us-east-1 AWS_PAGER=
E=~/lp-evidence; P="python3 $E/probe.py https://68708auqya.execute-api.us-east-1.amazonaws.com 40"
show(){ python3 -c 'import json,sys;d=json.load(open(sys.argv[1]))
for p,v in d.items(): print(" ",p,v["codes"],v["error_rate_pct"],"%","p95",v["p95_ms"])' "$1"; }
creds(){ source <(cloudworker/assume.sh builder devin-a00af7c191394c43adc7754c9e87fbbd); }
creds; echo "== $ctx LKG before break: alias live -> v$(aws lambda get-alias --function-name lp-20261208-dv-$ctx --name live --query FunctionVersion --output text)"
$P > $E/probe-before-$ctx.json; echo "before:"; show $E/probe-before-$ctx.json
( sleep 90; $P > $E/probe-during-$ctx.json ) &
make lp-break RUN=lp-20261208-dv CTX=$ctx > $E/break-$ctx.log 2>&1; echo "break exit $?"; grep -vE "^[0-9]{2}:[0-9]{2}:[0-9]{2} " $E/break-$ctx.log | grep -E "deployment:|ALARM since|wall clock|live "
grep -E "^[0-9]{2}:[0-9]{2}:[0-9]{2} " $E/break-$ctx.log | awk '{print $2,$3}' | uniq -c
wait; echo "during canary:"; show $E/probe-during-$ctx.json
$P > $E/probe-broken-$ctx.json; echo "broken:"; show $E/probe-broken-$ctx.json
creds; make lp-heal RUN=lp-20261208-dv CTX=$ctx > $E/heal-$ctx.log 2>&1; echo "heal exit $?"; grep -vE "^[0-9]{2}:[0-9]{2}:[0-9]{2} " $E/heal-$ctx.log | grep -E "deployment:|OK since|wall clock|live "
$P > $E/probe-after-$ctx.json; echo "after:"; show $E/probe-after-$ctx.json
for v in $(aws lambda list-versions-by-function --function-name lp-20261208-dv-$ctx --query 'Versions[?Version!=`$LATEST`].Version' --output text); do aws lambda get-function --function-name lp-20261208-dv-$ctx --qualifier $v --query '[Configuration.Version,Configuration.CodeSha256,Configuration.Environment.Variables.FAIL_READS,Configuration.Runtime]' --output text; done
aws lambda get-alias --function-name lp-20261208-dv-$ctx --name live --query '[FunctionVersion,RoutingConfig]' --output text
