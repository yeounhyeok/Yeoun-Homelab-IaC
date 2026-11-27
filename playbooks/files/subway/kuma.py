"""Run locally on the arm controller. Add via authenticated Kuma Socket.IO so
no other monitor stops. Append only our new monitor_group row under a lock.
"""
import json
import os
import sqlite3
import subprocess as sp
import sys
import tempfile
from pathlib import Path

base = Path('/home/ubuntu/docker_volumes/uptimekuma/data/kuma.db')
assert json.loads(sp.check_output(['docker','inspect','--format','{{json .Mounts}}','uptimekuma']))[0]['Source'] == str(base.parent)
check = sys.argv[1] == 'check'
db = sqlite3.connect(f'file:{base}?mode={"ro" if check else "rw"}', uri=True, timeout=10)
name = 'subway'; url = 'https://subway.yeoun.org/health'
assert db.execute('select g.name,p.slug from `group` g join status_page p on p.id=g.status_page_id where g.id=1').fetchall() == [('서비스','getmeinfouptimekuma')]
assert db.execute('select id from notification where id in (1,2,3) order by id').fetchall() == [(1,), (2,), (3,)]
assert db.execute('select type,interval,retry_interval,maxretries,timeout,resend_interval,method,ignore_tls,accepted_statuscodes_json from monitor where id=22').fetchone() == ('http',60,60,1,48,0,'GET',0,'["200-299"]')

def lookup():
    return db.execute('select id,name,url,type,active,interval,retry_interval,maxretries,timeout,accepted_statuscodes_json,description from monitor where lower(name)=? or lower(url) like ?', (name,'%subway.yeoun.org%')).fetchall()

mark = 'Managed by subway_publish.yml'

def verify(rows):
    assert len(rows)==1 and rows[0][1:] == (name,url,'http',1,60,60,1,48,'["200-299"]',mark), 'occupied or drifted monitor'
    mid = rows[0][0]; assert db.execute('select notification_id from monitor_notification where monitor_id=? order by notification_id',(mid,)).fetchall() == [(1,), (2,), (3,)]
    return mid

rows = lookup()
if rows:
    mid = verify(rows)
    if db.execute('select group_id from monitor_group where monitor_id=?',(mid,)).fetchall() == [(1,)]:
        print('EQUAL id=',mid); sys.exit(0)
    assert not db.execute('select 1 from monitor_group where monitor_id=?',(mid,)).fetchall(), 'unexpected group'
if check:
    print('CHANGE provision monitor/group'); sys.exit(0)
backupdir = Path('/home/ubuntu/backups/uptimekuma'); assert backupdir.is_dir()
fd, backup = tempfile.mkstemp(dir=backupdir,prefix='kuma.db.before-subway-'); os.close(fd)
with sqlite3.connect(backup) as dest:
    db.backup(dest); assert dest.execute('pragma quick_check').fetchone()==('ok',)
if not rows:
    item = json.loads(sp.check_output(['bw','get','item','uptime.yeoun.org'],stderr=sp.DEVNULL)); assert item['name']=='uptime.yeoun.org'
    login = {k:item['login'][k] for k in ('username','password')}; assert all(login.values())
    monitor = dict(name=name,url=url,type='http',description=mark,active=True,interval=60,retryInterval=60,maxretries=1,timeout=48,resendInterval=0,method='GET',ignoreTls=False,accepted_statuscodes=['200-299'],notificationIDList={str(i):True for i in (1,2,3)})
    js = Path(__file__).with_name('kuma-add.js').read_text(); assert not lookup(), 'concurrent creation'
    result=sp.run(['docker','exec','-i','uptimekuma','node','-e',js],input=json.dumps(dict(login=login,monitor=monitor)),capture_output=True,text=True,timeout=35)
    assert result.returncode == 0, f'Kuma login/add failed rc={result.returncode}; inspect target before retry'
    assert int(result.stdout.strip()) == verify(lookup())
db.execute('begin immediate'); mid=verify(lookup()); assert not db.execute('select 1 from monitor_group where monitor_id=?',(mid,)).fetchall()
db.execute('insert into monitor_group(monitor_id,group_id,weight) select ?,1,coalesce(max(weight),0)+1 from monitor_group where group_id=1',(mid,)); db.commit()
print(f'CHANGE id={mid} backup={backup}')
