#!/usr/bin/python3 -I
"""Private My Drive bootstrap. Never log config, OAuth responses or file names."""
import configparser
import fcntl
import json
import os
from pathlib import Path
import re
import stat
import subprocess as sp
import sys
import tempfile

BASE = Path('/home/yeoun/ino-drive')
BIN = BASE / 'rclone'
CONF = BASE / 'rclone.conf'
ENV = {'HOME': str(BASE.parent), 'PATH': '/usr/bin:/bin', 'LANG': 'C.UTF-8'}


def require(ok, why):
    if not ok:
        sys.exit(why)


def private(p, mode):
    s = p.lstat()
    require(s.st_uid == os.getuid() and stat.S_IMODE(s.st_mode) & 0o707 == mode & 0o707 and
            (stat.S_ISDIR(s.st_mode) if p == BASE else stat.S_ISREG(s.st_mode)),
            'Unexpected owner, file type or permissions')


def run(conf, *args):
    return sp.check_output([BIN, '--config', conf, '--retries', '1', *args], env=ENV,
                           stdin=sp.DEVNULL, stderr=sp.DEVNULL, timeout=75, text=True)


def settings(conf, rooted):
    private(conf, 0o600)
    cfg = configparser.ConfigParser(interpolation=None)
    cfg.read(conf)
    r = cfg['vilab']
    require(cfg.sections() == ['vilab'] and r['type'] == 'drive' and r['scope'] == 'drive.file'
            and not r.get('team_drive') and r.getboolean('skip_shortcuts')
            and json.loads(r['token']).get('refresh_token'), 'Review OAuth grant')
    if rooted:
        require(re.fullmatch('[a-zA-Z0-9_-]{10,}', r.get('root_folder_id', '')), 'No pinned folder')
    return cfg


def login(conf):
    args = ['/usr/bin/timeout', '-k', '5', '300', BIN, '--config', conf, 'config', 'update',
            'vilab', 'config_is_local=true', 'config_auth_no_browser=true',
            'config_change_team_drive=false', '--no-output']
    with sp.Popen(args, stdin=sp.DEVNULL, stdout=sp.PIPE, stderr=sp.STDOUT,
                  text=True, env=ENV) as process:
        if process.stdout is None:
            sys.exit('Missing OAuth output pipe')
        for line in process.stdout:
            link = re.search(r'http://127\.0\.0\.1:53682/auth\?state=[\w.%-]+={0,2}', line)
            if link:
                print('Open on this Mac; do not share the URL:', link[0], flush=True)
        require(process.wait() == 0, 'Google authorization failed or timed out')


def connect():
    require(not os.path.lexists(CONF), 'Already configured; use status')
    require(not sys.stdin.isatty(), 'Redirect the desktop app JSON via SSH stdin')
    app = json.loads(sys.stdin.buffer.read(65536))['installed']
    cid, secret = app['client_id'], app['client_secret']
    require(re.fullmatch(r'[a-zA-Z0-9_-]+\.apps\.googleusercontent\.com', cid)
            and re.fullmatch(r'[a-zA-Z0-9_-]{12,256}', secret), 'Invalid desktop client')
    with tempfile.TemporaryDirectory(dir=BASE) as tmp:
        conf = Path(tmp) / 'setup.conf'
        conf.write_text(f'[vilab]\ntype = drive\nclient_id = {cid}\nclient_secret = {secret}\n'
                        'scope = drive.file\nskip_shortcuts = true\n')
        login(conf)
        settings(conf, False)
        print('Checking app-visible VILAB in My Drive...', flush=True)
        def folders():
            return [f for f in json.loads(run(conf, 'lsjson', 'vilab:', '--dirs-only'))
                    if f['Name'] == 'VILAB' and f['IsDir']]
        matches = folders()
        if not matches:
            run(conf, 'mkdir', 'vilab:VILAB')
            matches = folders()
        require(len(matches) == 1, 'Expected exactly one app-visible VILAB')
        cfg = settings(conf, False)
        cfg['vilab']['root_folder_id'] = matches[0]['ID']
        with conf.open('w') as out:
            cfg.write(out)
        settings(conf, True)
        run(conf, 'lsf', 'vilab:', '--max-depth', '1')
        os.link(conf, CONF)
    print('VILAB connected; folder listing OK')


def main():
    os.umask(0o077)
    require(BASE.resolve() == BASE and Path.home() == BASE.parent, 'Unexpected home')
    private(BASE, 0o700)
    private(BIN, 0o700)
    private(BASE / 'drive', 0o700)
    with (BASE / '.managed').open() as marker:
        fcntl.flock(marker, fcntl.LOCK_EX | fcntl.LOCK_NB)
        require(marker.read() == 'ino-drive\n', 'Missing marker')
        if sys.argv[1:] == ['check']:
            version = run('/dev/null', 'version').splitlines()[0]
            require(version == 'rclone v1.76.1', 'Unexpected version')
            if os.path.lexists(CONF):
                private(CONF, 0o600)
            print(version, 'private tools OK; config present:', CONF.exists())
        elif sys.argv[1:] == ['connect']:
            connect()
        elif sys.argv[1:] == ['status']:
            require(CONF.exists(), 'Google authorization pending')
            settings(CONF, True)
            run(CONF, 'lsf', 'vilab:', '--max-depth', '1')
            print('VILAB listing OK; drive.file; shortcuts skipped', flush=True)
            usage = json.loads(run(CONF, 'about', 'vilab:', '--json'))
            print('Account quota in bytes:', {k: usage.get(k) for k in ('total', 'free')})
        else:
            sys.exit('Usage: drive check | connect | status')


if __name__ == '__main__':
    try:
        main()
    except Exception as exc:
        sys.exit('Check client JSON, Drive API and SSH tunnel: ' + type(exc).__name__)
