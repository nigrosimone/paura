#!/usr/bin/env python3
"""Checks of the JSON answers and of their compression. Usage: json.py PORT DATASET"""
import ctypes, gzip, json, re, socket, sys

PORT = int(sys.argv[1]); DATA = json.load(open(sys.argv[2])); fails = 0; done = 0
lib = ctypes.CDLL("libbrotlidec.so.1")

def unbr(b):
    out = ctypes.create_string_buffer(1 << 20); n = ctypes.c_size_t(1 << 20)
    return out.raw[:n.value] if lib.BrotliDecoderDecompress(ctypes.c_size_t(len(b)), b, ctypes.byref(n), out) == 1 else None

def check(name, ok, got=b""):
    global fails, done
    done += 1
    if not ok: fails += 1; print("FAIL", name, repr(got)[:300])

def ask(s, method, target, fields=b"", body=b""):
    s.sendall(method + b" " + target + b" HTTP/1.1\r\nHost: localhost\r\n" + fields + (b"Content-Length: %d\r\n" % len(body) if body else b"") + b"\r\n" + body)
    raw = b""
    while b"\r\n\r\n" not in raw: raw += s.recv(65536)
    head, _, rest = raw.partition(b"\r\n\r\n"); h = {k.lower(): v for k, v in re.findall(rb"\r\n([^:\r]+): ([^\r]*)", head)}
    n = 0 if method == b"HEAD" else int(h[b"content-length"])
    while len(rest) < n: rest += s.recv(65536)
    return int(head.split(b" ")[1]), h, rest

def page(n, m):
    items = [dict(x, total=x["price"] * x["quantity"] * m) for x in DATA[:n]]
    return json.dumps({"items": items, "count": len(items)}, separators=(",", ":"), ensure_ascii=False).encode()

s = socket.create_connection(("127.0.0.1", PORT), 5)
# Every length, plain and with both codings, on one connection.
for n in range(0, len(DATA) + 3):
    want = page(n, n % 9 + 1); t = b"/json/%d?m=%d" % (n, n % 9 + 1)
    c, h, b = ask(s, b"GET", t)
    check(f"plain {n}", c == 200 and b == want and h[b"content-type"] == b"application/json" and b"content-encoding" not in h, b)
    for enc, f in ((b"br", unbr), (b"gzip", gzip.decompress)):
        c, h, b = ask(s, b"GET", t, b"Accept-Encoding: " + enc + b"\r\n"); e = h.get(b"content-encoding")
        check(f"{enc} {n}", c == 200 and (e == enc and f(b) == want and len(b) < len(want) if len(want) >= 256 else e is None and b == want), (h, b))
        check(f"{enc} {n} vary", len(want) < 256 or h.get(b"vary") == b"Accept-Encoding", h)
# Which coding is chosen.
for v, w in ((b"gzip, br", b"br"), (b"gzip, deflate, br;q=0.5", b"gzip"), (b"br;q=0", None), (b"br;q=0, gzip;q=0.001", b"gzip"), (b"*", b"br"), (b"*;q=0", None), (b"identity", None), (b"", None),
             (b"GZIP", b"gzip"), (b"br;q=0.8,gzip;q=0.8", b"br"), (b"brx, xgzip", None), (b"gzip;q=1.0 , br;q=1.0", b"br"), (b"br; q=0.3, gzip; q=0.2", b"br"), (b"br;q=0,*", b"gzip"), (b"gzip;q=", None), (b";,;,=;q", None)):
    c, h, b = ask(s, b"GET", b"/json/50?m=6", b"Accept-Encoding: " + v + b"\r\n"); check(f"choose {v}", c == 200 and h.get(b"content-encoding") == w and h.get(b"vary") == b"Accept-Encoding", h)
# HEAD tells the length that GET has.
for f in (b"", b"Accept-Encoding: br\r\n", b"Accept-Encoding: gzip\r\n"):
    a, b = ask(s, b"HEAD", b"/json/50?m=6", f)[1], ask(s, b"GET", b"/json/50?m=6", f)[1]
    check(f"HEAD {f}", a[b"content-length"] == b[b"content-length"] and a.get(b"content-encoding") == b.get(b"content-encoding"), (a, b))
# Pipelined compressed answers stay apart.
q = b"GET /json/50?m=6 HTTP/1.1\r\nHost: localhost\r\nAccept-Encoding: br\r\n\r\n"; _, h, b = ask(s, b"GET", b"/json/50?m=6", b"Accept-Encoding: br\r\n"); s.sendall(q * 50); got = b""
while got.count(b"HTTP/1.1 200") < 50 or not got.endswith(b): got += s.recv(1 << 20)
check("pipeline", got.count(b) == 50 and got.count(b"\r\n\r\n") == 50)
check("bad count", ask(s, b"GET", b"/json/x")[0] == 400); check("small numbers", ask(s, b"GET", b"/json/2?m=0")[2] == page(2, 0)); check("negative", ask(s, b"GET", b"/json/2?m=-3")[2] == page(2, -3))
print(f"{done - fails}/{done} passed"); sys.exit(fails > 0)
