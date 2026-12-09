import { expect, type Page } from '@playwright/test'
import AxeBuilder from '@axe-core/playwright'

export async function login(page: Page) {
  await page.goto('/')
  await page.getByLabel('Usuario').fill('admin')
  await page.getByLabel('Contraseña').fill('e2e')
  await page.getByRole('button', { name: 'Entrar' }).click()
  await expect(page.getByRole('form', { name: 'Entrar' })).toHaveCount(0)
  await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
}

/** Navega por la barra (lateral o inferior); en móvil, las secundarias están en «Más». */
export async function goTo(page: Page, name: string) {
  const nav = page.getByRole('navigation', { name: 'Principal' }).filter({ visible: true })
  await expect(nav).toBeVisible()
  const link = nav.getByRole('link', { name, exact: true })
  if (await link.count()) await link.click()
  else {
    await nav.getByRole('button', { name: 'Más' }).click()
    await page.getByRole('dialog').getByRole('link', { name, exact: true }).click()
  }
}

/** WCAG 2.1 AA con axe: sin infracciones serias ni críticas. */
export async function expectAccessible(page: Page) {
  const results = await new AxeBuilder({ page }).withTags(['wcag2a', 'wcag2aa', 'wcag21a', 'wcag21aa']).analyze()
  const bad = results.violations.filter((v) => v.impact === 'serious' || v.impact === 'critical')
  expect(bad.map((v) => `${v.id}: ${v.nodes.map((n) => n.target.join(' ')).slice(0, 3).join(' | ')}`)).toEqual([])
}
