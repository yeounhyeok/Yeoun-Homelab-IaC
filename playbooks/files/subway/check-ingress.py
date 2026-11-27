"""Do not adopt foreign files, ports or containers; never read key contents."""
import json
import subprocess as sp
from pathlib import Path


def output(*args):
    return sp.check_output(args, text=True).strip()


root = Path('/home/yeoun/docker_volumes/nginx-proxy-manager/letsencrypt')
for f in ('fullchain.pem', 'privkey.pem'):
    p = root/'live/npm-63'/f
    assert p.resolve(strict=True).parent == root/'archive/npm-63'
assert output('tailscale', 'ip', '-4') == '100.124.4.110'
dest = Path('/etc/subway-ingress'); assert not dest.is_symlink()
if dest.exists():
    assert dest.stat().st_uid == 0 and dest.is_dir()
    for f in dest.iterdir():
        assert f.name.split('~')[0] in ('compose.yml','listen.py','nginx.conf') or f.name.endswith('~')
        assert not f.is_symlink() and f.stat().st_uid == 0
ids = output('docker','ps','-aq','--filter','name=^/subway-ingress$').split()
if ids:
    labels = json.loads(output('docker','inspect','-f','{{json .Config.Labels}}',ids[0]))
    assert labels.get('com.docker.compose.project') == 'subway-ingress'
    assert labels.get('com.docker.compose.project.working_dir') == str(dest)
lines = output('ss','-H','-lnt','sport = :18443').splitlines()
assert not lines or (ids and len(lines)==1 and lines[0].split()[3]=='100.124.4.110%tailscale0:18443')
