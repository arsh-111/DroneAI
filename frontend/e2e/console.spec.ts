// Critical operator flow (CLAUDE.md §8): create mission -> step to alert -> open evidence ->
// search truck -> ask analyst (deterministic, no billed calls) -> reset -> second-context
// isolation -> 390 px layout. Runs headless Chromium; Edge is verified separately.
import { type Page, expect, test } from '@playwright/test'

const shots = '../artifacts/phase4/playwright'

async function processAll(page: Page) {
  await page.getByLabel('Frames per step').selectOption('20')
  const complete = page.getByText('replay complete')
  const ready = page.locator('button[aria-label="Process next 20 frames"]:not([disabled])')
  for (let i = 0; i < 20; i++) {
    await expect(complete.or(ready)).toBeVisible() // whichever the last step produced
    if (await complete.isVisible()) return
    await ready.click()
  }
  await expect(complete).toBeVisible()
}

test('operator flow end to end', async ({ page, browser }) => {
  const errors: string[] = []
  page.on('console', (m) => m.type() === 'error' && errors.push(m.text()))
  const remote: string[] = []
  page.on('request', (r) => !new URL(r.url()).host.startsWith('localhost') && remote.push(r.url()))
  const failed: string[] = []
  page.on('response', (r) => r.status() >= 400 && failed.push(`${r.status()} ${r.request().method()} ${new URL(r.url()).pathname}`))

  // 1. Default D3 mission, honest labels, deterministic mode.
  await page.goto('/')
  await expect(page.getByText('Simulated replay')).toBeVisible()
  await expect(page.getByLabel('Scenario')).toHaveValue('D3')
  await expect(page.getByText('Rule-based answers (AI off)')).toBeVisible()
  const missionA = new URL(page.url()).searchParams.get('m')
  expect(missionA).toBeTruthy()

  // 2. Step to the loitering alert and open its evidence.
  await processAll(page)
  // 1280 px wide: the alert opens in the inline detail panel; frames open in the sheet.
  await page.locator('section[aria-labelledby="needs-attention"]').getByRole('button', { name: /Potential nighttime loitering/ }).click()
  const detail = page.getByRole('region', { name: 'Alert detail' })
  await expect(detail.getByText(/the rule's threshold is 90 s/)).toBeVisible()
  await detail.getByText('Technical details').click()
  await expect(detail.getByText('night_loitering')).toBeVisible()
  await detail.getByRole('button', { name: /^Open frame/ }).first().click()
  const drawer = page.getByRole('dialog')
  await expect(drawer.getByRole('heading', { name: /^Frame D3-/ })).toBeVisible()
  await expect(drawer.getByRole('img', { name: /not camera footage/ })).toBeVisible()
  await page.screenshot({ path: `${shots}/1-evidence-drawer.png` })
  await page.keyboard.press('Escape')

  // 3D (if this headless browser has WebGL) or the documented fallback; never a blank view.
  await page.getByRole('tab', { name: 'Map' }).click()
  await page.getByRole('tab', { name: '3D property' }).click()
  await expect(page.locator('.cesium-widget canvas').or(page.getByText(/Showing the 2D schematic/))).toBeVisible({ timeout: 30_000 })
  const has3d = await page.locator('.cesium-widget canvas').isVisible()
  test.info().annotations.push({ type: '3d', description: has3d ? 'Cesium canvas rendered' : 'WebGL fallback shown' })
  await page.screenshot({ path: `${shots}/2-overview-${has3d ? '3d' : 'fallback'}.png` })

  // 3. Switch to D2 and find the truck history.
  await page.getByLabel('Scenario').selectOption('D2')
  await expect(page.getByLabel('Scenario')).toHaveValue('D2')
  await processAll(page)
  await page.getByRole('link', { name: 'Search' }).click()
  await page.getByLabel('Text in description').fill('truck')
  await page.getByRole('button', { name: /Search recognised objects: Truck/ }).click()
  await expect(page.getByText('13 frames')).toBeVisible()
  await expect(page.getByRole('button', { name: /D2-1206-140200/ })).toBeVisible()
  await page.screenshot({ path: `${shots}/3-explorer-truck.png` })

  // 4. Analyst in deterministic mode with a citation that opens the real frame.
  await page.getByRole('link', { name: 'Analyst' }).click()
  await page.getByRole('button', { name: /^How many distinct visits/ }).click()
  await expect(page.getByText('Rule-based answers (AI off)').nth(1)).toBeVisible()
  await expect(page.getByText(/2 observed entry episode/)).toBeVisible()
  await page.getByRole('button', { name: /frame: D2-1206-140200/ }).click()
  await expect(page.getByRole('dialog').getByRole('heading', { name: 'Frame D2-1206-140200' })).toBeVisible()
  await page.screenshot({ path: `${shots}/4-analyst.png` })
  await page.keyboard.press('Escape')

  // 5. Reset only this mission.
  await page.getByRole('link', { name: /Overview/ }).click()
  await page.getByRole('button', { name: 'Reset replay' }).click()
  await expect(page.getByText('No frame processed yet')).toBeVisible()
  await expect(page.getByText('replay complete')).toHaveCount(0)
  const missionD2 = new URL(page.url()).searchParams.get('m')

  // 6. A second browser context (another viewer) cannot open this mission.
  const other = await browser.newContext()
  const p2 = await other.newPage()
  await p2.goto(`/?m=${missionD2}`)
  await expect(p2.getByText(/was not found for this session; a new default mission was created/)).toBeVisible({ timeout: 15_000 })
  expect(new URL(p2.url()).searchParams.get('m')).not.toBe(missionD2)
  await other.close()

  // 7. 390 px: no page-level horizontal overflow.
  await page.setViewportSize({ width: 390, height: 844 })
  await page.goto(`/?m=${missionD2}`)
  await expect(page.getByText('Simulated replay')).toBeVisible()
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth)
  expect(overflow).toBeLessThanOrEqual(0)
  await page.screenshot({ path: `${shots}/5-mobile-390.png`, fullPage: true })

  expect(remote, 'no third-party network requests').toEqual([])
  expect(failed, 'no failed API/asset responses').toEqual([])
  expect(errors.filter((e) => !/WebGL|webgl/.test(e)), 'no console errors').toEqual([])
})

// Phase 7 requirement F: welcome screen to the first alert with its evidence in at most 3 clicks.
test('welcome screen to first alert evidence in at most 3 clicks, wide and phone', async ({ browser }) => {
  for (const viewport of [{ width: 1440, height: 900 }, { width: 390, height: 844 }]) {
    const ctx = await browser.newContext({ viewport })
    const page = await ctx.newPage()
    let clicks = 0
    const click = async (l: ReturnType<Page['locator']>) => {
      clicks += 1
      await l.click()
    }
    await page.goto('/')
    await click(page.getByRole('button', { name: 'Run demo' }))
    // Wide: the inline detail panel. Phone: the sheet.
    const where = viewport.width >= 1280 ? page.getByRole('region', { name: 'Alert detail' }) : page.getByRole('dialog')
    await expect(where.getByText(/Based on \d+ evidence frames?/)).toBeVisible({ timeout: 60_000 })
    await click(where.getByRole('button', { name: /^Open frame/ }).first())
    await expect(page.getByRole('dialog').getByRole('img', { name: /not camera footage/ })).toBeVisible()
    test.info().annotations.push({ type: 'clicks', description: `${viewport.width}px: ${clicks}` })
    expect(clicks).toBeLessThanOrEqual(3)
    await ctx.close()
  }
})
