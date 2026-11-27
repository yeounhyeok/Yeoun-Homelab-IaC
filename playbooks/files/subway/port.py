"""Read only: an absent sibling origin is OK, a foreign listener is not."""
import json
import subprocess as sp

ids = sp.check_output(['docker','ps','-aq'], text=True).split()
ours = False
for i in ids:
    ports = json.loads(sp.check_output(['docker','inspect','-f','{{json .HostConfig.PortBindings}}',i])) or {}
    for port, binds in ports.items():
        for b in binds or []:
            if b.get('HostPort') == '18784':
                owner = sp.check_output(['docker','inspect','-f','{{.Name}} {{index .Config.Labels "com.docker.compose.project"}}',i],text=True).strip()
                assert owner == '/subway subway' and b['HostIp']=='100.107.164.5' and port=='8080/tcp', 'foreign Docker binding'
                ours = True
for line in sp.check_output(['ss','-H','-lnt','sport = :18784'],text=True).splitlines():
    assert ours and line.split()[3]=='100.107.164.5:18784', 'foreign listener'
print('Origin binding:', 'owned' if ours else 'unclaimed')
