"""Creation only. Never adopt or rewrite another NPM host."""
import json
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

check = sys.argv[1] == 'check'
base = Path('/home/yeoun/docker_volumes/nginx-proxy-manager/data')
name = 'subway.yeoun.org'
# Use the transport peer before any real_ip processing, not a header. Exclude
# the host-network connector's own addresses, loopback and all Docker bridges.
gate = r'''# subway: private HTTPS only
if ($realip_remote_addr = 100.124.4.110) { return 403; }
if ($realip_remote_addr = 192.168.55.224) { return 403; }
if ($realip_remote_addr !~ "^(100[.](6[4-9]|[7-9][0-9]|1[01][0-9]|12[0-7])[.]|192[.]168[.]55[.])") { return 403; }
if ($scheme != https) { return 403; }'''
fields = dict(owner_user_id=1, domain_names=json.dumps([name]), forward_host='100.107.164.5',
              forward_port=18784, access_list_id=0, certificate_id=63, ssl_forced=1,
              caching_enabled=0, block_exploits=0, advanced_config=gate, allow_websocket_upgrade=1,
              http2_support=1, forward_scheme='http', enabled=1, locations='[]', hsts_enabled=1,
              hsts_subdomains=0, trust_forwarded_proto=0, is_deleted=0)


def render(i):
    return f'''# Managed by subway_publish.yml
server {{
  listen 80;
  listen [::]:80;
  listen 443 ssl;
  listen [::]:443 ssl;
  http2 on;
  server_name {name};
  {gate}
  include conf.d/include/ssl-cache.conf;
  include conf.d/include/ssl-ciphers.conf;
  ssl_certificate /etc/letsencrypt/live/npm-63/fullchain.pem;
  ssl_certificate_key /etc/letsencrypt/live/npm-63/privkey.pem;
  add_header Strict-Transport-Security "max-age=63072000" always;
  access_log /data/logs/proxy-host-{i}_access.log proxy;
  error_log /data/logs/proxy-host-{i}_error.log warn;
  location / {{
    proxy_pass http://100.107.164.5:18784;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection $http_connection;
    proxy_set_header X-Real-IP $realip_remote_addr;
    proxy_set_header X-Forwarded-For $realip_remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
  }}
}}
'''


def nginx(*args):
    subprocess.run(['docker', 'exec', 'nginx-proxy-manager', 'nginx', *args], check=True)


os.umask(0o077)
db = sqlite3.connect(f'file:{base}/database.sqlite?mode={"ro" if check else "rw"}', uri=True)
db.row_factory = sqlite3.Row
if not check:
    db.execute('BEGIN IMMEDIATE')
assert '*.yeoun.org' in json.loads(db.execute('select domain_names from certificate where id=63 and is_deleted=0').fetchone()[0])
folder = base/'nginx/proxy_host'
found = []
for table in ('proxy_host', 'redirection_host', 'dead_host'):
    for row in db.execute(f'select * from {table} where is_deleted=0'):
        if name in [d.lower().rstrip('.') for d in json.loads(row['domain_names'])]:
            assert table == 'proxy_host' and all(row[k] == v for k, v in fields.items()), 'hostname occupied or drifted'
            found.append(row['id'])
        elif table == 'proxy_host':
            assert row['forward_port'] != 18784, 'upstream port claimed; review'
confs = [p for p in (base/'nginx').rglob('*.conf') if name in p.read_text().lower()]
if found:
    path = folder/f'{found[0]}.conf'
    assert len(found) == 1 and confs == [path] and path.read_text() == render(found[0]), 'conf drift'
    print('EQUAL id=', found[0]); sys.exit(0)
assert not confs, 'unowned conf'
nginx('-t')
if check:
    print('CHANGE create private proxy'); sys.exit(0)
fd, backup = tempfile.mkstemp(prefix='database.sqlite.before-subway-', dir=base); os.close(fd)
source = sqlite3.connect(f'file:{base}/database.sqlite?mode=ro', uri=True)
with sqlite3.connect(backup) as dest:
    source.backup(dest)
    assert dest.execute('pragma quick_check').fetchone() == ('ok',)
cols = ','.join(fields); marks = ','.join('?' * len(fields))
i = db.execute(f"insert into proxy_host (created_on,modified_on,meta,{cols}) values(datetime('now'),datetime('now'),'{{}}',{marks})", list(fields.values())).lastrowid
path = folder/f'{i}.conf'
with path.open('x') as out:
    out.write(render(i))
try:
    nginx('-t'); nginx('-s', 'reload'); db.commit()
except BaseException:
    db.rollback(); path.unlink(); nginx('-t'); nginx('-s', 'reload'); raise
print(f'CHANGE id={i} backup={backup}')
