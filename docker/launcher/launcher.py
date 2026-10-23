#!/usr/bin/env python3
"""[LOCAL] aicoding.gb10 entry: IAM sign-in, then send the person to their own
production Kiro Crew container, creating it first when it does not exist.

    python docker/launcher/launcher.py        (host process; env below)

Every IAM 工号 may get one container (`docker/prod-user-container.sh <工号>
<image>`): https://aicoding-<工号>.gb10.jereh-pe.cn/. While it is being created
the page shows a log that gains a line at least every 5 seconds.

Security: this process can drive docker, so everything except /healthz needs a
verified IAM session, and the container name / domain come ONLY from the
verified token's `sub` (digits), never from a request parameter. One creation per
工号 at a time.

Env: LAUNCHER_BIND (10.244.2.1), LAUNCHER_PORT (5490), LAUNCHER_ORIGIN
(https://aicoding.gb10.jereh-pe.cn), LAUNCHER_IMAGE (harbor.jereh.cn/base/kirocrew:v0.9.0),
KIROCREW_OIDC_ISSUER / KIROCREW_OIDC_CLIENT_ID / KIROCREW_OIDC_SCOPE (IAM).
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import html
import json
import os
import re
import secrets
import ssl
import sys
import tempfile
import time
import urllib.parse
import urllib.request
from pathlib import Path

from aiohttp import web

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "src"))
from kiro_crew.dashboard.handlers.auth_oidc import (  # noqa: E402
    _FRAGMENT_PAGE,
    settings_from_env,
    verify_id_token,
)

ORIGIN = os.environ.get("LAUNCHER_ORIGIN", "https://aicoding.gb10.jereh-pe.cn").rstrip("/")
IMAGE = os.environ.get("LAUNCHER_IMAGE", "harbor.jereh.cn/base/kirocrew:v0.9.4")
SCRIPT = REPO / "docker" / "prod-user-container.sh"
SECRET = secrets.token_bytes(32)  # sessions end when the launcher restarts
SESSION = "aicoding_sid"
STATE = "aicoding_state"
HEARTBEAT_S = 5
READY_TIMEOUT_S = 600
ID_RE = re.compile(r"^[0-9]{1,16}$")


def user_url(uid: str) -> str:
    return f"https://aicoding-{uid}.gb10.jereh-pe.cn/"


def container(uid: str) -> str:
    return f"kirocrew-prod-{uid}"


# ── signed session cookie (the verified 工号 only) ─────────────────────
def sign(uid: str) -> str:
    body = base64.urlsafe_b64encode(json.dumps({"sub": uid, "iat": int(time.time())}).encode()).decode()
    mac = hmac.new(SECRET, body.encode(), hashlib.sha256).hexdigest()
    return f"{body}.{mac}"


def session_user(request: web.Request) -> str:
    raw = request.cookies.get(SESSION, "")
    body, _, mac = raw.partition(".")
    if not body or not hmac.compare_digest(mac, hmac.new(SECRET, body.encode(), hashlib.sha256).hexdigest()):
        return ""
    try:
        data = json.loads(base64.urlsafe_b64decode(body))
    except ValueError:
        return ""
    uid = str(data.get("sub", ""))
    return uid if ID_RE.match(uid) and time.time() - data.get("iat", 0) < 12 * 3600 else ""


# ── container creation jobs, one per 工号 ────────────────────────────
class Job:
    def __init__(self, uid: str) -> None:
        self.uid = uid
        self.lines: list[str] = []
        self.done = False
        self.ok = False
        self.started = time.time()

    def log(self, msg: str) -> None:
        self.lines.append(f"[{time.strftime('%H:%M:%S')}] +{int(time.time() - self.started)}s {msg}")


JOBS: dict[str, Job] = {}
TOKENS: dict[str, str] = {}  # uid -> the id token from this sign-in, for the job only


async def sh(*args: str) -> tuple[int, str]:
    p = await asyncio.create_subprocess_exec(
        *args, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT
    )
    out, _ = await p.communicate()
    return p.returncode or 0, out.decode("utf-8", "replace").strip()


def healthy(uid: str) -> bool:
    url = user_url(uid) + "api/health"
    try:
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(urllib.request.Request(url), timeout=5) as r:
            return r.status == 200
    except Exception:
        return False


async def refresh_token(uid: str, token: str) -> bool:
    """Write the token into a running container: ~/.kiro/crew/iam_id_token (0600)
    and jc env IAM_ID_TOKEN. Passed on stdin, so it never shows in argv here."""
    p = await asyncio.create_subprocess_exec(
        "docker", "exec", "-i", container(uid), "sh", "-c",
        'umask 077; cat > ~/.kiro/crew/iam_id_token && chmod 600 ~/.kiro/crew/iam_id_token'
        ' && { ! command -v jc >/dev/null || jc env set IAM_ID_TOKEN "$(cat ~/.kiro/crew/iam_id_token)" >/dev/null; }',
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL,
    )
    await p.communicate(token.encode())
    return p.returncode == 0


async def state_of(uid: str) -> str:
    rc, out = await sh("docker", "inspect", "-f", "{{.State.Status}}", container(uid))
    return out if rc == 0 else "absent"


async def heartbeat(job: Job, what: str, stop: asyncio.Event) -> None:
    t0 = time.time()
    while not stop.is_set():
        try:
            await asyncio.wait_for(stop.wait(), HEARTBEAT_S)
        except asyncio.TimeoutError:
            job.log(f"{what}，已等 {int(time.time() - t0)} 秒")


async def run_job(job: Job) -> None:
    uid = job.uid
    try:
        st = await state_of(uid)
        if st == "absent":
            job.log(f"没有找到你的容器，开始新建 {container(uid)}（镜像 {IMAGE}）")
            fd, token_file = tempfile.mkstemp(prefix="aicoding-tok-")
            with os.fdopen(fd, "w") as fh:
                fh.write(TOKENS.pop(uid, ""))
            os.chmod(token_file, 0o600)
            env = {**os.environ, "KIROCREW_IAM_ID_TOKEN_FILE": token_file}
            for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
                env.pop(k, None)
            proc = await asyncio.create_subprocess_exec(
                "sh", str(SCRIPT), uid, IMAGE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT, env=env, cwd=str(REPO),
            )
            stop = asyncio.Event()
            hb = asyncio.create_task(heartbeat(job, "正在创建容器", stop))
            assert proc.stdout is not None
            async for line in proc.stdout:
                text = line.decode("utf-8", "replace").strip()
                if text:
                    job.log(text)
            rc = await proc.wait()
            stop.set()
            await hb
            os.unlink(token_file)
            if rc != 0:
                job.log(f"创建失败（退出码 {rc}）")
                return
        elif st != "running":
            job.log(f"你的容器处于 {st} 状态，正在启动")
            rc, out = await sh("docker", "start", container(uid))
            job.log(out or f"docker start 退出码 {rc}")
        else:
            job.log("你的容器已在运行")
        job.log("等待程序就绪")
        t0 = time.time()
        while time.time() - t0 < READY_TIMEOUT_S:
            if await asyncio.to_thread(healthy, uid):
                job.log("就绪，正在跳转")
                job.ok = True
                return
            job.log(f"还没就绪，已等 {int(time.time() - t0)} 秒")
            await asyncio.sleep(HEARTBEAT_S)
        job.log("等了 10 分钟仍未就绪，请联系管理员")
    except Exception as exc:  # report, never crash the launcher
        job.log(f"出错：{type(exc).__name__}: {exc}")
    finally:
        job.done = True
        TOKENS.pop(uid, None)


# ── pages ─────────────────────────────────────────────────────────────
PROGRESS_PAGE = """<!DOCTYPE html><html lang="zh-CN"><head><meta charset="UTF-8">
<title>正在准备你的 AI Coding 环境</title><meta name="viewport" content="width=device-width,initial-scale=1">
<style>body{font-family:system-ui,sans-serif;max-width:760px;margin:40px auto;padding:0 16px;color:#1e293b}
pre{background:#0f172a;color:#e2e8f0;padding:16px;border-radius:8px;white-space:pre-wrap;min-height:200px;font-size:13px}
.s{color:#64748b;font-size:13px}</style></head><body>
<h1 style="font-size:20px">正在准备你的 AI Coding 环境（工号 __UID__）</h1>
<p class="s" id="st">进行中…（页面每 2 秒刷新进展）</p><pre id="log"></pre>
<script>
async function tick(){
  try{const r=await fetch('/status',{cache:'no-store'});const d=await r.json();
    document.getElementById('log').textContent=d.lines.join('\\n');
    document.getElementById('st').textContent=d.done?(d.ok?'完成，正在跳转…':'没有成功，可刷新页面重试'):'进行中…（页面每 2 秒刷新进展）';
    if(d.done&&d.ok){location.replace(d.url);return}
    if(d.done)return;
  }catch(e){}
  setTimeout(tick,2000)}
tick();
</script></body></html>"""


async def index(request: web.Request) -> web.StreamResponse:
    uid = session_user(request)
    if not uid:
        return await begin_login(request)
    job = JOBS.get(uid)
    if (job is None or job.done) and await state_of(uid) == "running" and await asyncio.to_thread(healthy, uid):
        raise web.HTTPFound(user_url(uid))
    if job is None or job.done:
        job = JOBS[uid] = Job(uid)
        job.log("已通过 IAM 登录")
        asyncio.get_running_loop().create_task(run_job(job))
    return web.Response(text=PROGRESS_PAGE.replace("__UID__", html.escape(uid)), content_type="text/html",
                        headers={"Cache-Control": "no-store"})


async def status(request: web.Request) -> web.Response:
    uid = session_user(request)
    if not uid:
        return web.json_response({"error": "sign in"}, status=401)
    job = JOBS.get(uid)
    if job is None:
        return web.json_response({"lines": [], "done": True, "ok": False, "url": user_url(uid)})
    return web.json_response({"lines": job.lines, "done": job.done, "ok": job.ok, "url": user_url(uid)})


async def begin_login(request: web.Request) -> web.StreamResponse:
    s = settings_from_env()
    if not s.enabled:
        return web.Response(text="IAM is not configured", status=503)
    state = secrets.token_urlsafe(24)
    redirect_uri = f"{ORIGIN}/callback?launcher_state={urllib.parse.quote(state)}"
    url = (f"{s.authorize_endpoint}?response_type=token&client_id={urllib.parse.quote(s.client_id)}"
           f"&redirect_uri={urllib.parse.quote(redirect_uri, safe='')}&scope={urllib.parse.quote(s.scope)}")
    resp = web.HTTPFound(url)
    resp.set_cookie(STATE, state, max_age=600, httponly=True, secure=True, samesite="Lax", path="/callback")
    raise resp


async def callback(request: web.Request) -> web.StreamResponse:
    token = request.query.get("id_token", "")
    if not token:
        return web.Response(text=_FRAGMENT_PAGE.replace("/api/auth/oidc/login", "/"), content_type="text/html",
                            headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"})
    state = request.query.get("launcher_state", "")
    if not state or not hmac.compare_digest(state, request.cookies.get(STATE, "") or "-"):
        return web.Response(text="登录状态不匹配，请重新打开首页", status=403)
    try:
        uid = await asyncio.to_thread(verify_id_token, token, settings_from_env())
    except Exception as exc:
        return web.Response(text=f"IAM 凭证核对失败：{html.escape(str(exc))}", status=403)
    if not ID_RE.match(uid):
        return web.Response(text="IAM 返回的工号格式不对", status=403)
    TOKENS[uid] = token
    if await state_of(uid) == "running":
        # An existing container gets this sign-in's token too (file + jc env);
        # a new one gets it from the creation job.
        await refresh_token(uid, token)
    resp = web.HTTPFound("/")
    resp.set_cookie(SESSION, sign(uid), max_age=12 * 3600, httponly=True, secure=True, samesite="Lax", path="/")
    resp.del_cookie(STATE, path="/callback")
    resp.headers["Referrer-Policy"] = "no-referrer"
    raise resp


async def healthz(_request: web.Request) -> web.Response:
    return web.Response(text="ok")


def main() -> None:
    app = web.Application()
    app.router.add_get("/", index)
    app.router.add_get("/status", status)
    app.router.add_get("/callback", callback)
    app.router.add_get("/healthz", healthz)
    web.run_app(app, host=os.environ.get("LAUNCHER_BIND", "10.244.2.1"),
                port=int(os.environ.get("LAUNCHER_PORT", "5490")), print=None)


if __name__ == "__main__":
    del ssl
    main()
