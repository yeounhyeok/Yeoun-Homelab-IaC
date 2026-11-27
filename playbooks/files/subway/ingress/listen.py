"""Give nginx an interface-bound socket. Reload only this instance on renewal."""
import os
import signal
import socket
import subprocess
from pathlib import Path


def generation():
    root = Path('/etc/letsencrypt/live/npm-63')
    stats = [(root / f).stat() for f in ('fullchain.pem', 'privkey.pem')]
    return [(s.st_ino, s.st_mtime_ns) for s in stats]


cmd = ['/usr/sbin/nginx', '-e', '/dev/stderr', '-c', '/config/nginx.conf']
loaded = generation()
with socket.socket() as sock:
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_BINDTODEVICE, b'tailscale0\0')
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(('100.124.4.110', 18443))
    sock.listen(511)
    sock.setblocking(False)
    nginx = subprocess.Popen(cmd, pass_fds=(sock.fileno(),),
                             env={**os.environ, 'NGINX': f'{sock.fileno()};'})
signal.signal(signal.SIGTERM, lambda *_: nginx.terminate())
while True:
    try:
        raise SystemExit(nginx.wait(timeout=30))
    except subprocess.TimeoutExpired:
        pass
    current = generation()
    if current != loaded and subprocess.run(cmd + ['-t']).returncode == 0:
        nginx.send_signal(signal.SIGHUP)
        loaded = current
