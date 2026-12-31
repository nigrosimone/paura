#!/usr/bin/env python3
"""HTTP/1.1 checks against a running server with /baseline11. Usage: http.py PORT"""
import re, select, socket, sys, time

PORT = int(sys.argv[1]); fails = 0; done = 0

def conn():
    s = socket.create_connection(("127.0.0.1", PORT), 5); s.setsockopt(6, 1, 1); return s

def eof(s, limit=5.0):
    out = b""; end = time.time() + limit
    while time.time() < end:
        r, _, _ = select.select([s], [], [], max(0, end - time.time()))
        if not r: break
        try: d = s.recv(65536)
        except ConnectionResetError: break
        if not d: return out, True
        out += d
    return out, False

def check(name, ok, got=b""):
    global fails, done
    done += 1
    if not ok: fails += 1; print("FAIL", name, got[:200])

def split(raw):
    """Splits a stream of responses into (status, headers, body)."""
    res = []
    while raw:
        head, sep, rest = raw.partition(b"\r\n\r\n")
        if not sep: res.append((0, head, b"")); break
        code = int(head.split(b" ")[1])
        m = re.search(rb"(?i)\r\ncontent-length: (\d+)", head); n = int(m.group(1)) if m else 0
        res.append((code, head, rest[:n])); raw = rest[n:]
    return res

def one(req, limit=5.0):
    s = conn(); s.sendall(req); r, closed = eof(s, limit); s.close(); return split(r), closed

H = b"Host: localhost\r\n"; C = b"Connection: close\r\n"; T = b"/baseline11?a=13&b=42"
shapes = {
    "get": (b"GET " + T + b" HTTP/1.1\r\n" + H + C + b"\r\n", b"55"),
    "get-fields": (b"GET " + T + b" HTTP/1.1\r\n" + H + b"User-Agent: x/1.0 (a; b)\r\nAccept: */*\r\nAccept-Encoding: gzip, br\r\n" + C + b"\r\n", b"55"),
    "get-lower": (b"GET " + T + b" HTTP/1.1\r\nhost: localhost\r\nconnection: close\r\n\r\n", b"55"),
    "post": (b"POST " + T + b" HTTP/1.1\r\n" + H + b"Content-Type: text/plain\r\nContent-Length: 2\r\n" + C + b"\r\n20", b"75"),
    "post-lower": (b"POST " + T + b" HTTP/1.1\r\nhost: localhost\r\ncontent-length: 2\r\nconnection: close\r\n\r\n20", b"75"),
    "chunk": (b"POST " + T + b" HTTP/1.1\r\n" + H + b"Transfer-Encoding: chunked\r\n" + C + b"\r\n2\r\n20\r\n0\r\n\r\n", b"75"),
    "chunks": (b"POST " + T + b" HTTP/1.1\r\n" + H + b"Transfer-Encoding: chunked\r\n" + C + b"\r\n1\r\n2\r\n1;x=y\r\n0\r\n0\r\nA: b\r\n\r\n", b"75"),
}
# Every request cut at every byte.
cuts = [(n, r, w, i) for n, (r, w) in shapes.items() for i in range(1, len(r))]
for b in range(0, len(cuts), 300):
    part = [(c, conn()) for c in cuts[b:b + 300]]
    for (n, r, w, i), s in part: s.sendall(r[:i])
    time.sleep(0.15)
    for (n, r, w, i), s in part: s.sendall(r[i:])
    for (n, r, w, i), s in part:
        got, closed = eof(s); a = split(got); s.close()
        check(f"cut {n}@{i}", closed and len(a) == 1 and a[0][0] == 200 and a[0][2] == w, got)
# One byte at a time.
for n, (r, w) in shapes.items():
    s = conn()
    for k in range(len(r)): s.sendall(r[k:k + 1]); time.sleep(0.0005)
    got, closed = eof(s); a = split(got); s.close()
    check("bytes " + n, closed and len(a) == 1 and a[0][2] == w, got)
# Pipelining, in one write and with a cut in the middle.
keep = b"".join(r.replace(C, b"").replace(b"connection: close\r\n", b"") for r, _ in shapes.values())
want = [w for _, w in shapes.values()]
for cut in (0, len(keep) * 5 // 2 + 7):
    s = conn(); d = keep * 40 + shapes["get"][0]
    if cut: s.sendall(d[:cut]); time.sleep(0.05)
    s.sendall(d[cut:]); got, closed = eof(s); a = split(got); s.close()
    check(f"pipeline {cut}", closed and [x[2] for x in a] == want * 40 + [b"55"] and all(x[0] == 200 for x in a), got)
# A keep-alive connection, request after request.
s = conn()
for k in range(1100):
    s.sendall(b"GET /baseline11?a=%d&b=1 HTTP/1.1\r\n" % k + H + b"\r\n"); a = split(s.recv(4096))
    if not a or a[0][2] != b"%d" % (k + 1): check(f"keep {k}", False, repr(a).encode()); break
else: check("keep", True)
s.close()
G = b"GET " + T + b" HTTP/1.1\r\n"; P = b"POST " + T + b" HTTP/1.1\r\n"
def status(name, req, code, close=None):
    a, closed = one(req, 1.0)
    check(name, len(a) == 1 and a[0][0] == code and (close is None or closed == close), repr((a, closed)).encode())
status("404", b"GET /nope HTTP/1.1\r\n" + H + b"\r\n", 404, False)
status("405", b"PUT " + T + b" HTTP/1.1\r\n" + H + b"\r\n", 405, False)
status("http/1.0 closes", b"GET " + T + b" HTTP/1.0\r\n\r\n", 200, True)
status("absolute target", b"GET http://localhost/baseline11?a=13&b=42 HTTP/1.1\r\n" + H + C + b"\r\n", 200, True)
for n, r, c in [
    ("no host", G + b"\r\n", 400), ("two hosts", G + H + H + b"\r\n", 400),
    ("length and chunked", P + H + b"Content-Length: 2\r\nTransfer-Encoding: chunked\r\n\r\n0\r\n\r\n", 400),
    ("two lengths", P + H + b"Content-Length: 2\r\nContent-Length: 3\r\n\r\n200", 400),
    ("length +2", P + H + b"Content-Length: +2\r\n\r\n20", 400), ("length huge", P + H + b"Content-Length: 99999999999999999999\r\n\r\n", 400),
    ("length 0x2", P + H + b"Content-Length: 0x2\r\n\r\n20", 400), ("length over the limit", P + H + b"Content-Length: 99999999999\r\n\r\n", 413),
    ("other coding", P + H + b"Transfer-Encoding: gzip, chunked\r\n\r\n0\r\n\r\n", 501),
    ("space before colon", G + b"Host : localhost\r\n\r\n", 400), ("folded field", G + H + b"A: b\r\n c: d\r\n\r\n", 400),
    ("bare LF", G + b"Host: localhost\nA: b\r\n\r\n", 400), ("NUL in value", G + H + b"A: b\0c\r\n\r\n", 400),
    ("bad chunk size", P + H + b"Transfer-Encoding: chunked\r\n\r\nzz\r\n", 400), ("chunk without CRLF", P + H + b"Transfer-Encoding: chunked\r\n\r\n2\r\n20xx0\r\n\r\n", 400),
    ("chunk size overflow", P + H + b"Transfer-Encoding: chunked\r\n\r\nfffffffffffffffff\r\n", 400),
    ("version", b"GET / HTTP/2.0\r\n" + H + b"\r\n", 505), ("garbage", b"\x16\x03\x01\x02\x00\x01\x00\x01\xfc\x03\x03" + b"A" * 60 + b"\r\n\r\n", 400),
    ("control byte in target", b"GET /\x01 HTTP/1.1\r\n" + H + b"\r\n", 400), ("head too long", G + H + b"A: " + b"x" * 70000 + b"\r\n\r\n", 431),
    ("expect other", P + H + b"Expect: x\r\nContent-Length: 2\r\n\r\n20", 417),
]: status(n, r, c, True)
# HEAD has the length and no body.
s = conn(); s.sendall(b"HEAD " + T + b" HTTP/1.1\r\n" + H + C + b"\r\n"); got, _ = eof(s); s.close()
check("HEAD", got.startswith(b"HTTP/1.1 200") and b"Content-Length: 2\r\n" in got and got.endswith(b"\r\n\r\n"), got)
# 100-continue is told once, before the body.
s = conn(); s.sendall(P + H + b"Expect: 100-continue\r\nContent-Length: 2\r\n" + C + b"\r\n"); time.sleep(0.05); a = s.recv(999); s.sendall(b"20"); got, _ = eof(s); s.close()
check("100-continue", a == b"HTTP/1.1 100 Continue\r\n\r\n" and split(got)[0][2] == b"75", a + got)
# Large bodies: more than a read, more than the shared buffer, in pieces.
for n in (70000, 1_000_000):
    for head, body in ((b"Content-Length: %d\r\n" % n, b"0" * n), (b"Transfer-Encoding: chunked\r\n", b"".join(b"1000\r\n" + b"0" * 4096 + b"\r\n" for _ in range(n // 4096)) + b"0\r\n\r\n")):
        a, closed = one(P + H + head + C + b"\r\n" + body)
        check(f"body {n} {head[:8]}", closed and len(a) == 1 and a[0][0] == 200, repr(a).encode())
# Numbers that do not fit do not stop the worker.
status("huge numbers", b"GET /baseline11?a=999999999999999999&b=999999999999999999 HTTP/1.1\r\n" + H + b"\r\n", 200, False)
status("not numbers", b"GET /baseline11?a=x&b=&c HTTP/1.1\r\n" + H + b"\r\n", 200, False)
# A client that does not read its answers, then does.
s = conn(); s.setsockopt(1, 8, 65536); s.setblocking(False); d = (G + H + b"\r\n") * 60000; at = 0; end = time.time() + 3
while at < len(d) and time.time() < end:
    try: at += s.send(d[at:at + 65536])
    except BlockingIOError: break
got = b""; end = time.time() + 15
while got.count(b"HTTP/1.1 200") < 60000 and time.time() < end:
    r, w, _ = select.select([s], [s] if at < len(d) else [], [], 1)
    if w: at += s.send(d[at:at + 65536])
    if r:
        try: got += s.recv(1 << 20)
        except BlockingIOError: pass  # over TLS: a record that is not whole yet
s.close(); n = got.count(b"\r\nContent-Length: 2\r\n\r\n55"); check("slow reader", n == 60000 and got.count(b"HTTP/1.1") == n and len(got) % n == 0, b"%d answers, %d sent" % (n, at))
print(f"{done - fails}/{done} passed"); sys.exit(fails > 0)
