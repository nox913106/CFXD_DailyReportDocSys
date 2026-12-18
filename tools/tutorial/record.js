// 錄製兩支教學影片（A：一線人員、B：核准人），1920x1080，用 Chromium 的 CDP screencast 取得畫面，
// 字幕時間對齊事先產生的旁白（narrate.py 產生的 durations.json）。只能在測試主機、用測試帳號與示範資料錄製。
// 用法見 README.md；所有網址與帳號密碼都從環境變數讀取，不寫在程式裡。
const { chromium } = require('playwright');
const fs = require('fs');
const path = require('path');
const env = (k, d) => { const v = process.env[k] || d; if (v === undefined) { console.error(`缺少環境變數 ${k}（見 README.md）`); process.exit(2); } return v; };
const PORTAL = env('TUTORIAL_PORTAL_URL').replace(/\/+$/, '');
const NARR = JSON.parse(fs.readFileSync('durations.json', 'utf8'));
const META = JSON.parse(fs.readFileSync(path.join(__dirname, 'narration.json'), 'utf8'));
const USERS = { first: [env('TUTORIAL_FIRST_USER'), env('TUTORIAL_FIRST_PASS')],
  approver: [env('TUTORIAL_APPROVER_USER'), env('TUTORIAL_APPROVER_PASS')] };
const SHOT = path.resolve(env('TUTORIAL_SCREENSHOT'));
const LABEL = env('TUTORIAL_LABEL', 'Rally_DailyReportSys 教學影片');
const REPORT_DAY = env('TUTORIAL_REPORT_DAY');  // 核准人要審核的日報日期在清單上的寫法，例如 12-18
const RESOLVE = process.env.TUTORIAL_RESOLVE || '';  // 選填：Chromium 的 --host-resolver-rules，例如 MAP *.drs.example.internal 127.0.0.1
const ONLY = (process.argv[2] || 'AB').toUpperCase();
const FONT = '"Noto Sans CJK TC","Noto Sans TC","WenQuanYi Zen Hei",sans-serif';

async function session(browser, key, body) {
  const dir = `rec_${key}`; fs.rmSync(dir, { recursive: true, force: true }); fs.mkdirSync(`${dir}/f`, { recursive: true });
  const c = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1440, height: 810 }, deviceScaleFactor: 4 / 3, locale: 'zh-TW' });
  const p = await c.newPage();
  const cdp = await c.newCDPSession(p);
  const T0 = Date.now(); const t = () => (Date.now() - T0) / 1000;
  const frames = []; let n = 0;
  cdp.on('Page.screencastFrame', ev => {
    const name = `f/${String(++n).padStart(6, '0')}.jpg`;
    fs.writeFileSync(`${dir}/${name}`, Buffer.from(ev.data, 'base64'));
    frames.push([t(), name]);
    cdp.send('Page.screencastFrameAck', { sessionId: ev.sessionId }).catch(() => {});
  });
  const startCast = () => cdp.send('Page.startScreencast', { format: 'jpeg', quality: 92, maxWidth: 1920, maxHeight: 1080, everyNthFrame: 1 }).catch(() => {});
  await startCast();
  p.on('framenavigated', f => { if (f === p.mainFrame()) startCast(); });
  p.on('dialog', async d => { await p.waitForTimeout(400); await d.accept(); });

  const caps = [], skips = [], chapters = [];
  let chap = '', capText = '';
  const draw = async () => {
    await p.evaluate(([chap, cap, FONT]) => {
      let o = document.getElementById('__guide');
      if (!o) {
        o = document.createElement('div'); o.id = '__guide';
        Object.assign(o.style, { position: 'fixed', left: '50%', bottom: '26px', transform: 'translateX(-50%)', zIndex: 2147483647,
          width: 'max-content', maxWidth: '1180px', background: 'rgba(15,23,42,.9)', color: '#fff', borderRadius: '14px', padding: '12px 28px',
          font: `500 23px/1.5 ${FONT}`, boxShadow: '0 8px 30px rgba(0,0,0,.35)', pointerEvents: 'none', textAlign: 'center' });
        document.documentElement.appendChild(o);
      }
      o.textContent = '';
      if (chap) { const k = document.createElement('div'); k.textContent = chap;
        Object.assign(k.style, { color: '#fbbf24', font: `700 15px/1.4 ${FONT}`, marginBottom: '3px', letterSpacing: '.05em' }); o.appendChild(k); }
      const m = document.createElement('div'); m.textContent = cap; o.appendChild(m);
      o.style.display = cap ? 'block' : 'none';
    }, [chap, capText, FONT]).catch(() => {});
  };
  p.on('load', () => { draw(); });
  // say(): show subtitle, log time for the narration clip, wait for the clip (+ extra)
  const say = async (id, extra = 600) => {
    capText = NARR[id].sub; await draw(); caps.push([t(), id]);
    await p.waitForTimeout(NARR[id].dur * 1000 + extra);
  };
  // overlap(): start narration and run actions while it plays; wait for whichever is longer
  const sayWhile = async (id, fn, extra = 500) => {
    capText = NARR[id].sub; await draw(); caps.push([t(), id]); const s = Date.now();
    await fn(); const left = NARR[id].dur * 1000 + extra - (Date.now() - s); if (left > 0) await p.waitForTimeout(left);
  };
  const chapter = async title => { chap = title; capText = ''; chapters.push([t(), title]); await draw(); };
  const ring = async loc => {
    await loc.scrollIntoViewIfNeeded().catch(() => {});
    const bb = await loc.boundingBox(); if (!bb) return;
    await p.mouse.move(bb.x + bb.width / 2, bb.y + bb.height / 2, { steps: 12 });
    await p.evaluate(bb => {
      const r = document.createElement('div');
      Object.assign(r.style, { position: 'fixed', left: (bb.x - 6) + 'px', top: (bb.y - 6) + 'px', width: (bb.width + 12) + 'px',
        height: (bb.height + 12) + 'px', border: '4px solid #f59e0b', borderRadius: '10px', zIndex: 2147483646, pointerEvents: 'none',
        boxShadow: '0 0 0 6px rgba(245,158,11,.25)' });
      document.documentElement.appendChild(r); setTimeout(() => r.remove(), 1100);
    }, bb).catch(() => {});
    await p.waitForTimeout(700);
  };
  const click = async (loc, wait = 900) => { await ring(loc); await loc.click(); await p.waitForLoadState('networkidle').catch(() => {}); await p.waitForTimeout(wait); };
  const type = async (loc, text) => { await ring(loc); await loc.click(); await loc.fill(''); await loc.pressSequentially(text, { delay: 70 }); };
  const scroll = async (dy, steps = 12) => { for (let i = 0; i < steps; i++) { await p.mouse.wheel(0, dy / steps); await p.waitForTimeout(60); } await p.waitForTimeout(400); };
  const skipWhile = async fn => { const s = t(); await fn(); skips.push([s + 0.8, t() - 0.8]); };
  const top = async () => { await p.evaluate(() => window.scrollTo({ top: 0, behavior: 'smooth' })); await p.waitForTimeout(800); };
  const titleCard = async (id) => {
    await p.setContent(`<!doctype html><html><head><style>body{margin:0;height:100vh;display:flex;align-items:center;justify-content:center;
      background:linear-gradient(135deg,#0f766e,#134e4a);font-family:${FONT};color:#fff}</style></head><body>
      <div style="text-align:center"><div style="font-size:22px;opacity:.85;letter-spacing:.08em">${LABEL}</div>
      <div style="font-size:52px;font-weight:700;margin:18px 0 10px">${META[key].title}</div>
      <div style="font-size:18px;opacity:.7">示範畫面使用測試帳號與示範資料</div></div></body></html>`);
    await p.waitForTimeout(600); await say(id, 900);
  };

  await body({ p, say, sayWhile, chapter, click, type, scroll, skipWhile, top, ring, titleCard, t });
  await p.waitForTimeout(800);
  await cdp.send('Page.stopScreencast').catch(() => {});
  fs.writeFileSync(`${dir}/timeline.json`, JSON.stringify({ frames, caps, skips, chapters, end: t() }));
  await c.close();
}

const login = async (h, [u, pw], admin) => {
  const { p, say, sayWhile, click, type } = h;
  await p.goto(PORTAL + '/login'); await p.waitForLoadState('networkidle');
  if (admin) {
    await sayWhile('B01', async () => { await p.waitForTimeout(1200); await click(p.getByRole('link', { name: '管理員登入' }), 600); });
    await sayWhile('B02', async () => { await type(p.locator('input[name=username]'), u); await type(p.locator('input[name=password]'), pw); });
    await click(p.locator('form button[type=submit]').first(), 1000);
  } else {
    await say('A01', 200);
    await sayWhile('A02', async () => { await type(p.locator('input[name=username]'), u); await type(p.locator('input[name=password]'), pw); });
    await click(p.locator('form button[type=submit]').first(), 1000);
  }
};

(async () => {
  const b = await chromium.launch({ args: RESOLVE ? [`--host-resolver-rules=${RESOLVE}`] : [] });

  // ===================================================================== A
  if (ONLY.includes('A')) await session(b, 'A', async h => {
    const { p, say, sayWhile, chapter, click, type, scroll, skipWhile, top, ring, titleCard } = h;
    await titleCard('A00');
    await chapter('1. 登入與選擇專案');
    await login(h, USERS.first, false);
    await sayWhile('A03', async () => { await p.waitForTimeout(3800); await ring(p.locator(':text-is("進入")').first()); });
    await click(p.locator(':text-is("進入")').first(), 1000);

    await chapter('2. 戰情室');
    await say('A04', 300);
    await say('A05', 300);
    await sayWhile('A06', async () => { await scroll(420); });
    const chip = p.locator('button, a, label').filter({ hasText: /^告警\s*\d+$/ }).first();
    await sayWhile('A07', async () => { if (await chip.count()) { await p.waitForTimeout(1200); await click(chip, 600); } });
    await top();

    await chapter('3. 新增日報');
    await click(p.getByRole('link', { name: '日報清單' }).first());
    await say('A08', 300);
    await sayWhile('A09', async () => { await ring(p.locator('input[type=date]').first()); await p.waitForTimeout(1500); await ring(p.locator('input[type=checkbox]').first()); });
    await click(p.getByRole('button', { name: '新增日報' }), 1000);
    await say('A10', 300);
    await sayWhile('A11', async () => { await ring(p.locator('nav.tabs')); });

    await chapter('4. 填寫內容');
    await click(p.locator('nav.tabs a', { hasText: '值班' }));
    await sayWhile('A12', async () => { await type(p.locator('textarea').first(), 'There was no issue record reported today. 今日巡檢正常。'); });
    await sayWhile('A13', async () => { await p.waitForTimeout(1500); await click(p.getByRole('button', { name: '儲存' }).last(), 300); });

    await click(p.locator('nav.tabs a', { hasText: '告警' }));
    await sayWhile('A14', async () => { await p.waitForTimeout(4500); await scroll(380); await ring(p.getByRole('button', { name: '從檢查表帶入異常' })); });
    await sayWhile('A15', async () => { await scroll(200); await ring(p.locator('table tbody tr').first()); });

    await click(p.locator('nav.tabs a', { hasText: '檢查表' }));
    await say('A16', 300);
    await click(p.locator('a', { hasText: '填寫' }).first(), 800);
    await sayWhile('A17', async () => { await p.waitForTimeout(2500); await type(p.locator('textarea[name^="n_"]').first(), '例行檢查正常'); });
    await sayWhile('A18', async () => { await p.waitForTimeout(4200); await click(p.getByRole('button', { name: '儲存本頁' }), 300); });

    await click(p.locator('nav.tabs a', { hasText: '截圖' }));
    await sayWhile('A19', async () => { await p.waitForTimeout(2500); await scroll(560); await ring(p.locator('#sec-1 .drop')); });
    await p.locator('#sec-1 input[type=file]').setInputFiles(SHOT);
    await say('A20', 200);
    await skipWhile(async () => {
      for (let i = 0; i < 60; i++) {
        const pending = await p.evaluate(() => /等待辨識|辨識中/.test(document.querySelector('#sec-1')?.innerText || ''));
        if (!pending && i > 0) break;
        await p.waitForTimeout(1000);
      }
      await p.reload(); await p.waitForLoadState('networkidle');
      await p.locator('#sec-1').scrollIntoViewIfNeeded(); await p.evaluate(() => window.scrollBy(0, -140)); await p.waitForTimeout(400);
    });
    await sayWhile('A21', async () => { await ring(p.locator('#sec-1 .thumbs')); });

    await chapter('5. 送出審核');
    await top();
    await sayWhile('A22', async () => { await p.waitForTimeout(2200); await click(p.getByRole('button', { name: '送出審核' }), 600); });
    await say('A23', 300);
    await sayWhile('A24', async () => { await scroll(520); });
    await sayWhile('A25', async () => { await scroll(1100, 16); });
    await top();
    await sayWhile('A26', async () => { await p.waitForTimeout(3500); await ring(p.getByRole('link', { name: '登出' }).or(p.getByRole('button', { name: '登出' })).first()); });
    await click(p.getByRole('link', { name: '登出' }).or(p.getByRole('button', { name: '登出' })).first(), 1500);
  });

  // ===================================================================== B
  if (ONLY.includes('B')) await session(b, 'B', async h => {
    const { p, say, sayWhile, chapter, click, scroll, skipWhile, top, ring, titleCard } = h;
    await titleCard('B00');
    await chapter('1. 以後台身分登入');
    await login(h, USERS.approver, true);
    await sayWhile('B03', async () => { await p.waitForTimeout(2200); await ring(p.locator(':text-is("進入")').first()); await p.waitForTimeout(1200); await ring(p.locator(':text-is("後台")').first()); });
    await click(p.locator(':text-is("後台")').first(), 900);
    await click(p.getByRole('link', { name: '日報清單' }).first(), 600);
    await say('B04', 300);

    await chapter('2. 審核日報');
    const row = p.locator('tbody tr').filter({ hasText: REPORT_DAY }).first();
    await sayWhile('B05', async () => { await p.waitForTimeout(2600); await ring(row.locator('a').last()); });
    await click(row.locator('a').last(), 1000);
    await sayWhile('B06', async () => { await scroll(500); });
    const form = p.locator('#review-form');
    await form.scrollIntoViewIfNeeded(); await p.waitForTimeout(400);
    await sayWhile('B07', async () => { await p.waitForTimeout(3000); await ring(form.getByRole('button', { name: '退回' })); await p.waitForTimeout(800); await ring(form.getByRole('button', { name: '核准' })); });
    await click(form.getByRole('button', { name: '核准' }), 1200);

    await chapter('3. 結案與正式文件');
    const closeBtn = p.locator('.close-card').getByRole('button', { name: '結案' });
    await closeBtn.scrollIntoViewIfNeeded();
    await sayWhile('B08', async () => { await p.waitForTimeout(3500); await ring(closeBtn); });
    await click(closeBtn, 1000);
    await say('B09', 300);
    await skipWhile(async () => {
      for (let i = 0; i < 40; i++) {
        await p.waitForTimeout(5000); await p.reload(); await p.waitForLoadState('networkidle');
        if (!(await p.getByText('正式 PDF 產生中').count())) break;
      }
      await p.evaluate(() => window.scrollTo({ top: 0 })); await p.waitForTimeout(500);
    });
    await sayWhile('B10', async () => { await p.waitForTimeout(1500); await ring(p.getByRole('link', { name: /下載正式 PDF/ }).first()); });
    await click(p.getByRole('link', { name: '正式文件' }).first(), 800);
    await say('B11', 300);

    await chapter('4. 代理設定');
    await click(p.getByRole('link', { name: '代理設定' }).first(), 800);
    await say('B12', 300);
    await say('B13', 300);

    await chapter('5. 登出');
    const out = p.getByRole('link', { name: '登出' }).or(p.getByRole('button', { name: '登出' })).first();
    await sayWhile('B14', async () => { await p.waitForTimeout(1200); await ring(out); });
    await click(out, 1500);
  });

  await b.close();
})().catch(e => { console.error(e); process.exit(1); });
