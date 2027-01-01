#!/bin/bash
# Several workers: all answer, the process they live in is replaced when it dies, SIGTERM ends them all; idle connections are cheap.
B=${1:-${OUT:-$(cd "$(dirname "$0")/.." && pwd)/build}/server}; PORT=8172; R=0; ulimit -n $(ulimit -Hn)
ask() { for _ in $(seq 40); do curl -s --max-time 2 "http://127.0.0.1:$PORT/baseline11?a=13&b=42"; done | sed 's/55/./g' | wc -c; }
listeners() { ss -ltnH "sport = :$PORT" | wc -l; }
setsid $B 3 $PORT > /tmp/paura-w.log 2>&1 & P=$!; sleep 0.4
[ $(listeners) = 3 ] && echo "3 workers" || { echo "FAIL workers"; R=1; }
[ $(ask) = 40 ] || { echo "FAIL answers"; R=1; }
V=$(pgrep -P $P | head -1); kill -9 $V; sleep 0.5
[ $(listeners) = 3 ] && [ $(ask) = 40 ] && echo "a dead process is replaced" || { echo "FAIL respawn"; R=1; }
A=$(cat $(pgrep -P $P | sed 's|.*|/proc/&/status|') | awk '/VmRSS/{t+=$2}END{print t}')
python3 -I - $PORT $P $A <<'PY' || R=1
import socket, sys, time, subprocess
s = [socket.create_connection(("127.0.0.1", int(sys.argv[1]))) for _ in range(9000)]
q = b"GET /baseline11?a=1&b=2 HTTP/1.1\r\nHost: x\r\n\r\n"
for c in s: c.sendall(q)
ok = sum(c.recv(999).endswith(b"\r\n\r\n3") for c in s)
kids = subprocess.run(["pgrep", "-P", sys.argv[2]], capture_output=True, text=True).stdout.split()
rss = sum(int(l.split()[1]) for k in kids for l in open(f"/proc/{k}/status") if l.startswith("VmRSS"))
each = (rss - int(sys.argv[3])) * 1024 // 9000
print(f"{ok} of 9000 idle connections answered, {rss} kB in all workers, {each} bytes each")
if ok != 9000 or each > 120: print("FAIL idle connections"); sys.exit(1)
PY
echo "before them: $A kB"; kill $P; sleep 0.4
pgrep -f "^$B 3 $PORT" >/dev/null && { echo "FAIL workers left"; pkill -f "^$B 3 $PORT"; R=1; } || echo "stopped with its workers"
exit $R
