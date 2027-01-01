#!/bin/bash
# gather.sh [BINARY]; LOADER as in run.sh. Four workers: connections move with the load, plain and over TLS.
H=$(cd "$(dirname "$0")" && pwd); D=${OUT:-$H/../build}; B=${1:-$D/server}; R=0
export TLS_CERT=$D/server.crt TLS_KEY=$D/server.key TLS_PORT=8191 FILES=$D/files.gather
mkdir -p $FILES; head -c 12000000 /dev/urandom > $FILES/long.bin
$LOADER $B 4 8190 & P=$!; sleep 0.5
timeout 40 python3 -I $H/gather.py 8190 $(pgrep -P $P) 4 $D/load $FILES || R=1
timeout 40 python3 -I $H/gather.py 8191 $(pgrep -P $P) 4 - $FILES TLS || R=1
PAURA_MOST=120 TLS_PORT=8193 $LOADER $B 4 8192 & Q=$!; sleep 0.5
MOST=120 timeout 40 python3 -I $H/gather.py 8192 $(pgrep -P $Q) 4 - $FILES || R=1
kill $P $Q; exit $R
