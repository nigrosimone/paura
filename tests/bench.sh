#!/bin/bash
# bench.sh [WORKERS] [BINARY], after build.sh. The loads of HttpArena in small: each worker gets what one of 64 gets there.
# The server runs on the first CPUs and the client on the others. It is to compare two versions on one machine, more than one time.
H=$(cd "$(dirname "$0")" && pwd); D=${OUT:-$H/../build}; W=${1:-1}; B=${2:-$D/server}; P=8195; N=$(nproc); R=0
[ $W -lt $N ] || { echo "no CPU is left for the client: $W workers, $N CPUs"; exit 1; }
export DATASET_PATH=$D/dataset.json TLS_CERT=$D/server.crt TLS_KEY=$D/server.key TLS_PORT=$((P+1)); ulimit -n $(ulimit -Hn)
M=$(mktemp); trap 'rm -f $M' EXIT; T=$((N-W < 4 ? N-W : 4))
echo "load                 rps   CPU us/req   mean us    p50    p99  errors   late"
one() { # NAME PORT ARGS...
  taskset -c 0-$((W-1)) $B $W $P > /dev/null & local s=$! k n p=$2; sleep 0.5; k=$(pgrep -P $s | head -1); n=$1; shift 2; : > $M
  # load runs MARK when it begins to count and when it ends. schedstat begins with the CPU time in ns.
  o=$(MARK="cat /proc/${k:-$s}/task/*/schedstat | awk '{t+=\$1} END{printf \"%.0f\n\", t}' >> $M" taskset -c $W-$((N-1)) $D/load $p "$@" -t $T) || R=1
  echo "$n $(paste -sd' ' $M) $o" | awk '{if (!$4) exit 1; printf "%-15s %8.0f %12.2f %9.1f %6d %6d %7d %6d\n", $1, $4/$10, ($3-$2)/1000/$4, $7, $8, $9, $6, $11; exit $6>0}' || R=1
  kill $s; wait $s 2>/dev/null; }
U="/baseline11?a=1&b=2"
one baseline $P "$U" -c $((64*W)) -d 2
one limited-conn $P "$U" -c $((64*W)) -r 10 -d 2
one async $P /delay/10 -c $((500*W)) -d 2
one json $P "/json/50?m=3" -c $((64*W)) -d 2
one 8gbit $TLS_PORT /echo -c $((8*W)) -i 10.24 -s 1 -b 102400 -d 3
one latency-1m $P "$U" -c $((16*W)) -i 1.024 -d 3
one latency-10k $P "$U" -c $((16*W)) -i 102.4 -d 4
one connections-1m $P "$U" -c $((15625*W)) -i 4000 -a 4 -d 4
exit $R
