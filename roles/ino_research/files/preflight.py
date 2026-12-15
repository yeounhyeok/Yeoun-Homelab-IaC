"""Fail closed before provisioning or touching CUDA; never print login details."""
import hashlib
import json
import os
from pathlib import Path
import platform
import pwd
import shutil
import subprocess
import sys


def output(*cmd):
    return subprocess.check_output(cmd, text=True, timeout=5).strip()


user = pwd.getpwuid(os.geteuid())
home = Path('/home/yeoun')
osinfo = platform.freedesktop_os_release()
if (platform.node(), platform.machine(), osinfo['ID'], osinfo['VERSION_ID'], user.pw_name) != (
        sys.argv[2], 'x86_64', 'ubuntu', '26.04', 'yeoun'):
    sys.exit('Unexpected machine or user')
if Path.home() != home or home.resolve() != home or home.stat().st_uid != user.pw_uid:
    sys.exit('Unexpected home')
root = home / 'ino-research'
if root.is_symlink() or (root.exists() and (not root.is_dir() or root.stat().st_uid != user.pw_uid)):
    sys.exit('Unexpected research path')
if root.exists():
    marker = root / '.ansible-managed'
    if any(p.is_symlink() for p in root.iterdir()) or not marker.is_file() or marker.read_text() != 'ino_research\n':
        sys.exit('Unmanaged path or symlink: inspect first')
if shutil.disk_usage(home).free < 45 * 2**30:
    sys.exit('Insufficient free space including reserve')
boot = hashlib.sha256(Path('/proc/sys/kernel/random/boot_id').read_bytes()).hexdigest()[:12]
confirmed = json.loads(sys.argv[1])
for row in output('loginctl', 'list-sessions', '--no-legend', '--no-pager').splitlines():
    sid, _, name, *_ = row.split()
    if name == 'yeoun':
        continue
    start = output('loginctl', 'show-session', sid, '-p', 'TimestampMonotonic', '--value')
    if name != sys.argv[3] or f'{boot}:{sid}:{start}' not in confirmed:
        sys.exit('Unconfirmed session: stop for review')
if any(row.split()[0] not in ('yeoun', sys.argv[3]) for row in output('who').splitlines()):
    sys.exit('Unexpected login')
if not Path('/sys/module/nvidia').is_dir():
    sys.exit('NVIDIA driver not already loaded; inspect boot first')
if output('nvidia-smi', '--query-gpu=name', '--format=csv,noheader') != 'NVIDIA GeForce RTX 4060 Ti':
    sys.exit('Unexpected GPU')
if output('nvidia-smi', '--query-compute-apps=pid', '--format=csv,noheader'):
    sys.exit('GPU busy; no jobs will be stopped')
print('existing' if root.exists() else 'new')
