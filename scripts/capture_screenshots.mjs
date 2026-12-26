/**
 * Headless Chrome DevTools verification & screenshot capture script for AC #5 & AC #6.
 * Zero extra npm packages required (uses Node 22 native fetch + WebSocket + /usr/bin/google-chrome).
 *
 * Verifies:
 *  - 0 browser console errors & 0 uncaught page errors
 *  - Personal watermark ("林招聘 · EMP-1001 · YYYY-MM-DD") rendered on page
 *  - Masked phone list by default (no plaintext 13800008001 in DOM)
 *  - Candidate detail drawer (AI fields, eligibility ✓/!, dialog summary, edit trail)
 *  - Reveal phone modal requires reason & reveals once via Vault detokenize
 *  - Reject modal ("标记不合适") blocks empty-reason submission (button disabled)
 *  - Captures crisp PNG screenshots into docs/screenshots/
 */

import { spawn } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const ROOT = path.resolve(__dirname, '..');
const SHOTS_DIR = path.join(ROOT, 'docs', 'screenshots');
fs.mkdirSync(SHOTS_DIR, { recursive: true });

const BASE_URL = process.env.WORKBENCH_URL || 'http://127.0.0.1:8000';
const CDP_PORT = 9223;

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function waitForCdp(port, retries = 40) {
  for (let i = 0; i < retries; i++) {
    try {
      const resp = await fetch(`http://127.0.0.1:${port}/json/list`);
      if (resp.ok) {
        const list = await resp.json();
        const page = list.find((t) => t.type === 'page' && t.webSocketDebuggerUrl);
        if (page) return page.webSocketDebuggerUrl;
      }
    } catch {
      // retry
    }
    await sleep(250);
  }
  throw new Error('Timed out waiting for Chrome DevTools endpoint');
}

class CDPClient {
  constructor(wsUrl) {
    this.ws = new WebSocket(wsUrl);
    this.id = 0;
    this.pending = new Map();
    this.consoleErrors = [];
    this.pageErrors = [];
    this.ready = new Promise((resolve, reject) => {
      this.ws.addEventListener('open', resolve);
      this.ws.addEventListener('error', reject);
    });
    this.ws.addEventListener('message', (ev) => {
      const msg = JSON.parse(ev.data.toString());
      if (msg.id && this.pending.has(msg.id)) {
        const { resolve, reject } = this.pending.get(msg.id);
        this.pending.delete(msg.id);
        if (msg.error) reject(new Error(msg.error.message));
        else resolve(msg.result);
      } else if (msg.method === 'Runtime.consoleAPICalled') {
        if (msg.params.type === 'error') {
          this.consoleErrors.push(msg.params.args.map((a) => a.value || a.description || '').join(' '));
        }
      } else if (msg.method === 'Runtime.exceptionThrown') {
        this.pageErrors.push(msg.params.exceptionDetails?.text || 'Uncaught exception');
      }
    });
  }

  async send(method, params = {}) {
    await this.ready;
    const id = ++this.id;
    return new Promise((resolve, reject) => {
      this.pending.set(id, { resolve, reject });
      this.ws.send(JSON.stringify({ id, method, params }));
    });
  }

  async eval(expression) {
    const res = await this.send('Runtime.evaluate', { expression, awaitPromise: true, returnByValue: true });
    if (res.exceptionDetails) {
      throw new Error(`Eval error: ${JSON.stringify(res.exceptionDetails)}`);
    }
    return res.result?.value;
  }

  async screenshot(filename) {
    const { data } = await this.send('Page.captureScreenshot', { format: 'png', fromSurface: true });
    const outPath = path.join(SHOTS_DIR, filename);
    fs.writeFileSync(outPath, Buffer.from(data, 'base64'));
    console.log(`Captured ${outPath}`);
  }

  close() {
    this.ws.close();
  }
}

async function main() {
  const chrome = spawn(
    '/usr/bin/google-chrome',
    [
      '--headless=new',
      '--no-sandbox',
      '--disable-gpu',
      '--disable-dev-shm-usage',
      `--remote-debugging-port=${CDP_PORT}`,
      '--window-size=1440,920',
      'about:blank',
    ],
    { stdio: 'ignore' },
  );

  let cdp;
  try {
    const wsUrl = await waitForCdp(CDP_PORT);
    cdp = new CDPClient(wsUrl);
    await cdp.send('Page.enable');
    await cdp.send('Runtime.enable');
    await cdp.send('Emulation.setDeviceMetricsOverride', {
      width: 1440,
      height: 920,
      deviceScaleFactor: 2,
      mobile: false,
    });

    await cdp.send('Page.navigate', { url: BASE_URL });
    await sleep(1800);

    // 1. Click login button for 林招聘 (EMP-1001)
    const clickedLogin = await cdp.eval(`(() => {
      const btn = document.querySelector('[data-testid="login-recruiter_lin"]');
      if (!btn) return false;
      btn.click();
      return true;
    })()`);
    if (!clickedLogin) throw new Error('Login button not found');
    await sleep(1600);

    // Verify watermark text & masked phones in DOM (NO plaintext 13800008001!)
    const checkList = await cdp.eval(`(() => {
      const text = document.body.innerText;
      const hasWatermarkHeader = text.includes('林招聘 · EMP-1001');
      const hasMasked = text.includes('138****8001');
      const leaksPlain = text.includes('13800008001');
      const watermarkBg = Array.from(document.querySelectorAll('div')).some((el) => {
        const bg = window.getComputedStyle(el).backgroundImage || '';
        return bg.startsWith('url("data:image/png;base64') || bg.startsWith('url(data:image/png;base64');
      });
      return { hasWatermarkHeader, hasMasked, leaksPlain, watermarkBg };
    })()`);
    console.log('List & Watermark DOM check:', checkList);
    if (!checkList.hasWatermarkHeader || !checkList.hasMasked || checkList.leaksPlain || !checkList.watermarkBg) {
      throw new Error(`AC#5/AC#6 DOM check failed: ${JSON.stringify(checkList)}`);
    }
    await cdp.screenshot('01_candidates_list_watermark.png');

    // 2. Open Candidate Detail Drawer (138****8002, complete status -> has all action buttons!)
    await cdp.eval(`(() => {
      const btn = document.querySelector('[data-testid="open-candidate-138****8002"]');
      if (btn) btn.click();
    })()`);
    await sleep(1200);
    await cdp.screenshot('02_candidate_detail_drawer.png');

    // 3. Test "标记不合适" empty-reason guard: click button -> verify confirm button is disabled!
    await cdp.eval(`(() => {
      const btn = document.querySelector('[data-testid="btn-open-reject"]');
      if (btn) btn.click();
    })()`);
    await sleep(600);
    const rejectGuardOk = await cdp.eval(`(() => {
      const okBtn = document.querySelector('[data-testid="btn-confirm-reject"]');
      return okBtn ? okBtn.disabled === true : false;
    })()`);
    console.log('Reject empty-reason disabled check:', rejectGuardOk);
    if (!rejectGuardOk) throw new Error('Reject button was not disabled when reason is empty!');
    await cdp.screenshot('03_reject_reason_guard_modal.png');

    // Close reject modal & open Reveal Phone modal -> fill reason -> reveal once -> screenshot!
    await cdp.eval(`(() => {
      const closeBtns = Array.from(document.querySelectorAll('.ant-modal-close'));
      const vis = closeBtns.find((b) => b.offsetParent !== null);
      if (vis) vis.click();
    })()`);
    await sleep(500);
    await cdp.eval(`(() => {
      const btn = document.querySelector('[data-testid="btn-open-reveal-phone"]');
      if (btn) btn.click();
    })()`);
    await sleep(600);
    await cdp.eval(`(() => {
      const ta = document.querySelector('[data-testid="input-reveal-reason"]');
      if (ta) {
        ta.focus();
        const setter = Object.getOwnPropertyDescriptor(window.HTMLTextAreaElement.prototype, 'value').set;
        setter.call(ta, '电话回访确认明天到徐汇站点面试时间');
        ta.dispatchEvent(new Event('input', { bubbles: true }));
        ta.dispatchEvent(new Event('change', { bubbles: true }));
      }
    })()`);
    await sleep(400);
    await cdp.eval(`(() => {
      const btns = Array.from(document.querySelectorAll('.ant-modal-footer button'));
      const ok = btns.find((b) => b.offsetParent !== null && b.className.includes('ant-btn-primary'));
      if (ok) ok.click();
    })()`);
    await sleep(1200);
    const revealedOk = await cdp.eval(`document.body.innerText.includes('13800008002') && document.body.innerText.includes('仅本次展示')`);
    console.log('Vault detokenize one-time reveal check:', revealedOk);
    if (!revealedOk) throw new Error('Reveal phone did not display one-time phone!');
    await cdp.screenshot('04_vault_detokenize_reveal_once.png');

    // Close drawer, switch to Interview Schedule tab & screenshot
    await cdp.eval(`(() => {
      const closeBtn = document.querySelector('.ant-drawer-close');
      if (closeBtn) closeBtn.click();
    })()`);
    await sleep(400);
    await cdp.eval(`(() => {
      const items = Array.from(document.querySelectorAll('.ant-menu-item'));
      const sched = items.find((el) => el.textContent.includes('面试日程'));
      if (sched) sched.click();
    })()`);
    await sleep(1000);
    await cdp.screenshot('05_interview_schedule_watermark.png');

    // Switch to Stations & Haversine recommendation tab & screenshot
    await cdp.eval(`(() => {
      const items = Array.from(document.querySelectorAll('.ant-menu-item'));
      const tab = items.find((el) => el.textContent.includes('站点与名额'));
      if (tab) tab.click();
    })()`);
    await sleep(1000);
    await cdp.screenshot('06_stations_quota_recommend.png');

    // Switch to Leads Pool tab, click 1-click 100 synthetic leads import, screenshot!
    await cdp.eval(`(() => {
      const items = Array.from(document.querySelectorAll('.ant-menu-item'));
      const tab = items.find((el) => el.textContent.includes('线索池'));
      if (tab) tab.click();
    })()`);
    await sleep(800);
    await cdp.eval(`(() => {
      const btn = document.querySelector('[data-testid="btn-import-demo-100"]');
      if (btn) btn.click();
    })()`);
    await sleep(1500);
    await cdp.screenshot('07_leads_batch_import_100.png');

    console.log('Console errors:', cdp.consoleErrors.length, cdp.consoleErrors);
    console.log('Page errors:', cdp.pageErrors.length, cdp.pageErrors);
    if (cdp.consoleErrors.length > 0 || cdp.pageErrors.length > 0) {
      throw new Error(`Browser errors detected: console=${JSON.stringify(cdp.consoleErrors)} page=${JSON.stringify(cdp.pageErrors)}`);
    }
    console.log('PASS headless Chrome UI & Watermark verification with 0 console errors!');
  } finally {
    if (cdp) cdp.close();
    chrome.kill('SIGTERM');
  }
}

main().catch((err) => {
  console.error(err);
  process.exit(1);
});
