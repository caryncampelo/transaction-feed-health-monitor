/*
 * End-to-end browser verification for the Transaction Feed Health Monitor.
 *
 * Drives a real Chrome through every demo walkthrough, the duplicate-upload path,
 * the customer response pages, and a 375px mobile viewport. See e2e/README.md.
 *
 * Requires: backend on E2E_API_URL and frontend on E2E_DASHBOARD_URL, started
 * against an EMPTY database. The script refuses to run if submissions exist.
 */
import puppeteer from 'puppeteer-core'
import fs from 'fs'
import path from 'path'
import { fileURLToPath } from 'url'

const HERE = path.dirname(fileURLToPath(import.meta.url))
const FIX = path.resolve(HERE, '../demo-files')
const SHOTS = path.resolve(HERE, 'screenshots')
const DASH = process.env.E2E_DASHBOARD_URL || 'http://localhost:5173'
const API = process.env.E2E_API_URL || 'http://localhost:8000'
const HEADLESS = process.env.HEADLESS !== 'false'

function findChrome() {
  if (process.env.CHROME_PATH) return process.env.CHROME_PATH
  const candidates = {
    darwin: ['/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'],
    linux: ['/usr/bin/google-chrome', '/usr/bin/google-chrome-stable', '/usr/bin/chromium', '/usr/bin/chromium-browser'],
    win32: ['C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe'],
  }[process.platform] || []
  return candidates.find((p) => fs.existsSync(p))
}
const CHROME = findChrome()

const results = []
const consoleErrors = []
const badResponses = []

function check(name, ok, detail = '') {
  results.push({ name, ok: !!ok, detail })
  console.log(`${ok ? 'PASS' : 'FAIL'}  ${name}${ok || !detail ? '' : '\n        -> ' + detail}`)
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms))
const fx = (name) => path.join(FIX, name)
const count = (text, needle) => text.split(needle).length - 1

function watch(page, label) {
  page.on('console', (m) => {
    if (m.type() === 'error') consoleErrors.push(`[${label}] ${m.text()}`)
  })
  page.on('pageerror', (e) => consoleErrors.push(`[${label}] pageerror: ${e.message}`))
  page.on('requestfailed', (r) => consoleErrors.push(`[${label}] requestfailed: ${r.url()} ${r.failure()?.errorText}`))
  page.on('response', (r) => {
    if (r.status() >= 400) badResponses.push({ label, status: r.status(), url: r.url(), method: r.request().method() })
  })
}

async function clickButton(page, text, scope) {
  const handle = await page.evaluateHandle((text, scope) => {
    const root = scope ? document.querySelector(scope) : document
    if (!root) return null
    return [...root.querySelectorAll('button')].find((b) => b.textContent.trim().startsWith(text)) || null
  }, text, scope || null)
  const el = handle.asElement()
  if (!el) throw new Error(`button "${text}" not found in ${scope || 'document'}`)
  await el.click()
}

async function setDate(page, value) {
  await page.evaluate((v) => {
    const el = document.querySelector('input[type=date]')
    Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(el, v)
    el.dispatchEvent(new Event('input', { bubbles: true }))
  }, value)
}

// Upload through the main form. Returns { status, body }.
async function uploadInitial(page, file, date) {
  await setDate(page, date)
  const input = await page.$('input[type=file]')
  await input.uploadFile(fx(file))
  const [resp] = await Promise.all([
    page.waitForResponse((r) => r.url().endsWith('/submissions') && r.request().method() === 'POST'),
    clickButton(page, 'Upload'),
  ])
  const body = await resp.json().catch(() => ({}))
  await sleep(500)
  return { status: resp.status(), body }
}

async function uploadReplacement(page, id, file) {
  const input = await page.$(`#submission-${id} input[type=file]`)
  await input.uploadFile(fx(file))
  const [resp] = await Promise.all([
    page.waitForResponse((r) => r.url().includes(`/submissions/${id}/replacement`)),
    clickButton(page, 'Submit Replacement', `#submission-${id}`),
  ])
  const body = await resp.json()
  await sleep(600)
  return body
}

async function refresh(page) {
  await clickButton(page, 'Refresh')
  await sleep(500)
}

const cardText = (page, id) =>
  page.$eval(`#submission-${id}`, (el) => el.innerText).catch(() => null)
const cardState = (page, id) =>
  page.$eval(`#submission-${id}`, (el) => el.getAttribute('data-state')).catch(() => null)
const bodyText = (page) => page.evaluate(() => document.body.innerText)
const shot = (page, name) => page.screenshot({ path: path.join(SHOTS, name), fullPage: true })

async function activeNotificationId(id) {
  const sub = await (await fetch(`${API}/submissions/${id}`)).json()
  return (sub.notifications.filter((n) => n.is_active && n.notification_type === 'CUSTOMER_COVERAGE_GAP').pop() || {}).id
}

async function customerPage(browser, notificationId, viewport) {
  const p = await browser.newPage()
  watch(p, 'customer')
  await p.setViewport(viewport || { width: 900, height: 900 })
  await p.goto(`${DASH}/respond/${notificationId}`, { waitUntil: 'networkidle0' })
  return p
}

;(async () => {
  if (!CHROME) {
    console.error('Chrome not found. Set CHROME_PATH to a Chrome or Chromium executable.')
    process.exit(2)
  }
  let existing
  try {
    existing = await (await fetch(`${API}/submissions`)).json()
  } catch (e) {
    console.error(`Backend not reachable at ${API}. Start it first (see e2e/README.md).`)
    process.exit(2)
  }
  if (existing.length > 0) {
    console.error(`The database already has ${existing.length} submission(s). Run against an empty database (see e2e/README.md).`)
    process.exit(2)
  }
  fs.mkdirSync(SHOTS, { recursive: true })

  const browser = await puppeteer.launch({ executablePath: CHROME, headless: HEADLESS })
  const page = await browser.newPage()
  watch(page, 'dashboard')
  await page.setViewport({ width: 1100, height: 900 })

  // ── 0. Empty dashboard ────────────────────────────────────────────────────
  await page.goto(DASH, { waitUntil: 'networkidle0' })
  await shot(page, '01-empty.png')
  let txt = await bodyText(page)
  check('empty state is shown', await page.$('[data-testid=empty-state]'))
  check('demo banner is shown', (await page.$eval('[data-testid=demo-banner]', (e) => e.innerText)).includes('not a production authorization model'))
  check('no attention indicator when there are no feeds', !(await page.$('[data-testid=attention-indicator]')))

  // ── W1. Clean file ────────────────────────────────────────────────────────
  const w1 = await uploadInitial(page, 'valid-full-coverage.csv', '2027-05-01')
  check('W1 upload accepted', w1.status === 201, JSON.stringify(w1.body).slice(0, 200))
  const w1id = w1.body.id
  check('W1 card is VALID', (await cardState(page, w1id)) === 'VALID')
  check('W1 card is in the Resolved section',
    await page.$eval('[data-testid=resolved-section]', (s, id) => !!s.querySelector(`#submission-${id}`), w1id))
  check('W1 says "Nothing needs attention"',
    (await page.$eval('[data-testid=attention-indicator]', (e) => e.innerText)).includes('Nothing needs attention'))
  check('status-count row is gone',
    (await page.evaluate(() => [...document.querySelectorAll('span')].filter((s) => /^\d+\s+[A-Z_ ]{4,}$/.test(s.textContent.trim())).length)) === 0)
  await shot(page, '02-valid.png')

  // ── W2. Rejected, then corrected ──────────────────────────────────────────
  const w2a = await uploadInitial(page, 'rejected-invalid-values.csv', '2027-05-02')
  const w2aId = w2a.body.id
  check('W2 rejected upload accepted as a record', w2a.status === 201 && w2a.body.current_state === 'REJECTED')
  check('W2 rejected card sits in Needs attention',
    await page.$eval('[data-testid=attention-section]', (s, id) => !!s.querySelector(`#submission-${id}`), w2aId))
  check('W2 attention indicator reads "1 requiring attention"',
    (await page.$eval('[data-testid=attention-indicator]', (e) => e.innerText)).includes('1 requiring attention'))
  let t = await cardText(page, w2aId)
  check('W2 next-step line explains what to do', t.includes('Upload a corrected file for this feed date'))
  const msgs = [
    "'settlement' value 'purchase' is not valid",
    "'amountnum' value '-500.00' must be greater than zero",
    "'transactionid' 'txn_d001' duplicates row 1",
    "'date' is blank",
  ]
  check('W2 all four validation errors shown, each exactly once (collapsed)',
    msgs.every((m) => count(t, m) === 1), msgs.map((m) => `${count(t, m)}x ${m}`).join(' | '))
  check('W2 no doubled "Row N: Row N:" prefix', !/Row (\d+): Row \1:/.test(t))
  check('W2 errors are grouped by check type',
    ['Invalid dates', 'Invalid amounts', 'Invalid settlement values', 'Duplicate transaction IDs'].every((g) => t.includes(g)))
  await shot(page, '03-rejected-collapsed.png')

  await clickButton(page, 'View detail', `#submission-${w2aId}`)
  await sleep(300)
  t = await cardText(page, w2aId)
  check('W2 errors still appear exactly once with detail open',
    msgs.every((m) => count(t, m) === 1), msgs.map((m) => `${count(t, m)}x`).join(' '))
  check('W2 history uses readable labels', t.includes('Pending → Rejected') && t.includes('File received') && !t.includes('file_upload'))
  await shot(page, '04-rejected-detail.png')
  await clickButton(page, 'Hide detail', `#submission-${w2aId}`)

  const w2b = await uploadInitial(page, 'valid-full-coverage.csv', '2027-05-02')
  const w2bId = w2b.body.id
  check('W2 corrected upload accepted', w2b.status === 201 && w2b.body.current_state === 'VALID')
  check('W2 rejected record is folded away (not its own card)', !(await page.$(`#submission-${w2aId}`)))
  check('W2 exactly one current card for that feed date, VALID', (await cardState(page, w2bId)) === 'VALID')
  t = await cardText(page, w2bId)
  check('W2 current card is labelled "Corrected upload"', t.includes('Corrected upload'))
  check('W2 next-step says it replaced a rejected file', t.includes('replaced an earlier rejected file'))
  check('W2 attention indicator cleared',
    (await page.$eval('[data-testid=attention-indicator]', (e) => e.innerText)).includes('Nothing needs attention'))
  await clickButton(page, 'Show earlier rejected upload for this feed date (1)', `#submission-${w2bId}`)
  await sleep(300)
  t = await cardText(page, w2bId)
  check('W2 earlier rejected upload is viewable for audit, with its errors',
    t.includes('rejected-invalid-values.csv') && msgs.every((m) => count(t, m) === 1))
  await shot(page, '05-corrected-with-audit.png')

  // ── W3. Customer confirms ─────────────────────────────────────────────────
  const w3 = await uploadInitial(page, 'valid-missing-credit.csv', '2027-05-03')
  const w3id = w3.body.id
  check('W3 held card is in Needs attention',
    await page.$eval('[data-testid=attention-section]', (s, id) => !!s.querySelector(`#submission-${id}`), w3id))
  t = await cardText(page, w3id)
  check('W3 next-step explains why and what happens next',
    t.includes('Waiting for the customer') && t.includes('missing credit') && t.includes('released with a warning'))
  check('W3 shows time controls with the active deadline', t.includes('Customer response deadline (2h)') && t.includes('remaining'))
  await shot(page, '06-held.png')

  const n3 = await activeNotificationId(w3id)
  const c3 = await customerPage(browser, n3)
  let ct = await bodyText(c3)
  check('W3 customer page shows gap details and both actions',
    ct.includes('Coverage gap detected') && ct.includes('credit') && ct.includes('Confirm limited coverage') && ct.includes('Request a resend'))
  check('W3 customer page carries the demo-only notice', ct.includes('does not represent a production-ready authorization model'))
  await shot(c3, '07-customer-active.png')
  await c3.screenshot({ path: path.join(SHOTS, 'customer-response.png') })
  await clickButton(c3, 'Confirm limited coverage')
  await sleep(600)
  ct = await bodyText(c3)
  const confirmMsg = 'You confirmed that we should proceed with the available transaction data. Your file has been released for downstream processing.'
  check('W3 confirmation message is the approved wording', ct.includes(confirmMsg))
  check('W3 old wording is gone', !ct.includes('limited coverage was expected'))
  await shot(c3, '08-customer-confirmed.png')
  await c3.reload({ waitUntil: 'networkidle0' })
  ct = await bodyText(c3)
  check('W3 reopened link is read-only (no action buttons)',
    ct.includes(confirmMsg) && !ct.includes('Request a resend') && !ct.includes('Confirm limited coverage'))
  await c3.close()
  await refresh(page)
  check('W3 dashboard card is RELEASED_CONFIRMED in Resolved',
    (await cardState(page, w3id)) === 'RELEASED_CONFIRMED' &&
    (await page.$eval('[data-testid=resolved-section]', (s, id) => !!s.querySelector(`#submission-${id}`), w3id)))

  // ── W4. Resend → bad replacement → good replacement ───────────────────────
  const w4 = await uploadInitial(page, 'valid-missing-credit.csv', '2027-05-04')
  const w4id = w4.body.id
  const c4 = await customerPage(browser, await activeNotificationId(w4id))
  await clickButton(c4, 'Request a resend')
  await sleep(600)
  ct = await bodyText(c4)
  check('W4 customer sees resend acknowledged', ct.includes('Resend requested'))
  await c4.close()
  await refresh(page)
  check('W4 card is AWAITING_REPLACEMENT with an upload form',
    (await cardState(page, w4id)) === 'AWAITING_REPLACEMENT' && !!(await page.$(`#submission-${w4id} input[type=file]`)))
  const w4r = await uploadReplacement(page, w4id, 'rejected-blank-date.csv')
  check('W4 bad replacement leaves the submission awaiting', w4r.current_state === 'AWAITING_REPLACEMENT')
  t = await cardText(page, w4id)
  check('W4 rejected replacement is explained on the card',
    t.includes('Replacement upload (attempt 2) rejected: rejected-blank-date.csv') && t.includes('2 errors'))
  check("W4 each replacement error appears exactly once",
    count(t, "Row 2: 'date' is blank") === 1 && count(t, "Row 4: 'date' is blank") === 1,
    `${count(t, "Row 2: 'date' is blank")} / ${count(t, "Row 4: 'date' is blank")}`)
  await shot(page, '09-replacement-rejected.png')
  await clickButton(page, 'View detail', `#submission-${w4id}`)
  await sleep(300)
  t = await cardText(page, w4id)
  check('W4 with detail open the errors are still shown once, not twice',
    count(t, "Row 2: 'date' is blank") === 1 && count(t, "Row 4: 'date' is blank") === 1,
    `${count(t, "Row 2: 'date' is blank")} / ${count(t, "Row 4: 'date' is blank")}`)
  check('W4 history reads clearly', t.includes('Remains Awaiting Replacement') && t.includes('Replacement rejected'))
  await shot(page, '10-replacement-rejected-detail.png')
  await clickButton(page, 'Hide detail', `#submission-${w4id}`)
  const w4g = await uploadReplacement(page, w4id, 'valid-full-coverage.csv')
  check('W4 good replacement resolves to VALID', w4g.current_state === 'VALID')
  check('W4 card moved to Resolved',
    await page.$eval('[data-testid=resolved-section]', (s, id) => !!s.querySelector(`#submission-${id}`), w4id))

  // ── W5. Resend, still incomplete, escalate, never auto-release ───────────
  const w5 = await uploadInitial(page, 'valid-missing-credit.csv', '2027-05-05')
  const w5id = w5.body.id
  const oldLink = await activeNotificationId(w5id)
  const c5 = await customerPage(browser, oldLink)
  await clickButton(c5, 'Request a resend')
  await sleep(500)
  await c5.close()
  await refresh(page)
  const w5r = await uploadReplacement(page, w5id, 'valid-missing-credit.csv')
  check('W5 incomplete replacement returns to HELD', w5r.current_state === 'HELD_AWAITING_CUSTOMER')
  const newLink = await activeNotificationId(w5id)
  check('W5 a new customer link was issued', newLink && newLink !== oldLink)
  t = await cardText(page, w5id)
  check('W5 card explains it will not be auto-released',
    t.includes('will not be released automatically') && t.includes('escalates internally'))

  await clickButton(page, 'View detail', `#submission-${w5id}`)
  await sleep(300)
  const attemptRows = await page.$$eval(`#submission-${w5id} [data-testid=file-attempt]`, (els) =>
    els.map((e) => ({ type: e.querySelector('[data-testid=attempt-type]').innerText, text: e.innerText })))
  check('W5 both attempts are listed, labelled Initial upload then Replacement upload',
    attemptRows.length === 2 && attemptRows[0].type === 'Initial upload' && attemptRows[1].type === 'Replacement upload',
    JSON.stringify(attemptRows.map((r) => r.type)))
  check('W5 the same file name appears on both attempts',
    attemptRows.length === 2 && attemptRows.every((r) => r.text.includes('valid-missing-credit.csv')))
  await shot(page, '17-attempt-history.png')
  await (await page.$(`#submission-${w5id}`)).screenshot({ path: path.join(SHOTS, 'submission-history.png') })
  await clickButton(page, 'Hide detail', `#submission-${w5id}`)

  const stale = await customerPage(browser, oldLink)
  ct = await bodyText(stale)
  check('W5 old link is read-only and says it is no longer current',
    ct.includes('This link is no longer current') && ct.includes('most recent notification') &&
    !ct.includes('Confirm limited coverage') && !ct.includes('has been resolved'))
  await stale.close()
  const fresh = await customerPage(browser, newLink, { width: 375, height: 812 })
  ct = await bodyText(fresh)
  check('W5 new link is actionable (mobile viewport)', ct.includes('Confirm limited coverage') && ct.includes('Request a resend'))
  check('W5 customer page has no horizontal overflow on mobile',
    await fresh.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1))
  await shot(fresh, '11-customer-mobile.png')
  await fresh.close()

  await clickButton(page, '+2 hr', `#submission-${w5id}`)
  await sleep(700)
  check('W5 +2 hr: still HELD (two-hour mark does not release)', (await cardState(page, w5id)) === 'HELD_AWAITING_CUSTOMER')
  await clickButton(page, '+2 hr', `#submission-${w5id}`)
  await sleep(700)
  check('W5 second +2 hr: ESCALATED', (await cardState(page, w5id)) === 'ESCALATED')
  t = await cardText(page, w5id)
  check('W5 escalated card says manual resolution is needed and file not released',
    t.includes('needs manual resolution') && t.includes('has not been released'))
  check('W5 escalated card has no time controls or upload form',
    !t.includes('Demo: advance time') && !(await page.$(`#submission-${w5id} input[type=file]`)))

  const escPage = await customerPage(browser, newLink)
  ct = await bodyText(escPage)
  check('W5 escalated customer page uses the approved wording',
    ct.includes('This submission has been escalated to our internal team for review. We will follow up if additional information or a corrected file is needed.'))
  check('W5 old "no further action is required" wording is gone', !ct.includes('No further action is required from you'))
  check('W5 escalated customer page is read-only', !ct.includes('Confirm limited coverage') && !ct.includes('Request a resend'))
  await shot(escPage, '18-customer-escalated.png')
  await escPage.close()

  // ── W6. No response → timeout ─────────────────────────────────────────────
  const w6 = await uploadInitial(page, 'valid-missing-debit.csv', '2027-05-06')
  const w6id = w6.body.id
  const w6link = await activeNotificationId(w6id)
  await clickButton(page, '+2 hr', `#submission-${w6id}`)
  await sleep(700)
  check('W6 +2 hr with no response: RELEASED_TIMEOUT', (await cardState(page, w6id)) === 'RELEASED_TIMEOUT')
  const c6 = await customerPage(browser, w6link)
  ct = await bodyText(c6)
  check('W6 customer link is read-only and recommends the next daily upload',
    ct.includes('limited coverage') && ct.includes('next daily upload') && !ct.includes('Confirm limited coverage'))
  await shot(c6, '12-customer-timeout.png')
  await c6.close()

  // ── Ordering and the full list ────────────────────────────────────────────
  await refresh(page)
  const order = await page.$$eval('[data-testid=attention-section] [data-testid=submission-card]', (els) => els.map((e) => e.getAttribute('data-state')))
  check('attention list is ordered most urgent first', order.length === 1 && order[0] === 'ESCALATED', order.join(','))
  check('attention indicator counts only unresolved feeds',
    (await page.$eval('[data-testid=attention-indicator]', (e) => e.innerText)).includes('1 requiring attention'))
  await page.evaluate(() => window.scrollTo(0, 0))
  await shot(page, '13-dashboard-final.png')
  await page.screenshot({ path: path.join(SHOTS, 'dashboard.png') })

  // ── Duplicate initial upload ──────────────────────────────────────────────
  const dup = await uploadInitial(page, 'valid-full-coverage.csv', '2027-05-01')
  check('duplicate upload refused with 409', dup.status === 409)
  txt = await bodyText(page)
  check('duplicate error names the existing feed and the resend path',
    txt.includes('already exists') && txt.includes('resend workflow'))
  await clickButton(page, 'Go to the existing submission')
  await sleep(500)
  check('"Go to the existing submission" highlights that card',
    await page.$eval(`#submission-${w1id}`, (e) => e.className.includes('ring-2')))
  await shot(page, '14-duplicate-error.png')

  // ── Mobile dashboard ──────────────────────────────────────────────────────
  await page.setViewport({ width: 375, height: 812 })
  await page.goto(DASH, { waitUntil: 'networkidle0' })
  check('dashboard has no horizontal overflow on mobile',
    await page.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth + 1),
    await page.evaluate(() => `${document.documentElement.scrollWidth} > ${window.innerWidth}`))
  await shot(page, '15-dashboard-mobile.png')

  // ── Health of the run ─────────────────────────────────────────────────────
  const unexpected = badResponses.filter((r) => !(r.status === 409 && r.method === 'POST' && r.url.endsWith('/submissions')))
  check('no unexpected failed HTTP responses', unexpected.length === 0, JSON.stringify(unexpected))
  const realConsoleErrors = consoleErrors.filter((e) => !e.includes('409 (Conflict)'))
  check('no browser console errors or page errors (excluding the deliberate 409)', realConsoleErrors.length === 0, realConsoleErrors.join('\n        '))

  await browser.close()
  const failed = results.filter((r) => !r.ok)
  console.log(`\n${results.length - failed.length}/${results.length} checks passed`)
  process.exit(failed.length ? 1 : 0)
})().catch((e) => {
  console.error('SCRIPT ERROR:', e)
  process.exit(2)
})
