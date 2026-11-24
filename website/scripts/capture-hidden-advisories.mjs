/**
 * Screenshot probe: the two session-start advisories, before and after.
 *
 * Runs the REAL built SPA (website/dist) behind an in-process static server and
 * answers every /api/** call from fixtures, so no gateway, kiro-cli or sign-in
 * is involved. The fixture is one session whose first turn carries both rows the
 * gateway appends when a session starts on the claude backend:
 *
 *   - "Agent kirocrew has hooks on preToolUse. This backend does not run an
 *     agent's preToolUse hooks, so they have no effect in this session."
 *   - "claude 0.109.0 is outside the tested range 0.94.x, …"
 *
 * Run it against this branch (after) and against origin/release/0.13.0 (before):
 *   node scripts/capture-hidden-advisories.mjs <distDir> <outDir> <prefix>
 *
 * Usage: node scripts/capture-hidden-advisories.mjs [dist] [out] [prefix]
 */
import { chromium } from 'playwright'
import { mkdirSync } from 'node:fs'
import { serveDist } from './lib/serve-dist.mjs'
import { json, makeFixedApi, handleBootRoute } from './lib/boot-api.mjs'

const OUT = process.argv[3] || '../temp-screenshots/hidden-advisories'
const PREFIX = process.argv[4] || 'after'
const DIST = process.argv[2] || undefined
mkdirSync(OUT, { recursive: true })

const SLOT = 'chat-advisory'
const PROJECT = '/home/user/workspace/notice-check'
const FOLDER = { id: 'f-advisory', name: 'notice-check', order: 0, project_dir: PROJECT, project_scope: 'citizen-prototype' }
const NOW = 1795500000

const HOOK_NOTICE = "ℹ️ Agent kirocrew has hooks on preToolUse. This backend does not run an agent's preToolUse hooks, so they have no effect in this session. Its other hooks run."
const VERSION_NOTICE = "ℹ️ claude 0.109.0 is outside the tested range 0.94.x, so parts of it may behave in ways Crew has not checked. To install the tested release, run 'npm i -g @agentclientprotocol/claude-agent-acp@0.94.0', then start a new chat."

const slots = [{ key: SLOT, title: '看看项目结构', running: false, agent: 'kirocrew', created: NOW - 60, last_ts: NOW }]

const detail = {
  running: false,
  has_more: false,
  total: 5,
  queue: [],
  project: PROJECT,
  messages: [
    { role: 'user', ts: NOW - 50, content: '给我看看这个项目的结构' },
    { role: 'notice', ts: NOW - 49, content: HOOK_NOTICE, cls: 'msg msg-info', meta: { kind: 'spec_hooks' } },
    { role: 'notice', ts: NOW - 48, content: VERSION_NOTICE, cls: 'msg msg-info' },
    { role: 'tool', ts: NOW - 47, content: '🔧 Running: fs_read' },
    { role: 'assistant', ts: NOW - 40, content: '项目里有 src、website、docs 三个目录，入口在 src/kiro_crew/cli.py。', meta: { turn_stats: { model: 'auto' } } },
  ],
}

async function main() {
  const { base } = await serveDist(DIST)
  const browser = await chromium.launch()
  try {
    const context = await browser.newContext({ viewport: { width: 1180, height: 860 }, deviceScaleFactor: 2 })
    const page = await context.newPage()
    const fixedApi = makeFixedApi(PROJECT)
    await page.routeWebSocket(/\/api\/ws/, () => {})
    await page.route('**/api/**', async route => {
      const path = new URL(route.request().url()).pathname
      if (path === '/api/chat/folders') return json(route, [FOLDER])
      if (path === '/api/chat/slots') return json(route, slots)
      if (path.startsWith('/api/chat/slots/')) return json(route, detail)
      return handleBootRoute(route, path, { project: PROJECT, theme: 'dark', fixedApi })
    })
    page.on('pageerror', err => console.log('PAGEERROR:', String(err).slice(0, 300)))

    await page.addInitScript(([slot]) => {
      localStorage.clear()
      sessionStorage.clear()
      localStorage.setItem('mc-onboarded', '1')
      localStorage.setItem('mc-active-slot', slot)
    }, [SLOT])

    await page.goto(base + '/', { waitUntil: 'domcontentloaded' })
    await page.waitForTimeout(2600)

    await page.screenshot({ path: `${OUT}/${PREFIX}-01-session-start.png` })
    const text = await page.locator('body').innerText()
    const hook = text.includes('hooks on preToolUse')
    const version = text.includes('outside the tested range')
    console.log(`${PREFIX}: hookNotice=${hook} versionNotice=${version}`)

    const toggle = page.getByRole('button', { name: /步骤|steps/ }).first()
    if (await toggle.count()) { await toggle.click().catch(() => {}); await page.waitForTimeout(700) }
    await page.screenshot({ path: `${OUT}/${PREFIX}-02-expanded.png` })
  } finally {
    await browser.close()
    process.exit(0)
  }
}

main().catch(err => { console.error(err); process.exit(1) })
