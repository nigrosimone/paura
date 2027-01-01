#!/usr/bin/env python3
"""Connections move between workers with the load, and no answer is lost on the way.
Usage: gather.py PORT PID WORKERS LOAD|- FILES [TLS]. PID is the process with the workers, LOAD the built load.c."""
import glob, os, random, re, socket, ssl, sys, time

PORT, PID, N = int(sys.argv[1]), sys.argv[2], int(sys.argv[3]); LOAD = sys.argv[4].strip("-"); FILES = sys.argv[5]; TLS = len(sys.argv) > 6; fails = 0; rnd = random.Random(5)
ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE

def conn():
    s = socket.create_connection(("127.0.0.1", PORT), 5); s.setsockopt(6, 1, 1)
    return ctx.wrap_socket(s) if TLS else s

def check(name, ok, got=""):
    global fails
    print("ok  " if ok else "FAIL", name, got)
    if not ok: fails += 1

def spread():
    """Connections in each worker's epoll. Every thread has its own descriptors."""
    out = {}
    for t in glob.glob(f"/proc/{PID}/task/*"):
        for f in glob.glob(t + "/fd/*"):
            try:
                if "eventpoll" not in os.readlink(f): continue
                x = open(t + "/fdinfo/" + f.rsplit("/", 1)[1]).read()
            except OSError: continue
            out[t] = sum(1 for d in re.findall(r"data:\s*([0-9a-f]+)", x) if int(d, 16) & 0xffffffff < 0xfffffff0)
    return sorted(out.values(), reverse=True)

def answer(s, n):
    """The bodies of n answers."""
    b = b""; out = []; s.settimeout(3)
    while len(out) < n:
        h, sep, rest = b.partition(b"\r\n\r\n"); k = int(re.search(rb"(?i)content-length: (\d+)", h).group(1)) if sep else 0
        if sep and len(rest) >= k: out.append(rest[:k]); b = rest[k:]; continue
        d = s.recv(1 << 16)
        if not d: raise ConnectionError("closed")
        b += d
    return out

def ask(k): return b"GET /baseline11?a=%d&b=1 HTTP/1.1\r\nHost: x\r\n\r\n" % k

def calm(cs, secs):
    """Few requests: whole, in two pieces, pipelined, delayed, with a body."""
    bad = done = 0; end = time.time() + secs
    while time.time() < end:
        c = rnd.choice(cs); k = rnd.randrange(1000); kind = rnd.randrange(5)
        try:
            if kind == 0: c.sendall(ask(k)); ok = answer(c, 1) == [b"%d" % (k + 1)]
            elif kind == 1: q = ask(k); at = rnd.randrange(1, len(q)); c.sendall(q[:at]); time.sleep(rnd.choice((0.001, 0.02))); c.sendall(q[at:]); ok = answer(c, 1) == [b"%d" % (k + 1)]
            elif kind == 2: c.sendall(b"".join(ask(k + j) for j in range(20))); ok = answer(c, 20) == [b"%d" % (k + j + 1) for j in range(20)]
            elif kind == 3: c.sendall(b"GET /delay/15 HTTP/1.1\r\nHost: x\r\n\r\n" + ask(k)); ok = answer(c, 2) == [b"15", b"%d" % (k + 1)]
            else: b = os.urandom(rnd.randrange(1, 200000)); c.sendall(b"POST /echo HTTP/1.1\r\nHost: x\r\nContent-Length: %d\r\n\r\n" % len(b) + b[:len(b) // 2]); time.sleep(0.002); c.sendall(b[len(b) // 2:]); ok = answer(c, 1) == [b]
        except Exception as e: ok = False; print(kind, repr(e)); cs.remove(c)
        done += 1; bad += not ok
    return done, bad

# A server where a worker takes no more connections once it has MOST.
if os.environ.get("MOST"):
    most = int(os.environ["MOST"]); cs = [conn() for _ in range(300)]; was = spread()
    for _n in range(8):
        done, bad = calm(cs, 1); now = spread()
        if bad or now[1] >= most - 2: break
    check("crowd: all answers", bad == 0, f"{done} requests"); check("crowd: two workers are full, none has more", now[1] >= most - 2 and now[0] <= max(most, was[0]) and sum(now) == 300, f"{was} {now}")
    sys.exit(fails != 0)

cs = [conn() for _ in range(64)]
for c in cs: c.sendall(ask(1)); answer(c, 1)
first = spread(); check("64 connections, all workers", sum(first) == 64 and len(first) == N, first)
# The first measure of a load is too low to trust: nothing moves in the first 50 ms and some.
for _n in range(5):
    time.sleep(0.5); was = spread(); t0 = time.time()
    while time.time() - t0 < 0.08:
        for c in cs: c.sendall(ask(1))
        for c in cs: answer(c, 1)
    now = spread()
    if time.time() - t0 < 0.1: break  # else the machine was too slow to tell
check("a load begins: nobody moves yet", now == was, now)
done, bad = calm(cs, 4); now = spread()
check("calm: all answers", bad == 0, f"{done} requests"); check("calm: one worker has them", now[0] >= 62 and sum(now) == 64, now)
# A file on its way stays with its worker, and the connection moves after it.
data = open(FILES + "/long.bin", "rb").read(); fs = [conn() for _ in range(12)]
for c in fs: c.sendall(b"GET /file/long.bin HTTP/1.1\r\nHost: x\r\n\r\n" + ask(7))
done, bad = calm(cs, 1); ok = 0
for c in fs:
    try: ok += answer(c, 2) == [data, b"8"]
    except Exception as e: print(repr(e))
check("files: all whole", bad == 0 and ok == 12, f"{ok} of 12")
# A worker with two or three quiet connections may need some seconds to see that it can go.
for _n in range(6):
    done, bad = calm(cs + fs, 2); now = spread()
    if bad or now[0] >= 74: break
check("files: one worker has them after", bad == 0 and now[0] >= 74 and sum(now) == 76, now)
for c in fs: c.close()
# Then more than one worker can do, from the C generator.
if LOAD:
    import subprocess
    p = subprocess.Popen([LOAD, str(PORT), "/baseline11?a=1&b=2", "-c", "128", "-t", "4", "-d", "3"], stdout=subprocess.PIPE, text=True)
    time.sleep(2); now = spread(); out = p.communicate()[0].split()
    check("busy: no errors", out[2] == "0", " ".join(out)); check("busy: all workers have some", min(now) > 0, now)
    done, bad = calm(cs, 2); now = spread()
    check("calm again: all answers", bad == 0, f"{done} requests"); check("calm again: one worker has them", now[0] >= 62 and sum(now) == 64, now)
# Every socket that moved is closed everywhere: only the listeners and the workers' own pairs stay.
for c in cs: c.close()
time.sleep(0.5); left = []
for t in glob.glob(f"/proc/{PID}/task/*"):
    n = 0
    for f in glob.glob(t + "/fd/*"):
        try: n += os.readlink(f).startswith("socket:")
        except OSError: pass
    left.append(n)
check("nothing is left open", sum(spread()) == 0 and max(left) <= 2 * N + 2, left)
sys.exit(1 if fails else 0)
