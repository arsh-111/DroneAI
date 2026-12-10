// Phase 7 final verification in headless Chromium (not Edge). Screenshots, overflow, axe (WCAG 2.1 A/AA),
// keyboard path, blocked fonts, non-secure origin. Writes /out/checks.json and /out/axe.json.
const { chromium } = require('/app/frontend/node_modules/playwright');
const { default: AxeBuilder } = require('/app/frontend/node_modules/@axe-core/playwright');
const BASE = process.env.BASE, INSECURE = process.env.INSECURE, OUT = '/out';
const checks = { views: {} }, axe = [];
const TAGS = ['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa'];
(async () => {
  const browser = await chromium.launch();
  const external = [];
  const watch = (page) => page.on('request', (r) => { const h = new URL(r.url()).hostname; if (!['localhost', '127.0.0.1'].includes(h) && !r.url().startsWith('data:')) external.push(r.url()) });
  const scan = async (page, label) => {
    const r = await new AxeBuilder({ page }).withTags(TAGS).analyze();
    axe.push({ label, violations: r.violations.map((v) => ({ id: v.id, impact: v.impact, nodes: v.nodes.length, targets: v.nodes.slice(0, 5).map((n) => n.target.join(' ')) })), passes: r.passes.length, incomplete: r.incomplete.length });
  };
  const overflow = (page) => page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  for (const theme of ['dark', 'light']) {
    for (const [w, h] of [[1440, 900], [1280, 720], [768, 1024], [390, 844]]) {
      const key = `${theme}-${w}`, v = (checks.views[key] = { overflow: {} });
      const ctx = await browser.newContext({ viewport: { width: w, height: h }, colorScheme: theme });
      const page = await ctx.newPage(); watch(page);
      const errors = []; page.on('console', (m) => m.type() === 'error' && errors.push(m.text())); page.on('pageerror', (e) => errors.push(String(e)));
      await page.goto(BASE + '/'); await page.getByRole('button', { name: 'Run demo' }).waitFor();
      await page.evaluate(() => document.fonts.ready);
      await page.waitForTimeout(400); // let the 240 ms entrance finish before the screenshot
      v.overflow.welcome = await overflow(page);
      await page.screenshot({ path: `${OUT}/${key}-1-welcome.png`, fullPage: true });
      if (w === 1440 || w === 390) await scan(page, `${key} welcome`);
      await page.getByRole('button', { name: 'Run demo' }).click();
      const wide = w >= 1280;
      const where = wide ? page.getByRole('region', { name: 'Alert detail' }) : page.getByRole('dialog');
      await where.getByText(/Based on \d+ evidence frame/).waitFor({ timeout: 60000 });
      await page.waitForTimeout(500);
      v.alertShownIn = wide ? 'inline panel' : 'sheet';
      await page.screenshot({ path: `${OUT}/${key}-2-after-run-demo.png` });
      if (w === 1440 || w === 390) await scan(page, `${key} alert detail (${v.alertShownIn})`);
      if (!wide) { await page.keyboard.press('Escape'); await page.waitForTimeout(300) }
      v.overflow.overview = await overflow(page);
      await page.screenshot({ path: `${OUT}/${key}-3-overview.png`, fullPage: true });
      if (w === 1440 || w === 390) {
        const m = new URL(page.url()).searchParams.get('m');
        for (const view of ['incidents', 'frames', 'analyst']) {
          await page.goto(`${BASE}/${view}?m=${m}`);
          await page.getByRole('main').waitFor();
          await page.waitForTimeout(1200);
          if (view === 'analyst') {
            const q = page.getByRole('button', { name: /^Why was the/ }).first();
            await q.waitFor(); await q.click();
            await page.getByText(/Answered in/).first().waitFor({ timeout: 30000 });
          }
          v.overflow[view] = await overflow(page);
          await page.screenshot({ path: `${OUT}/${key}-4-${view}.png`, fullPage: true });
          await scan(page, `${key} ${view}`);
        }
      }
      v.consoleErrors = errors;
      await ctx.close();
    }
  }
  // Truck visits path (D2) to Search, 1440 dark.
  {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await ctx.newPage(); watch(page);
    await page.goto(BASE + '/'); await page.getByRole('button', { name: 'Truck visits (D2)' }).click();
    await page.getByText('Object: Truck').waitFor({ timeout: 60000 }); await page.waitForTimeout(800);
    checks.truckVisits = { url: new URL(page.url()).pathname, matching: await page.locator('text=/\\d+ frames/').first().textContent() };
    await page.screenshot({ path: `${OUT}/dark-1440-5-truck-visits-search.png`, fullPage: true });
    await ctx.close();
  }
  // Keyboard path, fonts, tabular figures (dark 1440).
  {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await ctx.newPage();
    const fontTypes = []; page.on('response', (r) => r.url().endsWith('.woff2') && fontTypes.push(r.headers()['content-type']));
    await page.goto(BASE + '/'); await page.getByRole('button', { name: 'Run demo' }).waitFor(); await page.evaluate(() => document.fonts.ready);
    checks.fonts = await page.evaluate(() => ({ publicSans400: document.fonts.check('400 14px "Public Sans"'), publicSans600: document.fonts.check('600 14px "Public Sans"'), barlow600: document.fonts.check('600 24px "Barlow Semi Condensed"') }));
    checks.fontContentTypes = fontTypes;
    checks.tnum = await page.evaluate(() => { const m = (t, tab) => { const s = document.createElement('span'); s.style.cssText = `font:400 14px "Public Sans";position:absolute;white-space:pre;font-variant-numeric:${tab ? 'tabular-nums' : 'proportional-nums'}`; s.textContent = t; document.body.appendChild(s); const w = s.getBoundingClientRect().width; s.remove(); return w }; return { tab1111: m('1111', 1), tab0000: m('0000', 1), prop1111: m('1111', 0), prop0000: m('0000', 0) } });
    await page.keyboard.press('Tab');
    checks.keyboard = { firstTab: await page.evaluate(() => document.activeElement.textContent.trim()) };
    await page.keyboard.press('Enter');
    checks.keyboard.afterEnter = await page.evaluate(() => document.activeElement.id);
    let n = 0, label = '';
    while (n < 40) { await page.keyboard.press('Tab'); n++; label = await page.evaluate(() => document.activeElement.textContent.trim()); if (label === 'Run demo') break }
    checks.keyboard.tabsFromMainToRunDemo = label === 'Run demo' ? n : null;
    await page.screenshot({ path: `${OUT}/dark-1440-6-run-demo-focused.png` });
    await page.keyboard.press('Enter');
    await page.getByRole('region', { name: 'Alert detail' }).getByText(/Based on/).waitFor({ timeout: 60000 });
    checks.keyboard.enterOnRunDemoShowsAlert = true;
    await ctx.close();
  }
  {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    await ctx.route('**/*.woff2', (r) => r.abort());
    const page = await ctx.newPage();
    await page.goto(BASE + '/'); await page.getByRole('button', { name: 'Run demo' }).waitFor(); await page.evaluate(() => document.fonts.ready);
    checks.fontsBlocked = await page.evaluate(() => ({ publicSans400: document.fonts.check('400 14px "Public Sans"') }));
    await page.screenshot({ path: `${OUT}/dark-1440-7-fonts-blocked.png`, fullPage: true });
    await ctx.close();
  }
  if (INSECURE) {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await ctx.newPage();
    const errors = []; page.on('pageerror', (e) => errors.push(String(e)));
    await page.goto(INSECURE + '/'); await page.getByRole('button', { name: 'Run demo' }).waitFor();
    const secure = await page.evaluate(() => window.isSecureContext);
    await page.getByRole('button', { name: 'Run demo' }).click();
    await page.getByRole('region', { name: 'Alert detail' }).getByText(/Based on/).waitFor({ timeout: 60000 });
    checks.insecureOrigin = { isSecureContext: secure, runDemoShowsAlert: true, errors };
    await ctx.close();
  }
  // Reduced motion: no running animations on the welcome screen.
  {
    const ctx = await browser.newContext({ viewport: { width: 1440, height: 900 }, reducedMotion: 'reduce' });
    const page = await ctx.newPage();
    await page.goto(BASE + '/'); await page.getByRole('button', { name: 'Run demo' }).waitFor();
    checks.reducedMotionRunningAnimations = await page.evaluate(() => document.getAnimations().filter((a) => a.playState === 'running').length);
    await ctx.close();
  }
  checks.externalRequests = [...new Set(external)];
  const fs = require('fs');
  fs.writeFileSync(`${OUT}/checks.json`, JSON.stringify(checks, null, 2));
  fs.writeFileSync(`${OUT}/axe.json`, JSON.stringify({ axeCore: require('/app/frontend/node_modules/axe-core/package.json').version, tags: TAGS, results: axe }, null, 2));
  await browser.close();
})().catch((e) => { console.error(e); const fs = require('fs'); fs.writeFileSync(`${OUT}/checks.json`, JSON.stringify({ ...checks, error: String(e) }, null, 2)); fs.writeFileSync(`${OUT}/axe.json`, JSON.stringify(axe, null, 2)); process.exit(1) });
