// Critical operator flow (CLAUDE.md §8): create mission -> step to alert -> open evidence ->
// search truck -> ask analyst (deterministic, no billed calls) -> reset -> second-context
// isolation -> 390 px layout. Runs headless Chromium; Edge is verified separately.
import { type Page, expect, test } from '@playwright/test'

const shots = '../artifacts/phase4/playwright'

async function processAll(page: Page) {
  await page.getByLabel('Batch size').selectOption('20')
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

  // 1. Default D9 mission (every rule fires once), honest labels, deterministic mode.
  await page.goto('/')
  await expect(page.getByText('Simulated replay')).toBeVisible()
  await expect(page.getByLabel('Scenario')).toHaveValue('D9')
  await expect(page.getByText('Rule-based answers (AI off)')).toBeVisible()
  const missionA = new URL(page.url()).searchParams.get('m')
  expect(missionA).toBeTruthy()

  // 2. Step through the mission, check all seven rule markers on the map, open the loitering evidence.
  await processAll(page)
  await expect(page.getByLabel('Incident markers').getByRole('button')).toHaveCount(7)
  await page.getByRole('button', { name: /Potential nighttime loitering(?!:)/ }).click()
  const drawer = page.getByRole('dialog')
  await expect(drawer.getByText('night_loitering · policy-v1')).toBeVisible()
  await drawer.getByRole('button', { name: 'Open frame' }).first().click()
  await expect(drawer.getByRole('heading', { name: /^Frame D9-/ })).toBeVisible()
  await expect(drawer.getByRole('img', { name: /not camera footage/ })).toBeVisible()
  await page.screenshot({ path: `${shots}/1-evidence-drawer.png` })
  await page.keyboard.press('Escape')

  // 3D (if this headless browser has WebGL) or the documented fallback; never a blank view.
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
  await page.getByLabel('Keyword').fill('truck')
  await page.getByRole('button', { name: /Search extracted objects: Truck/ }).click()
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
  await page.getByRole('button', { name: 'Reset this mission replay' }).click()
  await expect(page.getByText('No frame processed yet')).toBeVisible()
  await expect(page.getByText('replay complete')).toHaveCount(0)
  const missionD2 = new URL(page.url()).searchParams.get('m')

  // 6. A second browser context (another viewer) cannot open this mission.
  const other = await browser.newContext()
  const p2 = await other.newPage()
  await p2.goto(`/?m=${missionD2}`)
  await expect.poll(() => new URL(p2.url()).searchParams.get('m'), { timeout: 15_000 }).not.toBe(missionD2)
  await expect(p2.getByText(/was not found for this session/)).toHaveCount(0)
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
