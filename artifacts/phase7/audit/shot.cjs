// Phase 7 audit: screenshots of the CURRENT UI (headless Chromium, not Edge). No repo files changed.
const { chromium } = require('/app/frontend/node_modules/playwright');
const BASE = process.env.BASE, OUT = '/out';
(async () => {
  const browser = await chromium.launch();
  const notes = [];
  for (const [w, h] of [[1440, 900], [1280, 720], [768, 1024], [390, 844]]) {
    const ctx = await browser.newContext({ viewport: { width: w, height: h } });
    const page = await ctx.newPage();
    const errors = []; page.on('console', (m) => m.type() === 'error' && errors.push(m.text()));
    await page.goto(BASE + '/'); await page.waitForTimeout(2500);
    await page.screenshot({ path: `${OUT}/${w}-1-first-screen.png`, fullPage: true });
    if (w === 1440 || w === 390) {
      // step to the end so alerts exist
      try {
        await page.getByLabel('Batch size').selectOption('20');
        for (let i = 0; i < 3; i++) {
          const b = page.locator('button[aria-label="Process next 20 frames"]:not([disabled])');
          if (!(await b.count())) break; await b.first().click(); await page.waitForTimeout(700);
        }
      } catch (e) { notes.push(`${w}: replay controls not reachable: ${e.message.split('\n')[0]}`); }
      await page.screenshot({ path: `${OUT}/${w}-2-after-replay.png`, fullPage: true });
      try {
        await page.getByRole('button', { name: /Potential nighttime loitering/ }).first().click(); await page.waitForTimeout(800);
        await page.screenshot({ path: `${OUT}/${w}-3-alert-drawer.png`, fullPage: true });
        await page.keyboard.press('Escape');
      } catch (e) { notes.push(`${w}: alert drawer: ${e.message.split('\n')[0]}`); }
      for (const p of ['incidents', 'frames', 'analyst']) {
        const m = new URL(page.url()).searchParams.get('m');
        await page.goto(`${BASE}/${p}?m=${m}`); await page.waitForTimeout(1500);
        await page.screenshot({ path: `${OUT}/${w}-4-${p}.png`, fullPage: true });
      }
      // keyboard: tab order on first screen
      await page.goto(BASE + '/'); await page.waitForTimeout(1500);
      const order = [];
      for (let i = 0; i < 12; i++) { await page.keyboard.press('Tab'); order.push(await page.evaluate(() => { const a = document.activeElement; return a ? (a.getAttribute('aria-label') || a.textContent || a.tagName).trim().slice(0, 40) : null })); }
      notes.push(`${w}: first 12 tab stops: ${JSON.stringify(order)}`);
      await page.screenshot({ path: `${OUT}/${w}-5-focus-after-12-tabs.png` });
    }
    notes.push(`${w}: console errors ${errors.length}${errors.length ? ': ' + errors.slice(0, 3).join(' | ') : ''}`);
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth > window.innerWidth);
    notes.push(`${w}: horizontal page overflow ${overflow}`);
    await ctx.close();
  }
  await browser.close();
  require('fs').writeFileSync(`${OUT}/notes.json`, JSON.stringify(notes, null, 1));
  console.log(notes.join('\n'));
})();
