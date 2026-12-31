#!/usr/bin/env python3
"""Runs another check file with every connection over TLS. A connection that ends without a close_notify
raises an error in the check. Usage: over_tls.py FILE ARGS..."""
import select, socket, ssl, sys

ctx = ssl.create_default_context(); ctx.check_hostname = False; ctx.verify_mode = ssl.CERT_NONE
plain, pick = socket.create_connection, select.select

class Secure(ssl.SSLSocket):
    def recv(self, *a):
        try: return super().recv(*a)
        except ssl.SSLZeroReturnError: return b""  # a close_notify: the clean end
        except ssl.SSLWantReadError: raise BlockingIOError
    def send(self, *a):
        try: return super().send(*a)
        except (ssl.SSLWantWriteError, ssl.SSLWantReadError): raise BlockingIOError
    def shutdown(self, how):
        """The end of our side only: the close_notify goes, the reading goes on."""
        t = self.gettimeout(); self.settimeout(0)
        try: self._sslobj.shutdown()
        except ssl.SSLWantReadError: pass
        self.settimeout(t)

ctx.sslsocket_class = Secure

def connect(*a, **k):
    s = ctx.wrap_socket(plain(*a, **k), suppress_ragged_eofs=False)
    assert s.version() == "TLSv1.3" and s.cipher()[0] == "TLS_AES_128_GCM_SHA256", (s.version(), s.cipher())
    # The session tickets come after the handshake: taken now, or they look like an answer.
    pick([s], [], [], 1); s.settimeout(0)
    try: s.read(1)
    except ssl.SSLWantReadError: pass
    s.settimeout(a[1] if len(a) > 1 else None)
    return s

def ready(r, w, x, t=None):
    """What is decrypted already counts as ready."""
    has = [s for s in r if isinstance(s, ssl.SSLSocket) and s.pending()]
    return (has, [], []) if has else pick(r, w, x, t)

socket.create_connection, select.select = connect, ready
sys.argv = sys.argv[1:]
exec(compile(open(sys.argv[0]).read(), sys.argv[0], "exec"), {"__name__": "__main__", "__file__": sys.argv[0]})
