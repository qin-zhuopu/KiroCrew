#!/usr/bin/env python3
"""[LOCAL DEV] CDP smoke test for one per-user dev container.

    docker/dev-smoke-cdp.py <工号> [--cdp 9241] [--prefix kirocrew-dev]

Drives a real Chrome over CDP (its own new tab, closed at the end) against
https://<prefix>-<id>.gb10.jereh-pe.cn and checks, in order:

  1. sign-in link -> lands on the AI Studio home, no first-run dialog
  2. left nav starts collapsed
  3. IAM sign-in is offered (owner read from the domain)
  4. a plain chat answers -- in Chinese, though it is asked in English
  5. new folder -> ~/workspaces/<name> exists with AI-DLC set up, default agent aidlc
  6. a chat in that folder runs the aidlc agent, its hooks answer, in Chinese
  7. clean-up: the chats it opened, then the folder record, then the directory
     (a chat left pointing at a deleted directory shows "not found" to the user)

Prints one PASS/FAIL line per step and exits non-zero when any step fails.
Needs: docker, the container running, a Chrome with --remote-debugging-port.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import time
import urllib.request

import websocket  # websocket-client


#: Completed assistant turns on screen: each one ends with its credits line.
REPLIES = "((document.querySelector('main')?.innerText||'').match(/credits/g)||[]).length"


def cjk(text: str) -> int:
    """How many CJK ideographs ``text`` holds (the "answered in Chinese" test)."""
    return sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")


def sh(*args: str) -> str:
    return subprocess.run(args, check=True, capture_output=True, text=True, encoding="utf-8").stdout


class Tab:
    def __init__(self, port: int) -> None:
        req = urllib.request.Request(f"http://localhost:{port}/json/new?about:blank", method="PUT")
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        info = json.load(opener.open(req))
        self.ws = websocket.create_connection(info["webSocketDebuggerUrl"], timeout=120)
        self.n = 0
        self.cmd("Network.enable")
        self.cmd("Network.setCacheDisabled", {"cacheDisabled": True})

    def cmd(self, method: str, params: dict | None = None) -> dict:
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == self.n:
                return msg

    def js(self, expr: str):
        r = self.cmd("Runtime.evaluate", {"expression": expr, "awaitPromise": True, "returnByValue": True})
        return r.get("result", {}).get("result", {}).get("value")

    def goto(self, url: str) -> None:
        self.cmd("Page.navigate", {"url": url})

    def wait(self, expr: str, timeout: float) -> bool:
        end = time.time() + timeout
        while time.time() < end:
            try:
                if self.js(expr):
                    return True
            except Exception:
                pass
            time.sleep(2)
        return False

    def send_chat(self, text: str) -> None:
        self.js(
            "(async()=>{const t=document.querySelector('textarea');t.focus();"
            "Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype,'value').set.call(t,%s);"
            "t.dispatchEvent(new Event('input',{bubbles:true}));await new Promise(r=>setTimeout(r,500));"
            "t.dispatchEvent(new KeyboardEvent('keydown',{key:'Enter',code:'Enter',keyCode:13,bubbles:true}));return 1})()"
            % json.dumps(text)
        )

    def close(self) -> None:
        try:
            self.cmd("Page.close")
        except Exception:
            pass


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("id")
    ap.add_argument("--cdp", type=int, default=9241)
    ap.add_argument("--prefix", default="kirocrew-dev")
    ap.add_argument("--container", default="", help="default kirocrew-dev-<id>; prod: kirocrew-prod-<id>")
    a = ap.parse_args()
    name = a.container or f"kirocrew-dev-{a.id}"
    base = f"https://{a.prefix}-{a.id}.gb10.jereh-pe.cn"
    results: list[tuple[str, bool, str]] = []

    def step(label: str, ok: bool, detail: str = "") -> None:
        results.append((label, ok, detail))
        print(f"{'PASS' if ok else 'FAIL'}  {label}  {detail}", flush=True)

    out = sh("docker", "exec", name, "kirocrew", "token", "--ttl", "1h")
    token = next(w for w in out.split() if "token=" in w).split("token=", 1)[1]
    tab = Tab(a.cdp)
    try:
        tab.goto(f"{base}/?token={token}")
        landed = tab.wait("!!document.querySelector('[data-testid=studio-page]')", 150)
        dialog = tab.js("!!document.querySelector('[role=dialog]')")
        topbar = tab.js(
            "(()=>{const h=document.querySelector('header.topbar');if(!h)return 'no header';"
            "const shown=[...h.children].filter(c=>getComputedStyle(c).display!=='none').map(c=>c.getAttribute('data-testid')||c.className.split(' ')[0]);"
            "return shown.join(',')})()"
        )
        step("1 lands on AI Studio, no first-run dialog; top bar shows only the global menu",
             landed and not dialog and topbar == "global-nav", f"{tab.js('location.pathname')} topbar={topbar}")
        step("1b global menu has AI Studio and leads to it",
             bool(tab.js("!!document.querySelector('[data-testid=global-nav-studio][href=\"/studio\"]')")))
        collapsed = tab.js(
            "[...document.querySelectorAll('button[aria-label]')]"
            ".some(b=>/Expand sidebar|展开侧边栏/.test(b.getAttribute('aria-label')))"
        )
        step("2 left nav starts collapsed", bool(collapsed))
        st = tab.js("(async()=>(await (await fetch('/api/auth/oidc/status')).json()).available)()")
        step("3 IAM sign-in offered", st is True)

        def sid() -> str:
            return str(tab.js("new URLSearchParams(location.search).get('sid')||''") or "")

        # A chat of its own, so a reply can only be the answer to this prompt.
        fresh = tab.js(
            "(async()=>(await (await fetch('/api/chat/slots',{method:'POST',"
            "headers:{'Content-Type':'application/json'},body:'{}'})).json()).key)()"
        )
        tab.goto(f"{base}/chat?sid={fresh}")
        tab.wait("!!document.querySelector('textarea')", 60)
        made_chats = [str(fresh or "")]
        # Asked in ENGLISH on purpose: the reply must still be Chinese
        # (~/.kiro/steering/reply-language-zh.md), and must contain PONG.
        prompt = "Reply with the word PONG, then one short sentence about what you can do."
        for _attempt in range(3):  # a fresh page can drop the first Enter while it mounts
            time.sleep(3)
            tab.send_chat(prompt)
            if tab.wait("(document.querySelector('main')?.innerText||'').includes(%s)" % json.dumps(prompt), 15):
                break
        ok = tab.wait(
            REPLIES + " >= 1 && (document.querySelector('main').innerText.split(%s).pop()||'').includes('PONG')"
            % json.dumps(prompt),
            180,
        )
        reply = ((tab.js("document.querySelector('main')?.innerText||''") or "").split(prompt)[-1])
        step("4 plain chat answers, in Chinese", ok and cjk(reply) >= 5, reply.replace("\n", " ")[:80])

        folder = f"smoke-{int(time.time())}"
        # 5a: New project on the Studio page opens the minimal form: a project
        # description (the name is made from it), not the name field.
        tab.goto(f"{base}/")
        tab.wait("!!document.querySelector('[data-testid=studio-new-project]')", 60)
        tab.js("document.querySelector('[data-testid=studio-new-project]').click(),1")
        form_ok = tab.wait("!!document.querySelector('[data-testid=folder-config-description]')", 15)
        tab.js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true})),1")
        step("5a Studio 'New project' opens the folder form", bool(form_ok))
        # Project type: the default switch drives the form's starting choice.
        orig = tab.js("document.querySelector('[data-testid=studio-default-type-switch-app]')?.getAttribute('aria-checked')==='true'?'app':'prototype'")
        tab.js("document.querySelector('[data-testid=studio-default-type-switch-app]').click(),1")
        tab.wait("(async()=>(await (await fetch('/api/config/kirocrew')).json()).dashboard?.default_project_type==='app')()", 20)
        tab.js("document.querySelector('[data-testid=studio-new-project]').click(),1")
        tab.wait("!!document.querySelector('[data-testid=folder-config-project-type-switch-app]')", 15)
        preset = tab.js("document.querySelector('[data-testid=folder-config-project-type-switch-app]').getAttribute('aria-checked')")
        hint = tab.js("document.querySelector('[data-testid=folder-config-project-type-switch-app]').title.length")
        tab.js("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape',bubbles:true})),1")
        tab.js("document.querySelector('[data-testid=studio-default-type-switch-%s]').click(),1" % orig)
        step("5b default project type presets the form; options explain themselves",
             preset == "true" and (hint or 0) >= 40, f"preset={preset} hint_len={hint} restored={orig}")
        created = tab.js(
            "(async()=>{const r=await fetch('/api/chat/folders',{method:'POST',headers:{'Content-Type':'application/json'},"
            "body:JSON.stringify({name:%s,create_workspace_dir:true,project_type:'prototype'})});return [r.status,await r.json()]})()"
            % json.dumps(folder)
        )
        status, body = created if isinstance(created, list) else (0, {})
        listing = subprocess.run(
            ["docker", "exec", name, "sh", "-c", f"ls -a ~/workspaces/{folder}"],
            capture_output=True, text=True, encoding="utf-8",
        ).stdout.split()
        step(
            "5 folder creates ~/workspaces/<name> with AI-DLC, default agent aidlc",
            status == 201 and ".kiro" in listing and "AGENTS.md" in listing and body.get("default_agent") == "aidlc",
            f"status={status} agent={body.get('default_agent')!r}",
        )

        scope = subprocess.run(
            ["docker", "exec", name, "sh", "-c", f"cd ~/workspaces/{folder} && aidlc config flags --show"],
            capture_output=True, text=True, encoding="utf-8",
        ).stdout
        tab.goto(f"{base}/")
        tab.wait("!!document.querySelector('[data-testid=studio-project]')", 60)
        label = tab.js(
            "document.querySelector('[data-testid=studio-project][data-folder-id=%s] [data-testid=studio-project-type]')?.textContent"
            % json.dumps(body.get("id", ""))
        )
        step("5c project type 'prototype' set up in AI-DLC and shown in the list",
             "citizen-prototype [project]" in scope and label in ("原型", "Prototype"), f"label={label!r}")
        fid = body.get("id", "")
        if fid:
            # Open it from the Studio project list: no chat yet -> a new one in it.
            tab.goto(f"{base}/")
            clicked = tab.wait(
                "(()=>{const r=document.querySelector('[data-testid=studio-project][data-folder-id=%s]');"
                "if(!r)return false;r.click();return true})()" % json.dumps(fid),
                60,
            )
            tab.wait(
                "location.pathname.startsWith('/chat') && !!new URLSearchParams(location.search).get('sid')"
                " && !!document.querySelector('textarea')",
                90,
            )
            time.sleep(4)
            made_chats.append(sid())
            before = tab.js(REPLIES) or 0
            tab.send_chat("/aidlc --doctor")
            answered = tab.wait(f"{REPLIES} > {before}", 240)
            text = (tab.js("document.querySelector('main')?.innerText") or "")
            hooks_off = "not running AI-DLC's hooks" in text
            doctor = text.split("/aidlc --doctor")[-1]
            step("6 aidlc agent answers in the folder in Chinese, hooks running",
                 clicked and answered and not hooks_off and cjk(doctor) >= 10
                 and all(cjk(ln) > 0 for ln in doctor.split("\n") if len(ln) > 20 and re.search(r"[A-Za-z]{4,} [A-Za-z]{3,} ", ln)),
                 "hooks-off message seen" if hooks_off else doctor.replace("\n", " ")[:80])
            # Opening the project again goes back to that same (latest) chat.
            first = made_chats[-1]
            tab.goto(f"{base}/")
            tab.wait(
                "(()=>{const r=document.querySelector('[data-testid=studio-project][data-folder-id=%s]');"
                "if(!r)return false;r.click();return true})()" % json.dumps(fid),
                60,
            )
            tab.wait("!!new URLSearchParams(location.search).get('sid')", 30)
            time.sleep(2)
            step("6b reopening the project returns to its latest chat", sid() == first, f"{sid()} vs {first}")
            # Every chat whose project is this smoke directory, not only the ones we
            # think we opened: a chat left pointing at a deleted directory is what
            # the user then sees as "not found" (pitfall 20261023-103000).
            smoke_dir = f"/home/kirocrew/workspaces/{folder}"
            under = tab.js(
                "(async()=>{const d=await (await fetch('/api/chat/slots')).json();const s=Array.isArray(d)?d:(d.slots||[]);"
                "return s.filter(x=>(x.project||'')===%s||(x.project||'').startsWith(%s)||%s.includes(x.key)).map(x=>x.key)})()"
                % (json.dumps(smoke_dir), json.dumps(smoke_dir + "/"), json.dumps([k for k in made_chats if k]))
            ) or []
            gone = [
                tab.js("(async()=>(await fetch('/api/chat/slots/'+%s,{method:'DELETE'})).status)()" % json.dumps(k))
                for k in under
            ]
            tab.js("(async()=>(await fetch('/api/chat/folders/'+%s,{method:'DELETE'})).status)()" % json.dumps(fid))
            subprocess.run(["docker", "exec", name, "rm", "-rf", smoke_dir], check=False)
            subprocess.run(
                ["docker", "exec", name, "python3", "-c",
                 "import json,os,sys;p=os.path.expanduser('~/.kiro/crew/recent_projects.json');"
                 "d=json.load(open(p)) if os.path.exists(p) else [];"
                 "json.dump([x for x in d if x!=sys.argv[1]],open(p,'w'))", smoke_dir],
                check=False,
            )
            step("7 clean-up", bool(gone) and all(g == 200 for g in gone), f"{folder} chats={gone}")
        # No chat may point at a project directory that no longer exists.
        projects = tab.js(
            "(async()=>{const d=await (await fetch('/api/chat/slots')).json();const s=Array.isArray(d)?d:(d.slots||[]);"
            "return s.map(x=>[x.key,x.project||''])})()"
        ) or []
        dangling = []
        for key, proj in projects:
            if proj and subprocess.run(["docker", "exec", name, "test", "-d", proj]).returncode != 0:
                dangling.append(f"{key}:{proj}")
        step("8 no chat points at a missing project directory", not dangling, ", ".join(dangling))
    finally:
        tab.close()
    failed = [r for r in results if not r[1]]
    print(f"\n{len(results) - len(failed)}/{len(results)} passed")
    return 1 if failed else 0


if __name__ == "__main__":
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        os.environ.pop(k, None)
    sys.exit(main())
