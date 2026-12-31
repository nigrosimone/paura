#!/bin/bash
# run.sh [BINARY], after build.sh. LOADER is a command that starts it, for another OpenSSL. Needs libbrotlidec.
# Runs the checks at the same time, plain and over TLS, each on a server with one worker, then looks that no worker died.
H=$(cd "$(dirname "$0")" && pwd); D=${OUT:-$H/../build}; B=${1:-$D/server}; ulimit -n $(ulimit -Hn)
export DATASET_PATH=$D/dataset.json TLS_CERT=$D/server.crt TLS_KEY=$D/server.key
one() { TLS_PORT=$(($1+20)) setsid $LOADER $B 1 $1 > /tmp/paura-test.$1 2>&1 & local P=$! R; sleep 0.3; local N="$2 $3"; [[ $2 = *over_tls.py ]] || N=$2; LD_LIBRARY_PATH=$BROTLI timeout 90 python3 -I "${@:2}" > /tmp/paura-test.$1.out 2>&1; R=$?; tail -12 /tmp/paura-test.$1.out | sed "s/^/  /"
  N=$(for x in $N; do basename $x; done | paste -sd' '); kill -0 $P 2>/dev/null && echo "$N: worker alive, $(awk '/VmRSS/{print $2}' /proc/$P/status) kB, $(ls /proc/$P/fd | wc -l) descriptors" || { echo "$N: worker died"; cat /tmp/paura-test.$1; R=1; }
  kill $P 2>/dev/null; return $R; }
J="$D/dataset.json"; T=$H/over_tls.py; p=()
one 8171 $H/http.py 8171 & p+=($!); one 8173 $H/json.py 8173 $J & p+=($!); one 8175 $H/wait.py 8175 & p+=($!)
one 8177 $T $H/http.py 8197 & p+=($!); one 8178 $T $H/json.py 8198 $J & p+=($!); one 8179 $T $H/wait.py 8199 & p+=($!)
(bash $H/keys.sh 8180 $LOADER $B | sed "s/^/  new keys/"; exit ${PIPESTATUS[0]}) & p+=($!)
R=0; for x in ${p[@]}; do wait $x || R=1; done; exit $R
