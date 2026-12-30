import { test, expect } from '@playwright/test'

test('avisa si la API deja de responder y se recupera sola', async ({ page }) => {
  await page.goto('/')
  await page.route('**/api/stats**', (route) => route.abort())
  const banner = page.getByRole('alert').filter({ hasText: 'No se puede contactar con RaceFinder' })
  await expect(banner).toBeVisible({ timeout: 20_000 })
  await page.unroute('**/api/stats**')
  await expect(banner).toBeHidden({ timeout: 20_000 })
})

test('sin desplazamiento horizontal en móvil, tableta y escritorio', async ({ page }) => {
  for (const width of [360, 768, 1440]) {
    await page.setViewportSize({ width, height: 800 })
    await page.goto('/')
    await page.getByRole('button', { name: 'Ajustes' }).click()
    await expect(page.getByRole('dialog', { name: 'Ajustes' })).toBeVisible()
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
    expect(overflow, `ancho ${width}`).toBeLessThanOrEqual(0)
  }
})
