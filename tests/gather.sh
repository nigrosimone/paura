#!/bin/bash
# gather.sh [BINARY]; LOADER as in run.sh. Four workers: connections move with the load, plain and over TLS.
H=$(cd "$(dirname "$0")" && pwd); D=${OUT:-$H/../build}; B=${1:-$D/server}; R=0
export TLS_CERT=$D/server.crt TLS_KEY=$D/server.key TLS_PORT=8191
$LOADER $B 4 8190 & P=$!; sleep 0.5
timeout 40 python3 -I $H/gather.py 8190 $(pgrep -P $P) 4 $D/load || R=1
timeout 40 python3 -I $H/gather.py 8191 $(pgrep -P $P) 4 - TLS || R=1
kill $P; exit $R
