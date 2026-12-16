#!/usr/bin/env python3
# usage: npm_apply_advanced.py <npm data dir> <proxy_host id>
# Sets proxy_host.advanced_config from <data>/advanced-<id>.conf and replaces the
# advanced block in nginx/proxy_host/<id>.conf.
# NPM renders {{ advanced_config }} in one of two places depending on the template
# version / how the file was last written:
#   "before": after `error_log ...;`, ahead of `location / {` (NPM 2.15 template)
#   "after" : after the default `location / {...}`, ahead of the custom include
# The layout is detected from the DB value already present in the rendered file.
import re, shutil, sqlite3, sys
data, hid = sys.argv[1], int(sys.argv[2])
new = open(f"{data}/advanced-{hid}.conf").read().strip() + "\n"
db = f"{data}/database.sqlite"
c = sqlite3.connect(db)
cur = c.execute("select advanced_config from proxy_host where id=?", (hid,)).fetchone()[0] or ""
conf_p = f"{data}/nginx/proxy_host/{hid}.conf"
conf = open(conf_p).read()
def norm(s):
    # Compare directives, not formatting: ignore comments, whitespace and statement order.
    s = re.sub(r"(?m)^\s*#.*$", "", s)
    return sorted(t.strip() for t in re.split(r"[;{}]", s) if t.strip())
rendered = "\n".join((("  " + l) if l.strip() else "") for l in new.rstrip("\n").split("\n"))

BEFORE = re.compile(r"(\n  error_log [^\n]*;\n)(.*?)(\n  location / \{)", re.S)
AFTER = re.compile(r"(\n  location / \{.*?\n  \}\n)(.*?)(\n  include /data/nginx/custom/server_proxy\[\.\]conf;)", re.S)
mb, ma = BEFORE.search(conf), AFTER.search(conf)
if mb and cur.strip() and norm(cur) == norm(mb.group(2)):
    m, body = mb, "\n" + rendered + "\n"
elif ma and cur.strip() and norm(cur) == norm(ma.group(2)):
    m, body = ma, rendered
elif mb and not cur.strip() and not mb.group(2).strip():
    m, body = mb, "\n" + rendered + "\n"
elif ma and not cur.strip() and not ma.group(2).strip():
    m, body = ma, rendered
else:
    sys.exit("rendered conf does not match the DB advanced_config; refusing to guess")
if cur == new and norm(m.group(2)) == norm(rendered):
    print("OK"); sys.exit(0)
shutil.copy2(db, db + ".pre-advanced")
shutil.copy2(conf_p, conf_p + ".pre-advanced")
c.execute("update proxy_host set advanced_config=?, modified_on=datetime('now') where id=?", (new, hid))
c.commit()
open(conf_p, "w").write(conf[:m.start(2)] + body + conf[m.end(2):])
print("CHANGED")
