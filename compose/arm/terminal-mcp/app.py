"""terminal-mcp: remote MCP server that lets an authenticated LLM client run
commands on Yeoun's homelab nodes over SSH.

Security model (single owner):
  * OAuth 2.1 (DCR + PKCE, rotating refresh tokens) via the official MCP SDK
  * resource-owner login = password (scrypt) + TOTP (RFC 6238, replay-protected)
  * redirect URIs restricted to Claude's hosted callback + loopback (Claude Code)
  * global brute-force lockout, tokens stored only as SHA-256 hashes
  * every tool call appended to an audit log; /data/LOCKDOWN file = kill switch
Outer layers (Cloudflare WAF IP allowlist, tailnet-only bind) live in IaC/NPM.
"""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import html
import json
import os
import secrets
import shlex
import sqlite3
import struct
import time
import uuid
from pathlib import Path
from urllib.parse import urlparse

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    AuthorizeError,
    RefreshToken,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions, RevocationOptions
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from starlette.requests import Request
from starlette.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response

# ----------------------------------------------------------------- config
PUBLIC_URL = os.environ["TERMMCP_PUBLIC_URL"].rstrip("/")
PUBLIC_HOST = urlparse(PUBLIC_URL).netloc
DATA = Path(os.environ.get("TERMMCP_DATA", "/data"))
NODES = json.loads(Path(os.environ.get("TERMMCP_NODES", "/config/nodes.json")).read_text())
SSH_KEY = os.environ.get("TERMMCP_SSH_KEY", "/ssh/id_ed25519")
PW_HASH = os.environ["TERMMCP_PASSWORD_HASH"]  # scrypt$n$r$p$salt_b64$hash_b64
TOTP_SECRET = os.environ["TERMMCP_TOTP_SECRET"]  # base32
SCOPE = "term"
ACCESS_TTL = 3600
REFRESH_TTL = 30 * 86400
CODE_TTL = 300
PENDING_TTL = 600
MAX_CLIENTS = 50
OUT_HEAD, OUT_TAIL = 8000, 22000
MAX_PARALLEL = 6

ALLOWED_REDIRECTS = {
    "https://claude.ai/api/mcp/auth_callback",
    "https://claude.com/api/mcp/auth_callback",
}
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "[::1]"}

DATA.mkdir(parents=True, exist_ok=True)
AUDIT = DATA / "audit.jsonl"
LOCKDOWN = DATA / "LOCKDOWN"
KNOWN_HOSTS = DATA / "known_hosts"

# ----------------------------------------------------------------- storage
_db = sqlite3.connect(DATA / "state.db", isolation_level=None, check_same_thread=False)
_db.executescript(
    """
    CREATE TABLE IF NOT EXISTS clients(client_id TEXT PRIMARY KEY, body TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS tokens(
        hash TEXT PRIMARY KEY, kind TEXT NOT NULL, client_id TEXT NOT NULL,
        scopes TEXT NOT NULL, expires_at INTEGER NOT NULL, family TEXT NOT NULL);
    CREATE INDEX IF NOT EXISTS tokens_family ON tokens(family);
    CREATE TABLE IF NOT EXISTS kv(k TEXT PRIMARY KEY, v TEXT NOT NULL);
    """
)


def _h(tok: str) -> str:
    return hashlib.sha256(tok.encode()).hexdigest()


def kv_get(k: str, default: str = "") -> str:
    r = _db.execute("SELECT v FROM kv WHERE k=?", (k,)).fetchone()
    return r[0] if r else default


def kv_set(k: str, v: str) -> None:
    _db.execute("INSERT INTO kv(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (k, v))


def audit(event: dict) -> None:
    event["ts"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    fd = os.open(AUDIT, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    with os.fdopen(fd, "a") as f:
        f.write(json.dumps(event, ensure_ascii=False) + "\n")


# ----------------------------------------------------------------- credentials
def verify_password(pw: str) -> bool:
    try:
        _, n, r, p, salt, want = PW_HASH.split(":")  # scrypt:n:r:p:salt_b64:hash_b64
        got = hashlib.scrypt(
            pw.encode(), salt=base64.b64decode(salt), n=int(n), r=int(r), p=int(p), dklen=32,
            maxmem=256 * 1024 * 1024,
        )
        return hmac.compare_digest(got, base64.b64decode(want))
    except Exception:
        return False


def _totp_at(counter: int) -> str:
    key = base64.b32decode(TOTP_SECRET.replace(" ", "").upper() + "=" * (-len(TOTP_SECRET) % 8))
    d = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    o = d[-1] & 0xF
    return f"{(struct.unpack('>I', d[o:o + 4])[0] & 0x7FFFFFFF) % 10**6:06d}"


def verify_totp(code: str, commit: bool = True) -> bool:
    """Check a TOTP code. commit=True burns the counter (replay protection)."""
    code = code.strip().replace(" ", "")
    if len(code) != 6 or not code.isdigit():
        return False
    now = int(time.time() // 30)
    last = int(kv_get("totp_last", "0"))
    for c in (now - 1, now, now + 1):
        if c > last and hmac.compare_digest(_totp_at(c), code):
            if commit:
                kv_set("totp_last", str(c))
            return True
    return False


# ----------------------------------------------------------------- brute-force lockout
_fail_times: list[float] = []
LOCK_AFTER, LOCK_WINDOW, LOCK_FOR = 5, 900, 900
_locked_until = 0.0


def locked() -> bool:
    return time.time() < _locked_until


def register_failure() -> None:
    global _locked_until
    now = time.time()
    _fail_times[:] = [t for t in _fail_times if now - t < LOCK_WINDOW] + [now]
    if len(_fail_times) >= LOCK_AFTER:
        _locked_until = now + LOCK_FOR
        _fail_times.clear()


# ----------------------------------------------------------------- OAuth provider
class Provider:
    def __init__(self) -> None:
        self.codes: dict[str, AuthorizationCode] = {}
        self.pending: dict[str, tuple[float, OAuthClientInformationFull, AuthorizationParams]] = {}

    # --- clients
    async def get_client(self, client_id: str):
        r = _db.execute("SELECT body FROM clients WHERE client_id=?", (client_id,)).fetchone()
        return OAuthClientInformationFull.model_validate_json(r[0]) if r else None

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        for u in client_info.redirect_uris or []:
            s = str(u)
            pu = urlparse(s)
            ok = s in ALLOWED_REDIRECTS or (pu.scheme == "http" and pu.hostname in {"localhost", "127.0.0.1"})
            if not ok:
                audit({"evt": "register_rejected", "redirect": s})
                raise RegistrationError(error="invalid_redirect_uri", error_description="redirect_uri not allowed")
        n = _db.execute("SELECT COUNT(*) FROM clients").fetchone()[0]
        if n >= MAX_CLIENTS:
            _db.execute("DELETE FROM clients WHERE client_id IN (SELECT client_id FROM clients LIMIT 10)")
        _db.execute(
            "INSERT OR REPLACE INTO clients(client_id, body) VALUES(?,?)",
            (client_info.client_id, client_info.model_dump_json()),
        )
        audit({"evt": "client_registered", "client": client_info.client_name, "id": client_info.client_id})

    # --- authorize -> our login page
    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        now = time.time()
        for k in [k for k, v in self.pending.items() if now - v[0] > PENDING_TTL]:
            self.pending.pop(k, None)
        rid = secrets.token_urlsafe(24)
        self.pending[rid] = (now, client, params)
        return f"{PUBLIC_URL}/login?req={rid}"

    def finish_login(self, rid: str) -> str | None:
        item = self.pending.pop(rid, None)
        if not item or time.time() - item[0] > PENDING_TTL:
            return None
        _, client, params = item
        code = secrets.token_urlsafe(32)
        self.codes[code] = AuthorizationCode(
            code=code,
            scopes=params.scopes or [SCOPE],
            expires_at=time.time() + CODE_TTL,
            client_id=client.client_id,
            code_challenge=params.code_challenge,
            redirect_uri=params.redirect_uri,
            redirect_uri_provided_explicitly=params.redirect_uri_provided_explicitly,
            resource=params.resource,
            subject="owner",
        )
        return construct_redirect_uri(str(params.redirect_uri), code=code, state=params.state)

    async def load_authorization_code(self, client, authorization_code: str):
        c = self.codes.get(authorization_code)
        if c and c.client_id == client.client_id and c.expires_at > time.time():
            return c
        return None

    def _issue(self, client_id: str, scopes: list[str], family: str) -> OAuthToken:
        now = int(time.time())
        at, rt = secrets.token_urlsafe(48), secrets.token_urlsafe(48)
        _db.execute("INSERT INTO tokens VALUES(?,?,?,?,?,?)", (_h(at), "access", client_id, " ".join(scopes), now + ACCESS_TTL, family))
        _db.execute("INSERT INTO tokens VALUES(?,?,?,?,?,?)", (_h(rt), "refresh", client_id, " ".join(scopes), now + REFRESH_TTL, family))
        _db.execute("DELETE FROM tokens WHERE expires_at < ?", (now,))
        return OAuthToken(access_token=at, token_type="Bearer", expires_in=ACCESS_TTL, refresh_token=rt, scope=" ".join(scopes))

    async def exchange_authorization_code(self, client, authorization_code: AuthorizationCode) -> OAuthToken:
        self.codes.pop(authorization_code.code, None)  # single use
        audit({"evt": "token_issued", "client": client.client_name})
        return self._issue(client.client_id, authorization_code.scopes, uuid.uuid4().hex)

    async def load_refresh_token(self, client, refresh_token: str):
        r = _db.execute(
            "SELECT client_id, scopes, expires_at FROM tokens WHERE hash=? AND kind='refresh'", (_h(refresh_token),)
        ).fetchone()
        if not r or r[0] != client.client_id or r[2] < time.time():
            return None
        return RefreshToken(token=refresh_token, client_id=r[0], scopes=r[1].split(), expires_at=r[2])

    async def exchange_refresh_token(self, client, refresh_token: RefreshToken, scopes: list[str]) -> OAuthToken:
        fam = _db.execute("SELECT family FROM tokens WHERE hash=?", (_h(refresh_token.token),)).fetchone()
        if not fam:
            raise TokenError(error="invalid_grant", error_description="unknown refresh token")
        _db.execute("DELETE FROM tokens WHERE family=?", (fam[0],))  # rotate: old pair dies
        return self._issue(client.client_id, scopes or refresh_token.scopes, fam[0])

    async def load_access_token(self, token: str):
        if LOCKDOWN.exists():
            return None
        r = _db.execute(
            "SELECT client_id, scopes, expires_at FROM tokens WHERE hash=? AND kind='access'", (_h(token),)
        ).fetchone()
        if not r or r[2] < time.time():
            return None
        return AccessToken(token=token, client_id=r[0], scopes=r[1].split(), expires_at=r[2])

    async def revoke_token(self, token) -> None:
        r = _db.execute("SELECT family FROM tokens WHERE hash=?", (_h(token.token),)).fetchone()
        if r:
            _db.execute("DELETE FROM tokens WHERE family=?", (r[0],))


provider = Provider()

mcp = FastMCP(
    "terminal",
    instructions=(
        "Shell access to Yeoun's homelab nodes (see list_nodes). Commands run over SSH as the node's normal "
        "user (sudo may be available). arm has only 2 cores: use it for control/diagnostics, run heavy builds "
        "or compute on other nodes. Use start_job for anything that may exceed ~2 minutes. All calls are audited."
    ),
    host=os.environ.get("TERMMCP_HOST", "0.0.0.0"),
    port=int(os.environ.get("TERMMCP_PORT", "8430")),
    auth_server_provider=provider,
    auth=AuthSettings(
        issuer_url=PUBLIC_URL,
        resource_server_url=f"{PUBLIC_URL}/mcp",
        client_registration_options=ClientRegistrationOptions(enabled=True, valid_scopes=[SCOPE], default_scopes=[SCOPE]),
        revocation_options=RevocationOptions(enabled=True),
        required_scopes=[SCOPE],
    ),
    transport_security=TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[PUBLIC_HOST, "127.0.0.1:*", "localhost:*"],
        allowed_origins=[PUBLIC_URL, "https://claude.ai", "https://claude.com"],
    ),
)

# ----------------------------------------------------------------- login page
_PAGE = """<!doctype html><html lang="ko"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>terminal-mcp 로그인</title><style>
body{{font:16px system-ui;background:#0f1115;color:#e6e6e6;display:grid;place-items:center;min-height:100vh;margin:0}}
form{{background:#181b22;padding:28px;border-radius:12px;width:min(92vw,360px);box-shadow:0 8px 30px #0008}}
h1{{font-size:18px;margin:0 0 6px}}p{{margin:6px 0 14px;color:#9aa;font-size:13px;word-break:break-all}}
input{{width:100%;box-sizing:border-box;padding:11px;margin:6px 0 12px;border-radius:8px;border:1px solid #333;background:#0f1115;color:#fff;font-size:16px}}
button{{width:100%;padding:12px;border:0;border-radius:8px;background:#3b82f6;color:#fff;font-size:16px}}
.err{{color:#f87171;margin-bottom:10px}}b{{color:#fbbf24}}</style></head><body>
<form method="post" autocomplete="off"><h1>🖥️ 서버 터미널 접근 승인</h1>
<p>요청 앱: <b>{client}</b><br>돌아갈 주소: <b>{host}</b><br>승인하면 이 앱이 홈랩 서버에서 명령을 실행할 수 있습니다.</p>
{err}<input type="hidden" name="req" value="{req}">
<input name="password" type="password" placeholder="비밀번호" required autofocus>
<input name="otp" inputmode="numeric" pattern="[0-9 ]*" placeholder="TOTP 6자리" required>
<button>승인</button></form></body></html>"""


def _secure(resp: Response) -> Response:
    resp.headers["Cache-Control"] = "no-store, no-transform"
    resp.headers["X-Frame-Options"] = "DENY"
    resp.headers["Referrer-Policy"] = "no-referrer"
    resp.headers["Content-Security-Policy"] = "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"
    return resp


def _render(rid: str, err: str = "", status: int = 200) -> Response:
    item = provider.pending.get(rid)
    if not item:
        return _secure(PlainTextResponse("요청이 만료되었거나 잘못되었습니다. 앱에서 다시 연결하세요.", status_code=400))
    _, client, params = item
    host = urlparse(str(params.redirect_uri)).netloc
    body = _PAGE.format(
        client=html.escape(client.client_name or client.client_id), host=html.escape(host),
        req=html.escape(rid), err=f'<div class="err">{html.escape(err)}</div>' if err else "",
    )
    return _secure(HTMLResponse(body, status_code=status))


@mcp.custom_route("/login", methods=["GET", "POST"])
async def login(request: Request) -> Response:
    if request.method == "GET":
        return _render(request.query_params.get("req", ""))
    form = await request.form()
    rid = str(form.get("req", ""))
    ip = request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "?")
    if rid not in provider.pending:
        return _render(rid)
    if locked():
        audit({"evt": "login_locked", "ip": ip})
        return _render(rid, "시도 횟수 초과. 15분 후 다시 시도하세요.", 429)
    pw_ok = verify_password(str(form.get("password", "")))
    otp_ok = verify_totp(str(form.get("otp", "")), commit=False)  # evaluate both: no oracle on which failed
    if pw_ok and otp_ok:
        verify_totp(str(form.get("otp", "")), commit=True)  # burn the code only on full success
    if not (pw_ok and otp_ok):
        register_failure()
        audit({"evt": "login_failed", "ip": ip})
        await asyncio.sleep(1.0)
        return _render(rid, "인증 실패", 401)
    url = provider.finish_login(rid)
    if not url:
        return _render(rid)
    audit({"evt": "login_ok", "ip": ip})
    return _secure(RedirectResponse(url, status_code=303))  # type: ignore[return-value]


@mcp.custom_route("/healthz", methods=["GET"])
async def healthz(_: Request) -> Response:
    return PlainTextResponse("ok")


# ----------------------------------------------------------------- ssh plumbing
_sem = asyncio.Semaphore(MAX_PARALLEL)


def _clip(b: bytes) -> str:
    s = b.decode("utf-8", "replace")
    if len(s) <= OUT_HEAD + OUT_TAIL:
        return s
    return s[:OUT_HEAD] + f"\n...[{len(s) - OUT_HEAD - OUT_TAIL} chars truncated]...\n" + s[-OUT_TAIL:]


def _node(name: str) -> dict:
    if name not in NODES:
        raise ValueError(f"unknown node '{name}'. available: {', '.join(NODES)}")
    return NODES[name]


async def _ssh(node: str, remote_cmd: str, stdin: bytes | None = None, timeout: int = 60) -> tuple[int, str, int]:
    if LOCKDOWN.exists():
        return 255, "LOCKDOWN active: terminal-mcp is disabled by the owner.", 0
    n = _node(node)
    args = [
        "ssh", "-i", SSH_KEY, "-p", str(n.get("port", 22)), "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-o", "LogLevel=ERROR",
        "-o", "StrictHostKeyChecking=accept-new", "-o", f"UserKnownHostsFile={KNOWN_HOSTS}",
        "-o", "ConnectTimeout=8", "-o", "ServerAliveInterval=15", f"{n['user']}@{n['host']}", remote_cmd,
    ]
    t0 = time.time()
    async with _sem:
        p = await asyncio.create_subprocess_exec(
            *args, stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT,
        )
        try:
            out, _ = await asyncio.wait_for(p.communicate(stdin), timeout=timeout)
            rc = p.returncode if p.returncode is not None else -1
        except asyncio.TimeoutError:
            p.kill()
            out, _ = await p.communicate()
            rc = 124
            out += f"\n[terminal-mcp] local timeout after {timeout}s".encode()
    return rc, _clip(out), int((time.time() - t0) * 1000)


def _fmt(rc: int, out: str, ms: int) -> str:
    return f"[exit {rc} | {ms} ms]\n{out}"


# ----------------------------------------------------------------- tools
@mcp.tool()
async def list_nodes() -> str:
    """List the nodes this server can reach, with their role notes."""
    return json.dumps({k: {"user": v["user"], "note": v.get("note", "")} for k, v in NODES.items()}, ensure_ascii=False, indent=1)


@mcp.tool()
async def run_command(node: str, command: str, timeout_s: int = 60) -> str:
    """Run a shell command (bash -lc) on a node and wait for it. Output is capped (head+tail).
    timeout_s max 600; use start_job for longer work. stdin is closed (no interactive prompts)."""
    timeout_s = max(1, min(int(timeout_s), 600))
    remote = f"timeout -k 5 {timeout_s} bash -lc {shlex.quote(command)}"
    rc, out, ms = await _ssh(node, remote, timeout=timeout_s + 15)
    audit({"tool": "run_command", "node": node, "cmd": command[:4000], "rc": rc, "ms": ms, "out_bytes": len(out)})
    return _fmt(rc, out, ms)


@mcp.tool()
async def start_job(node: str, command: str) -> str:
    """Start a long-running command detached on the node (survives disconnects/restarts of this server).
    Returns a job id; poll with job_status, stop with job_kill. Logs live in ~/.termmcp/jobs/<id>/ on the node."""
    jid = time.strftime("%Y%m%d-%H%M%S-") + secrets.token_hex(3)
    d = f"$HOME/.termmcp/jobs/{jid}"
    script = (
        f"set -e; d={d}; mkdir -p \"$d\"; cat > \"$d/cmd\"; "
        f"nohup setsid bash -c 'bash -lc \"$(cat \"$1/cmd\")\" > \"$1/log\" 2>&1 < /dev/null; echo $? > \"$1/exit\"' _ \"$d\" "
        f"> /dev/null 2>&1 < /dev/null & echo $! > \"$d/pid\"; echo started"
    )
    rc, out, ms = await _ssh(node, f"bash -c {shlex.quote(script)}", stdin=command.encode(), timeout=30)
    audit({"tool": "start_job", "node": node, "job": jid, "cmd": command[:4000], "rc": rc})
    return _fmt(rc, out, ms) + f"\njob_id={jid}"


@mcp.tool()
async def job_status(node: str, job_id: str, tail_lines: int = 40) -> str:
    """Show whether a job is running/finished (exit code) and the last lines of its log."""
    if not job_id.replace("-", "").isalnum():
        return "invalid job_id"
    tail_lines = max(1, min(int(tail_lines), 500))
    script = (
        f"d=$HOME/.termmcp/jobs/{job_id}; [ -d \"$d\" ] || {{ echo 'no such job'; exit 3; }}; "
        f"if [ -f \"$d/exit\" ]; then echo \"state=finished exit=$(cat $d/exit)\"; "
        f"elif kill -0 $(cat $d/pid) 2>/dev/null; then echo state=running; else echo state=unknown-dead; fi; "
        f"echo '--- cmd'; head -c 500 \"$d/cmd\"; echo; echo '--- log tail'; tail -n {tail_lines} \"$d/log\""
    )
    rc, out, ms = await _ssh(node, f"bash -c {shlex.quote(script)}", timeout=30)
    audit({"tool": "job_status", "node": node, "job": job_id, "rc": rc})
    return _fmt(rc, out, ms)


@mcp.tool()
async def job_kill(node: str, job_id: str) -> str:
    """Kill a running job's whole process group."""
    if not job_id.replace("-", "").isalnum():
        return "invalid job_id"
    script = (
        f"d=$HOME/.termmcp/jobs/{job_id}; pid=$(cat $d/pid 2>/dev/null) || {{ echo 'no such job'; exit 3; }}; "
        f"kill -TERM -- -$pid 2>/dev/null || kill -TERM $pid 2>/dev/null; sleep 2; "
        f"kill -KILL -- -$pid 2>/dev/null; echo killed"
    )
    rc, out, ms = await _ssh(node, f"bash -c {shlex.quote(script)}", timeout=30)
    audit({"tool": "job_kill", "node": node, "job": job_id, "rc": rc})
    return _fmt(rc, out, ms)


@mcp.tool()
async def list_jobs(node: str) -> str:
    """List recent jobs on a node (newest first)."""
    script = (
        "cd $HOME/.termmcp/jobs 2>/dev/null || { echo 'no jobs'; exit 0; }; "
        "for d in $(ls -1t | head -20); do s=running; [ -f $d/exit ] && s=\"exit=$(cat $d/exit)\"; "
        "echo \"$d $s :: $(head -c 80 $d/cmd | tr '\\n' ' ')\"; done"
    )
    rc, out, ms = await _ssh(node, f"bash -c {shlex.quote(script)}", timeout=30)
    return _fmt(rc, out, ms)


@mcp.tool()
async def read_file(node: str, path: str, offset: int = 0, max_bytes: int = 60000) -> str:
    """Read up to max_bytes (<=200000) of a file starting at byte offset. Path may use ~ or $HOME."""
    max_bytes = max(1, min(int(max_bytes), 200000))
    q = path.replace("'", "'\\''")
    script = f"p='{q}'; p=\"${{p/#\\~/$HOME}}\"; [ -r \"$p\" ] || {{ echo \"cannot read $p\"; exit 2; }}; echo \"size=$(stat -c %s \"$p\")\"; tail -c +{int(offset) + 1} \"$p\" | head -c {max_bytes}"
    rc, out, ms = await _ssh(node, f"bash -c {shlex.quote(script)}", timeout=30)
    audit({"tool": "read_file", "node": node, "path": path, "rc": rc})
    return _fmt(rc, out, ms)


@mcp.tool()
async def write_file(node: str, path: str, content: str, append: bool = False, mode: str = "") -> str:
    """Write (or append) text content to a file on a node; creates parent dirs. mode like '600' optional."""
    if mode and not (mode.isdigit() and 3 <= len(mode) <= 4):
        return "invalid mode"
    q = path.replace("'", "'\\''")
    redir = ">>" if append else ">"
    script = (
        f"p='{q}'; p=\"${{p/#\\~/$HOME}}\"; mkdir -p \"$(dirname \"$p\")\"; cat {redir} \"$p\"; "
        + (f"chmod {mode} \"$p\"; " if mode else "") + "echo \"wrote $(stat -c %s \"$p\") bytes to $p\""
    )
    rc, out, ms = await _ssh(node, f"bash -c {shlex.quote(script)}", stdin=content.encode(), timeout=60)
    audit({"tool": "write_file", "node": node, "path": path, "bytes": len(content), "append": append, "rc": rc})
    return _fmt(rc, out, ms)


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
