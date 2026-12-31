#!/bin/bash
# New TLS keys in the middle of a connection: keys.sh PORT BINARY. K asks for the server's too.
# With OpenSSL before 3.2 and kernel records the server ends the connection there, cleanly.
P=$1; D=${OUT:-$(cd "$(dirname "$0")/.." && pwd)/build}; export DATASET_PATH=$D/dataset.json TLS_CERT=$D/server.crt TLS_KEY=$D/server.key TLS_PORT=$((P+1)) PATH=/usr/bin:$PATH; O=$(mktemp); R=0
G='GET /baseline11?a=%s&b=1 HTTP/1.1\r\nHost: x\r\n\r\n'
"${@:2}" 1 $P & p=$!; sleep 0.3
for c in K k; do (sleep 0.2; printf "$G" 1; sleep 0.2; echo $c; sleep 0.2; printf "$G" 2; sleep 0.2; echo $c; sleep 0.2; printf "$G" 3; sleep 0.2; echo Q) | timeout 5 openssl s_client -tls1_3 -connect 127.0.0.1:$TLS_PORT > $O 2>&1
  n=$(grep -ac 'HTTP/1.1 200' $O); e=$(grep -aci 'bad record\|decrypt\|unexpected eof\|alert' $O); echo "  $c: $n of 3 answers, $e errors"; [ $e = 0 ] && { [ $n = 3 ] || [ $c = K ]; } || R=1; done
kill $p; exit $R
