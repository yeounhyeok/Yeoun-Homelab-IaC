"""Append only our card; keep every other byte and verify the parsed delta."""
import copy
import os
import sys
import tempfile
from pathlib import Path

import yaml

p = Path('/home/yeoun/docker_volumes/homepage/config/services.yaml')
assert not p.is_symlink() and p.stat().st_nlink == 1
st = p.stat(); original = p.read_bytes(); text = original.decode()
name = '여유석 (4호선 혼잡도)'
group = '앱·도구'
legacy = 'https://subway.yeoun.org'
href = legacy + ':18443'
card = {name: {'href': href, 'ping': legacy, 'description': '4호선 실시간 혼잡도 · 내부망'}}
old = yaml.safe_load(text); expected = copy.deepcopy(old)
groups = [i for i, g in enumerate(old) if group in g]; assert len(groups) == 1
i = groups[0]
found = [(key, c) for g in old for key, cards in g.items() for c in cards
         if name in c or any(isinstance(v, dict) and str(v.get('href', '')).rstrip('/') in (legacy, href) for v in c.values())]
if found:
    if found == [(group, card)]:
        print('EQUAL'); sys.exit(0)
    prior = copy.deepcopy(card); prior[name]['href'] = legacy
    assert found == [(group, prior)], 'card name or href occupied'
    expected[i][group][old[i][group].index(prior)] = card
    line = '      href: ' + legacy + '\n'; assert text.count(line) == 1
    new = text.replace(line, '      href: ' + href + '\n')
else:
    assert name not in text and 'subway.yeoun.org' not in text
    expected[i][group].append(card)
    anchor = '- 노드:\n'; assert list(old[i+1]) == ['노드'] and text.count('\n'+anchor) == 1
    block = '  - '+name+':\n'+''.join('      '+k+': '+v+'\n' for k,v in card[name].items())
    new = text.replace('\n'+anchor, '\n'+block+anchor)
assert yaml.safe_load(new) == expected
if sys.argv[1] == 'check':
    print('CHANGE subway href/card'); sys.exit(0)
backups = p.parent.parent/'subway-backups'; backups.mkdir(mode=0o700, exist_ok=True)
with tempfile.NamedTemporaryFile(dir=backups, prefix='services.yaml.', delete=False) as b:
    b.write(original)
with tempfile.NamedTemporaryFile(dir=p.parent, prefix='.subway-', delete=False) as t:
    try:
        t.write(new.encode()); t.flush(); os.fsync(t.fileno()); os.fchmod(t.fileno(), st.st_mode & 0o777)
        assert (os.fstat(t.fileno()).st_uid, os.fstat(t.fileno()).st_gid) == (st.st_uid, st.st_gid)
        assert p.read_bytes() == original and p.stat().st_ino == st.st_ino, 'concurrent edit'
        os.replace(t.name, p)
    finally:
        Path(t.name).unlink(missing_ok=True)
assert p.read_bytes() == new.encode()
print('CHANGE backup='+b.name)
