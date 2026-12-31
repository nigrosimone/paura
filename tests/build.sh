#!/bin/bash
# Builds what the tests need into build/, or OUT: the server, the load generator, a certificate and the rows of /json.
set -e
H=$(cd "$(dirname "$0")/.." && pwd); D=${OUT:-$H/build}; mkdir -p "$D/ws/paura" && cd "$D/ws"
rm -rf paura/src app; cp -r "$H/src" "$H/package.blood" paura/; cp -r "$H/tests/app" app
echo 'Workspace { members: ["paura", "app"] }' > workspace.blood
blood build server.main --release -o "$D/server"
gcc -O2 -pthread "$H/tests/load.c" -lssl -lcrypto -o "$D/load"
python3 -I "$H/tests/rows.py" > "$D/dataset.json"
[ -f "$D/server.key" ] || openssl req -x509 -newkey rsa:2048 -nodes -days 3650 -subj /CN=localhost -keyout "$D/server.key" -out "$D/server.crt" 2>/dev/null
