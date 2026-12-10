// Phase 7 slice 1 verification in headless Chromium (not Edge). Writes screenshots + checks.json to /out.
const { chromium } = require('/app/frontend/node_modules/playwright');
const BASE = process.env.BASE, INSECURE = process.env.INSECURE, OUT = '/out';
const checks = {};
(async () => {
  const browser = await chromium.launch();
  const external = [];
  const watch = (page) => page.on('request', (r) => { const h = new URL(r.url()).hostname; if (!['localhost', '127.0.0.1'].includes(h) && !r.url().startsWith('data:')) external.push(r.url()) });
  for (const theme of ['dark', 'light']) {
    for (const [w, h] of [[1440, 900], [1280, 720], [768, 1024], [390, 844]]) {
      const ctx = await browser.newContext({ viewport: { width: w, height: h }, colorScheme: theme });
      const page = await ctx.newPage(); watch(page);
      const errors = []; page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
      await page.goto(BASE + '/');
      await page.getByRole('button', { name: 'Run demo' }).waitFor();
      await page.evaluate(() => document.fonts.ready);
      checks[`${theme}-${w}`] = {
        dataTheme: await page.evaluate(() => document.documentElement.dataset.theme),
        overflowPx: await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth),
        consoleErrors: errors.length,
      };
      await page.screenshot({ path: `${OUT}/${theme}-${w}-1-welcome.png`, fullPage: true });
      // Run demo: one click from the welcome screen to the first alert's detail.
      await page.getByRole('button', { name: 'Run demo' }).click();
      const dlg = page.getByRole('dialog');
      await dlg.waitFor({ timeout: 60000 });
      await page.waitForTimeout(600);
      checks[`${theme}-${w}`].runDemoOpenedAlert = await dlg.getByText(/Evidence|Rationale/).first().isVisible();
      await page.screenshot({ path: `${OUT}/${theme}-${w}-2-after-run-demo.png` });
      await page.keyboard.press('Escape');
      await page.waitForTimeout(300);
      checks[`${theme}-${w}`].overflowAfterDemoPx = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      await page.screenshot({ path: `${OUT}/${theme}-${w}-3-overview-after-demo.png`, fullPage: true });
      await ctx.close();
    }
  }
  // Fonts, tabular figures, keyboard path (dark, 1440).
  {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await ctx.newPage(); watch(page);
    const fontReqs = []; page.on('response', (r) => r.url().endsWith('.woff2') && fontReqs.push({ url: new URL(r.url()).pathname, status: r.status(), type: r.headers()['content-type'] }));
    await page.goto(BASE + '/'); await page.getByRole('button', { name: 'Run demo' }).waitFor();
    await page.evaluate(() => document.fonts.ready);
    checks.fonts = await page.evaluate(() => ({
      loaded: [...document.fonts].filter((f) => f.status === 'loaded').map((f) => `${f.family} ${f.weight}`),
      publicSans400: document.fonts.check('400 14px "Public Sans"'),
      publicSans600: document.fonts.check('600 14px "Public Sans"'),
      barlow600: document.fonts.check('600 24px "Barlow Semi Condensed"'),
      bodyFamily: getComputedStyle(document.body).fontFamily,
      headingFamily: getComputedStyle(document.querySelector('h1')).fontFamily,
    }));
    checks.fontResponses = fontReqs;
    checks.tnum = await page.evaluate(() => {
      const m = (txt, tab) => { const s = document.createElement('span'); s.style.cssText = `font: 400 14px "Public Sans"; position:absolute; white-space:pre; font-variant-numeric:${tab ? 'tabular-nums' : 'proportional-nums'}`; s.textContent = txt; document.body.appendChild(s); const w = s.getBoundingClientRect().width; s.remove(); return w };
      return { tabular_1111: m('1111', true), tabular_0000: m('0000', true), proportional_1111: m('1111', false), proportional_0000: m('0000', false) };
    });
    // Keyboard: first Tab is the skip link; Enter moves focus to main; then count Tabs to Run demo.
    await page.keyboard.press('Tab');
    checks.keyboard = { firstTab: await page.evaluate(() => document.activeElement.textContent.trim()) };
    await page.screenshot({ path: `${OUT}/dark-1440-4-skip-link-focused.png` });
    await page.keyboard.press('Enter');
    checks.keyboard.afterEnter = await page.evaluate(() => document.activeElement.id);
    let n = 0, label = '';
    while (n < 30) { await page.keyboard.press('Tab'); n++; label = await page.evaluate(() => document.activeElement.textContent.trim()); if (label === 'Run demo') break }
    checks.keyboard.tabsFromMainToRunDemo = label === 'Run demo' ? n : null;
    await page.screenshot({ path: `${OUT}/dark-1440-5-run-demo-focused.png` });
    await page.keyboard.press('Enter');
    await page.getByRole('dialog').waitFor({ timeout: 60000 });
    checks.keyboard.enterOnRunDemoOpensAlert = true;
    await ctx.close();
  }
  // Font fallback: block every .woff2; the app must still render and work.
  {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    await ctx.route('**/*.woff2', (r) => r.abort());
    const page = await ctx.newPage();
    await page.goto(BASE + '/'); await page.getByRole('button', { name: 'Run demo' }).waitFor();
    await page.evaluate(() => document.fonts.ready);
    checks.fontsBlocked = await page.evaluate(() => ({ publicSans400: document.fonts.check('400 14px "Public Sans"'), loaded: [...document.fonts].filter((f) => f.status === 'loaded').length }));
    await page.screenshot({ path: `${OUT}/dark-1440-6-fonts-blocked.png`, fullPage: true });
    await ctx.close();
  }
  // Plain-http, non-localhost origin (not a secure context): Run demo must work (randomUUID fix).
  if (INSECURE) {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await ctx.newPage();
    const errors = []; page.on('console', (m) => m.type() === 'error' && errors.push(m.text())); page.on('pageerror', (e) => errors.push(String(e)));
    await page.goto(INSECURE + '/'); await page.getByRole('button', { name: 'Run demo' }).waitFor();
    const secure = await page.evaluate(() => window.isSecureContext);
    await page.getByRole('button', { name: 'Run demo' }).click();
    await page.getByRole('dialog').waitFor({ timeout: 60000 });
    checks.insecureOrigin = { origin: INSECURE, isSecureContext: secure, runDemoOpenedAlert: true, errors };
    await page.screenshot({ path: `${OUT}/dark-1440-7-insecure-origin-after-demo.png` });
    await ctx.close();
  }
  checks.externalRequests = [...new Set(external)];
  require('fs').writeFileSync(`${OUT}/checks.json`, JSON.stringify(checks, null, 2));
  await browser.close();
})().catch((e) => { console.error(e); require('fs').writeFileSync(`${OUT}/checks.json`, JSON.stringify({ ...checks, error: String(e) }, null, 2)); process.exit(1) });
