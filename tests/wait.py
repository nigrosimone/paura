#!/usr/bin/env python3
"""Delayed answers and the echo, against a running server. Usage: wait.py PORT"""
import os, random, re, select, socket, struct, sys, time

PORT = int(sys.argv[1]); fails = 0; done = 0; rnd = random.Random(7)
H = b"Host: localhost\r\n"

def conn():
    s = socket.create_connection(("127.0.0.1", PORT), 5); s.setsockopt(6, 1, 1); return s

def check(name, ok, got=b""):
    global fails, done
    done += 1
    if not ok: fails += 1; print("FAIL", name, got[:200] if isinstance(got, bytes) else got)

class Reader:
    """Reads one answer at a time from a socket."""
    def __init__(self, s): self.s = s; self.b = b""
    def more(self):
        d = self.s.recv(262144)
        self.b += d
        return bool(d)
    def next(self, head=False):
        while b"\r\n\r\n" not in self.b:
            if not self.more(): return None
        h, _, self.b = self.b.partition(b"\r\n\r\n")
        n = int(re.search(rb"(?i)\r\ncontent-length: (\d+)", h).group(1)) if not head else 0
        while len(self.b) < n:
            if not self.more(): return None
        body, self.b = self.b[:n], self.b[n:]
        return int(h.split(b" ")[1]), h, body

def req(path, extra=b"", method=b"GET", body=b""):
    return method + b" " + path + b" HTTP/1.1\r\n" + H + extra + b"\r\n" + body

def delay(ms, extra=b"", method=b"GET"): return req(b"/delay/%d" % ms, extra, method)

# The number and the time, one at a time.
s = conn(); r = Reader(s)
for ms in [0, 1, 2, 5, 10, 10, 37, 100, 0, 250, 3]:
    t = time.monotonic(); s.sendall(delay(ms)); a = r.next(); t = (time.monotonic() - t) * 1000
    check(f"delay {ms}", a and a[0] == 200 and a[2] == b"%d" % ms and b"text/plain" in a[1], a)
    check(f"delay {ms} not early", t >= ms, t); check(f"delay {ms} not late", t < ms + 60, t)
s.close()

# Many at once, each with its own length: every one on time, none waits for another.
some = [(rnd.choice([0, 1, 7, 10, 20, 33, 50, 80, 150, 300, 301, 557]), conn()) for _ in range(400)]
at = {}
for ms, c in some: at[c] = (time.monotonic(), ms); c.sendall(delay(ms))
left = set(at)
while left:
    ready = select.select(list(left), [], [], 3)[0]
    if not ready: check("many: all answered", False, len(left)); break
    for c in ready:
        t0, ms = at[c]; c.settimeout(0)
        try: a = Reader(c).next()
        except BlockingIOError: continue  # over TLS: a ticket, not the answer
        t = (time.monotonic() - t0) * 1000; left.discard(c)
        check(f"many {ms}", a and a[2] == b"%d" % ms and ms <= t < ms + 150, (a, t))
for _, c in some: c.close()

# Pipelined: in order, and what follows a wait is not answered before it.
s = conn(); r = Reader(s); seq = [30, 0, 5, 60, 0, 0, 1, 20]; t = time.monotonic()
s.sendall(b"".join(delay(x) for x in seq) + req(b"/baseline11?a=1&b=2") + delay(4))
got = [r.next() for _ in range(10)]; t = (time.monotonic() - t) * 1000
check("pipelined", [g and g[2] for g in got] == [b"%d" % x for x in seq] + [b"3", b"4"], got); check("pipelined time", t >= sum(seq) + 4, t)
# Before the wait: answers that are ready go out at once.
t = time.monotonic(); s.sendall(req(b"/baseline11?a=1&b=2") + delay(200)); a = r.next(); t = (time.monotonic() - t) * 1000
check("ready goes first", a and a[2] == b"3" and t < 100, t); check("then the wait", (r.next() or [0, 0, b""])[2] == b"200")
# A request that comes while the first waits, whole and in two parts.
s.sendall(delay(40)); time.sleep(0.01); s.sendall(req(b"/baseline11?a=5&b=6")); check("during 1", r.next()[2] == b"40"); check("during 2", r.next()[2] == b"11")
s.sendall(delay(40) + b"GET /baseline11?a=5"); time.sleep(0.01); s.sendall(b"&b=9 HTTP/1.1\r\n" + H + b"\r\n"); check("part 1", r.next()[2] == b"40"); check("part 2", r.next()[2] == b"14")
s.sendall(delay(20) + b"GET /baseline11?a=5"); check("late part 1", r.next()[2] == b"20"); time.sleep(0.02); s.sendall(b"&b=9 HTTP/1.1\r\n" + H + b"\r\n"); check("late part 2", r.next()[2] == b"14")
# HEAD, close, HTTP/1.0.
s.sendall(delay(10, method=b"HEAD") + delay(1)); a = r.next(True); check("head", a[0] == 200 and b"ontent-" in a[1] and b"ength: 2" in a[1], a); check("after head", r.next()[2] == b"1")
s.sendall(delay(10, b"Connection: close\r\n")); a = r.next(); check("close", a[2] == b"10" and b"close" in a[1], a); check("close: closed", r.next() is None); s.close()
# The client ends its side while it waits: the answer still comes.
s = conn(); s.sendall(delay(50)); s.shutdown(1); r = Reader(s); a = r.next(); check("half closed", a and a[2] == b"50", a); s.settimeout(3); check("half closed: end", r.next() is None); s.close()
# The client goes away and another one gets the descriptor: it must not see the old answer.
for how in ("close", "reset"):
    for _ in range(50):
        s = conn(); s.sendall(delay(30))
        if how == "reset": s.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
        time.sleep(0.001); s.close()
        s = conn(); s.sendall(req(b"/baseline11?a=1&b=1")); r = Reader(s); a = r.next(); time.sleep(0.035)
        extra = select.select([s], [], [], 0)[0]; check(f"reuse after {how}", a and a[2] == b"2" and not extra, a); s.close()
# Bad ones.
for p, want in [(b"/delay/", (400, 404)), (b"/delay/x", (400,)), (b"/delay/-5", (400,)), (b"/delay/1x", (400,)), (b"/delay/1/2", (404,)), (b"/delay/99999999999999999999", (400,))]:
    s = conn(); s.sendall(req(p)); s.settimeout(3)
    try: a = Reader(s).next()
    except TimeoutError: a = None
    check(p.decode(), a and a[0] in want, a); s.close()

# The echo, with every framing. One thread writes and reads: a TLS socket is not for two.
def swap(s, r, data):
    """Sends all of `data` while it takes what comes back."""
    at = 0; s.settimeout(0); end = time.monotonic() + 20
    while at < len(data) and time.monotonic() < end:
        got, room, _ = select.select([s], [s], [], 1)
        if room or got:
            try: at += s.send(data[at:at + 65536])
            except BlockingIOError: pass
        if got:
            try:
                if not r.more(): break
            except BlockingIOError: pass
    s.settimeout(10); return at == len(data)

s = conn(); r = Reader(s)
for n in [0, 1, 2, 63, 64, 65, 1000, 1024, 10240, 16383, 16384, 16385, 65535, 65536, 65537, 102400, 1048576, 5000000]:
    b = os.urandom(n)
    sent = swap(s, r, req(b"/echo", b"Content-Type: application/octet-stream\r\nContent-Length: %d\r\n" % n, b"POST", b))
    a = r.next(); check(f"echo {n}", sent and a and a[0] == 200 and a[2] == b and b"application/octet-stream" in a[1], n)
    cut = b; ch = b""
    while cut: k = rnd.randint(1, max(1, n // 5)); ch += b"%x\r\n" % len(cut[:k]) + cut[:k] + b"\r\n"; cut = cut[k:]
    sent = swap(s, r, req(b"/echo", b"Transfer-Encoding: chunked\r\n", b"POST", ch + b"0\r\n\r\n"))
    a = r.next(); check(f"echo chunked {n}", sent and a and a[0] == 200 and a[2] == b, n)
bs = [os.urandom(10240) for _ in range(60)]
swap(s, r, b"".join(req(b"/echo", b"Content-Length: 10240\r\n", b"POST", b) for b in bs))
check("echo pipelined", all(r.next()[2] == b for b in bs)); s.close()
# The wait ends while the answers before it are stuck: the order stays, and nothing is forgotten.
for ms, nap in ((30, 0.3), (400, 0.05)):
    s = conn(); s.setsockopt(1, 8, 65536); n = 1200; r = Reader(s)
    s.sendall((b"GET /json/50 HTTP/1.1\r\n" + H + b"\r\n") * n + b"".join(b"GET " + p + b" HTTP/1.1\r\n" + H + b"\r\n" for p in (b"/delay/%d" % ms, b"/baseline11?a=1&b=2", b"/json/1", b"/baseline11?a=1&b=3")))
    time.sleep(nap); s.settimeout(3)
    try: got = [r.next() for _ in range(n + 4)]
    except (OSError, AttributeError, ValueError) as e: got = [repr(e).encode()] * (n + 4)
    ok = len({g[2] for g in got[:n] if g}) == 1 and [g and g[2] for g in got[n:n + 2]] == [b"%d" % ms, b"3"] and got[-1] and got[-1][2] == b"4"
    check(f"wait {ms} behind a stuck answer", ok, repr(got[-4:])[:300].encode()); s.close()
print(f"{done - fails}/{done} ok"); sys.exit(1 if fails else 0)
