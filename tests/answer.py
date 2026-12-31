#!/usr/bin/env python3
"""Whole answers, decoded text, middleware and files, against a running server that has FILES set to DIR.
It writes the files itself. Usage: answer.py PORT DIR"""
import gzip, os, random, re, select, socket, sys, threading, time

PORT, DIR = int(sys.argv[1]), sys.argv[2]; fails = 0; done = 0; rnd = random.Random(3)
H = b"Host: localhost\r\n"

os.makedirs(DIR + "/dir", exist_ok=True)
text = lambda n: " ".join(rnd.choice(["one", "two", "three", "caf\u00e9"]) for _ in range(n)).encode()
for n, d in {"small.txt": text(20), "empty.txt": b"", "page.html": text(1500), "style.css": text(300), "code.js": text(300), "data.json": b"[1]", "pixel.png": rnd.randbytes(700),
             "limit.bin": rnd.randbytes(65536), "over.bin": rnd.randbytes(65537), "long.bin": rnd.randbytes(3_000_001), "odd.xyz": b"?", "dir/secret": b"s"}.items():
    if not os.path.exists(DIR + "/" + n): open(DIR + "/" + n, "wb").write(d)
os.chmod(DIR + "/dir/secret", 0)
if not os.path.exists(DIR + "/pipe"): os.mkfifo(DIR + "/pipe")

def check(name, ok, got=b""):
    global fails, done
    done += 1
    if not ok: fails += 1; print("FAIL", name, repr(got)[:300])

def conn(small=False):
    s = socket.create_connection(("127.0.0.1", PORT), 10)
    # Not less: with packets of 64 kB a smaller window opens by timers only.
    if small: s.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 131072)
    s.settimeout(20); return s

class Reader:
    def __init__(self, s): self.s = s; self.b = bytearray()
    def more(self):
        try: d = self.s.recv(262144)
        except (ConnectionResetError, OSError): return False
        self.b += d
        return bool(d)
    def next(self, head=False):
        """Status, fields, body. The body is short when the connection ended before."""
        while b"\r\n\r\n" not in self.b:
            if not self.more(): return None
        h, _, rest = bytes(self.b).partition(b"\r\n\r\n"); self.b = bytearray(rest)
        f = {}
        for l in h.split(b"\r\n")[1:]:
            k, _, v = l.partition(b": "); f.setdefault(k.lower().decode(), []).append(v.decode())
        code = int(h.split(b" ")[1]); n = 0 if head or code in (204, 304) else int(f["content-length"][0])
        while len(self.b) < n and self.more(): pass
        body = bytes(self.b[:n]); del self.b[:n]
        return code, f, body

def req(path, extra=b"", method=b"GET", body=b""):
    if body: extra += b"Content-Length: %d\r\n" % len(body)
    return method + b" " + path + b" HTTP/1.1\r\n" + H + extra + b"\r\n" + body

def ask(path, extra=b"", method=b"GET", body=b""):
    s = conn(); s.sendall(req(path, extra, method, body)); a = Reader(s).next(method == b"HEAD"); s.close(); return a

S = conn(); R = Reader(S)
def same(path, extra=b"", method=b"GET", body=b""):
    """On one connection, so that nothing of an answer may stay for the next."""
    S.sendall(req(path, extra, method, body)); a = R.next(method == b"HEAD")
    S.sendall(req(b"/baseline11?a=1&b=2")); b = R.next()
    check("after " + path.decode(), b and b[0] == 200 and b[2] == b"3" and sorted(b[1]) == ["content-length", "content-type", "date"] and b[1]["content-type"] == ["text/plain"], b)
    return a

# Whole answers: status, fields and body, each field once.
for kind, code, body, fields in [
    (b"text", 201, b"made", {"location": "/users/7", "x-two": "2", "content-type": "text/plain"}),
    (b"html", 200, b"<p>hi</p>", {"content-type": "text/html; charset=utf-8"}),
    (b"bytes", 202, b"\0\1", {"content-type": "image/x-test", "content-length": "2"}),
    (b"json", 422, b'{"score":1,"count":2}', {"content-type": "application/problem+json"}),
    (b"empty", 204, b"", {"x-gone": "yes"}),
    (b"file", 203, None, {"content-type": "text/x-mine", "x-file": "1"}),
    (b"nope", 404, b"no such kind", {}),
]:
    a = same(b"/whole/" + kind)
    if body is None: body = open(DIR + "/small.txt", "rb").read()
    check("whole " + kind.decode(), a and a[0] == code and a[2] == body and all(a[1].get(k) == [v] for k, v in fields.items()) and all(len(v) == 1 for v in a[1].values()), a)
check("204 has no length", "content-length" not in same(b"/whole/empty")[1])

# Decoded text.
import json as J
def texts(path, query=b"", form=None):
    a = same(b"/texts/" + path + query, b"", b"POST" if form is not None else b"GET", form or b""); return J.loads(a[2])
for path, query, form, want in [
    (b"a", b"?q=b", b"f=c", ("a", "b", "c")),
    (b"a%2Fb+c", b"?x=1&q=one+two%20three%26&q=no", b"g=1&f=%C3%A8+%E6%9D%B1", ("a/b+c", "one two three&", "\u00e8 \u6771")),
    (b"a", b"?q=", b"f", ("a", "", "")), (b"a", b"?qq=1&xq=2", b"ff=1", ("a", None, None)), (b"a", b"", b"", ("a", None, None)),
    (b"a", b"?%71=k&", b"&&%66=1", ("a", "k", "1")), (b"%ff", b"?q=%C3", b"f=%zz", (None, None, None)), (b"%", b"?q=%4", b"f=%", (None, None, None)),
    (b"a", b"?q=a=b=c", b"f==", ("a", "a=b=c", "=")),
]:
    a = texts(path, query, form); check(f"texts {path} {query} {form}", (a["path"], a["query"], a["form"]) == want, a)

# Middleware: in their order, before and after, and a stop with its own answer.
M = b"X-Mark: 1\r\n"
a = same(b"/baseline11?a=1&b=1", M); check("before and after", a[2] == b"2" and a[1].get("x-before") == ["second"] and a[1].get("x-after") == ["1"], a)
a = same(b"/baseline11?a=1&b=1", M + b"X-Stop: 1\r\n"); check("stop", a[0] == 401 and a[2] == b"stop" and "x-before" not in a[1] and a[1].get("x-after") == ["1"] and a[1].get("www-authenticate") == ["Basic"], a)
a = same(b"/baseline11?a=1&b=1", b"X-Stop: file\r\n"); check("stop with a file", a[0] == 403 and a[2] == open(DIR + "/small.txt", "rb").read(), a)
a = same(b"/nope", M); check("404 marked", a[0] == 404 and a[1].get("x-after") == ["1"], a)

# Files of every length around the limit, and their types.
data = {n: open(DIR + "/" + n, "rb").read() for n in os.listdir(DIR) if os.path.isfile(DIR + "/" + n)}
types = {"txt": "text/plain", "html": "text/html", "css": "text/css", "js": "text/javascript", "png": "image/png", "json": "application/json", "bin": "application/octet-stream", "xyz": "application/octet-stream"}
for n in sorted(data):
    a = same(b"/file/" + n.encode()); t = a[1]["content-type"][0].split(";")[0]
    check("file " + n, a[0] == 200 and a[2] == data[n] and t == types[n.split(".")[1]], (a[0], a[1], len(a[2])))
    a = same(b"/file/" + n.encode(), b"", b"HEAD"); check("HEAD " + n, a[0] == 200 and a[1]["content-length"] == [str(len(data[n]))], a)
for p in [b"none.txt", b"dir", b"pipe", b"..", b"..%2f..%2fetc%2fpasswd", b"dir%2f..%2fsmall.txt", b"small.txt%00", b"small.txt%2fx", b"%ff"]:
    a = same(b"/file/" + p); check("no file " + p.decode(), a[0] == 404 and a[2] == b"Not Found" and a[1]["content-type"] == ["text/plain"], a)
if os.getuid(): a = same(b"/file/dir%2fsecret"); check("no right", a[0] == 403, a)
a = same(b"/file/page.html", b"Accept-Encoding: gzip\r\n"); check("short text is compressed", a[1].get("content-encoding") == ["gzip"] and gzip.decompress(a[2]) == data["page.html"], a[1])
a = same(b"/file/pixel.png", b"Accept-Encoding: gzip\r\n"); check("a picture is not", "content-encoding" not in a[1] and a[2] == data["pixel.png"], a[1])
a = same(b"/file/long.bin", b"Accept-Encoding: gzip\r\n"); check("a long file is not", "content-encoding" not in a[1] and a[2] == data["long.bin"], a[1])

# Requests in a pipeline: what is behind a file waits for it, and nothing gets lost.
L = data["long.bin"]; names = [b"long.bin", b"small.txt", b"over.bin", b"long.bin", b"page.html"]
def line(rounds):
    q = b""; want = []
    for k in range(rounds):
        q += req(b"/baseline11?a=%d&b=0" % k); want.append(b"%d" % k)
        n = names[k % len(names)]; q += req(b"/file/" + n, b"", b"HEAD" if k % 7 == 6 else b"GET"); want.append(None if k % 7 == 6 else data[n.decode()])
        q += req(b"/delay/%d" % (k % 3)); want.append(b"%d" % (k % 3))
        if k % 4 == 0: q += req(b"/file-after/%d" % (k % 5)); want.append(L)
        q += req(b"/baseline11?a=5&b=0", b"", b"POST", b"%d" % k); want.append(b"%d" % (5 + k))
    return q, want
def follow(name, s, want, slow=0):
    r = Reader(s); ok = True
    for k, w in enumerate(want):
        a = r.next(w is None)
        if slow and k % slow == 0: time.sleep(0.02)
        if not a or a[0] != 200 or (w is not None and a[2] != w): ok = False; check(f"{name} at {k}", False, (a and (a[0], a[1], len(a[2])), w and len(w))); break
    if ok: check(name, True)
    return r
for cut in range(8):
    q, want = line(9); s = conn(cut % 2 == 1); at = rnd.randrange(1, len(q)) if cut else len(q)
    s.sendall(q[:at]); time.sleep(0.03); s.sendall(q[at:]); r = follow(f"pipeline {cut}", s, want, cut % 3)
    s.sendall(req(b"/baseline11?a=4&b=4")); a = r.next(); check(f"pipeline {cut} goes on", a and a[2] == b"8", a); s.close()
# The client ends its side at once, and still gets all.
for k in range(4):
    q, want = line(5); s = conn(); s.sendall(q); s.shutdown(socket.SHUT_WR); r = follow(f"half closed {k}", s, want); check(f"half closed {k} ends", not r.more() and not r.b, bytes(r.b[:50])); s.close()
# Close after a file.
for n in (b"long.bin", b"small.txt"):
    s = conn(); s.sendall(req(b"/file/" + n, b"Connection: close\r\n") + req(b"/baseline11?a=1&b=1")); r = Reader(s); a = r.next()
    check("close after " + n.decode(), a[2] == data[n.decode()] and a[1].get("connection") == ["close"] and not r.more(), (a[1], len(a[2]))); s.close()

# Many at the same time, some slow, and the others are served meanwhile.
socks = [conn(k % 2 == 0) for k in range(24)]
for s in socks: s.sendall(req(b"/file/long.bin") + req(b"/baseline11?a=1&b=1"))
worst = 0
for k in range(60):
    t = time.time(); S.sendall(req(b"/baseline11?a=2&b=2")); a = R.next(); worst = max(worst, time.time() - t)
    if a[2] != b"4": check("others", False, a)
check("others are not held up", worst < 0.5, worst)
ts = [threading.Thread(target=follow, args=(f"parallel {k}", s, [L, b"2"])) for k, s in enumerate(socks)]
for t in ts: t.start()
for t in ts: t.join()
for s in socks: s.close()
# A client that takes a very long file (a sparse one) as fast as it comes does not keep the worker for itself.
HUGE = 600_000_000; p = DIR + "/huge.bin"; open(p, "wb").close(); os.truncate(p, HUGE)
def take(s):
    n = 0; b = bytearray(1 << 20); flags = () if type(s) is not socket.socket else (0, socket.MSG_TRUNC)  # thrown away by the kernel
    while n < HUGE:
        k = s.recv_into(b, *flags)
        if not k: break
        n += k
    check("a very long file is whole", n > HUGE, n)
s = conn(); s.sendall(req(b"/file/huge.bin", b"Connection: close\r\n")); t = threading.Thread(target=take, args=(s,)); t.start(); n = 0
while t.is_alive(): S.sendall(req(b"/baseline11?a=2&b=2")); R.next(); n += 1
check("the others get their turn", n > 50, n); s.close(); os.remove(p)
# Clients that go away in the middle leave no open file.
for k in range(20):
    s = conn(True); s.sendall(req(b"/file/long.bin") * 2); s.recv(1000); s.close()
# A file that becomes shorter: the answer cannot be whole, and the connection ends.
p = DIR + "/shrinks.bin"; open(p, "wb").write(L * 4); s = conn(True); s.sendall(req(b"/file/shrinks.bin")); time.sleep(0.2); os.truncate(p, 1000)
try: a = Reader(s).next(); check("shorter file", len(a[2]) < len(L) * 4, len(a[2]))
except OSError: check("shorter file", True)
s.close(); os.remove(p)
time.sleep(0.3)
me = [q for q in os.listdir("/proc") if q.isdigit() and os.path.exists(f"/proc/{q}/fd") and os.access(f"/proc/{q}/fd", os.R_OK)]
real = os.path.realpath(DIR); left = []; seen = 0
for q in me:
    try: left += [x for x in (os.readlink(f"/proc/{q}/fd/{f}") for f in os.listdir(f"/proc/{q}/fd")) if x.startswith(real)]; seen += 1
    except OSError: pass
check("no file stays open", seen and not left, left[:3])
a = same(b"/baseline11?a=1&b=1"); check("still well", a[2] == b"2", a)
print(f"{done - fails} of {done} checks passed"); sys.exit(1 if fails else 0)
