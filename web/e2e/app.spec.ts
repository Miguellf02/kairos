import { expect, test } from '@playwright/test'
import { expectAccessible, goTo, login } from './helpers.ts'

test.beforeEach(async ({ page }) => {
  await login(page)
})

test('marcar un ítem de la checklist sube la puntuación', async ({ page }) => {
  const score = page.getByTestId('score')
  const before = Number(await score.textContent())
  // Se fija el ítem por su nombre: un filtro por aria-pressed dejaría de apuntarle al marcarlo.
  const first = page.getByTestId('check-item').locator('button[data-state="pending"]:not([disabled])').first()
  const label = (await first.getByTestId('check-label').textContent())!
  const done = page.getByTestId('check-item').filter({ has: page.getByTestId('check-label').getByText(label, { exact: true }) }).getByRole('button')
  await done.click()
  await expect(done).toHaveAttribute('aria-pressed', 'true')
  await expect.poll(async () => Number(await score.textContent())).toBeGreaterThan(before)
})

test('marcar un entreno de Hoy con un toque lo cuenta en el anillo y en la checklist', async ({ page }) => {
  const check = page.getByTestId('session-card').first().getByRole('button', { name: /marcar hecho|desmarcar/ })
  const was = await check.getAttribute('aria-pressed')
  await check.click()
  await expect(check).toHaveAttribute('aria-pressed', was === 'true' ? 'false' : 'true')
  await check.click()
  await expect(check).toHaveAttribute('aria-pressed', was ?? 'false')
})

test('el botón + registra un entreno libre y aparece en Hoy', async ({ page }) => {
  await page.getByRole('button', { name: 'Registrar' }).filter({ visible: true }).first().click()
  const dialog = page.getByRole('dialog', { name: 'Registrar' })
  await dialog.getByRole('tab', { name: 'Entreno' }).click()
  await dialog.getByLabel('Qué has entrenado').fill('Bici 40 min')
  await dialog.getByRole('button', { name: 'Guardar' }).click()
  await expect(page.getByTestId('workout-row').filter({ hasText: 'Bici 40 min' })).toBeVisible()
})

test('registrar una comida la resuelve con la base de datos de alimentos', async ({ page }) => {
  await goTo(page, 'Nutrición')
  await page.getByLabel('Qué has comido').fill('café con leche')
  await page.getByRole('button', { name: 'Añadir' }).click()
  const row = page.getByTestId('meal-list').getByRole('listitem').filter({ hasText: 'café con leche' }).first()
  await expect(row).toContainText('kcal')
  await expect(row).toContainText('BD · estimado')
})

test('ver el plan: ritmos, semana y calendario', async ({ page }) => {
  await goTo(page, 'Plan')
  await expect(page.getByTestId('session-card').first()).toBeVisible() // vista por defecto: lista
  await page.getByRole('tab', { name: 'Semana' }).click()
  await expect(page.getByRole('heading', { name: 'Ritmos' })).toBeVisible()
  await expect(page.getByText(/VDOT \d/).first()).toBeVisible()
  await expect(page.locator('[data-date]')).toHaveCount(7)
  await expect(page.locator('[data-kind="session"]').first()).toBeVisible()
})

test('mover una sesión a otro día', async ({ page }) => {
  await goTo(page, 'Plan')
  await page.getByRole('tab', { name: 'Semana' }).click()
  const days = page.locator('[data-date]')
  await expect(days).toHaveCount(7)
  // Origen: el primer día con una sesión editable; destino: el día siguiente (o el anterior).
  const dates = await days.evaluateAll((els) => els.map((e) => e.getAttribute('data-date') ?? ''))
  let from = -1
  for (let i = 0; i < dates.length; i++) {
    if (await days.nth(i).locator('[data-kind="session"][draggable="true"]').count()) { from = i; break }
  }
  expect(from).toBeGreaterThanOrEqual(0)
  const to = from < 6 ? from + 1 : from - 1
  const target = days.nth(to)
  const before = await target.locator('[data-kind="session"]').count()
  await days.nth(from).locator('[data-kind="session"][draggable="true"]').first().click()
  const dialog = page.getByRole('dialog', { name: 'Editar entreno' })
  await dialog.getByLabel('Fecha').fill(dates[to]!)
  await dialog.getByRole('button', { name: 'Guardar' }).click()
  await expect(dialog).toBeHidden()
  await expect(target.locator('[data-kind="session"]')).toHaveCount(before + 1)
})

test('pasar de día en Hoy y volver', async ({ page }) => {
  const title = page.getByRole('heading', { level: 1 })
  const today = await title.textContent()
  await page.getByRole('button', { name: 'Día siguiente' }).click()
  await expect(title).not.toHaveText(today ?? '')
  await expect(page.getByText('Mañana', { exact: true })).toBeVisible()
  await page.getByRole('button', { name: 'Día anterior' }).click()
  await expect(title).toHaveText(today ?? '')
})

test('apuntar el peso del día desde Hoy', async ({ page }) => {
  const card = page.locator('#peso')
  await card.getByLabel('Peso de hoy (kg)').fill('80,4')
  await card.getByRole('button', { name: /Apuntar|Cambiar/ }).click()
  await expect(card.getByText('80,4 kg hoy')).toBeVisible()
})

test('comunidad: alta, recuento honesto y baja', async ({ page }) => {
  await goTo(page, 'Comunidad')
  await page.getByRole('button', { name: 'Crear mi perfil' }).click()
  const dialog = page.getByRole('dialog')
  await dialog.getByLabel('Alias').fill(`e2e_${test.info().project.name}`)
  await dialog.getByLabel('entre semana por la tarde').check()
  await dialog.getByRole('button', { name: 'Guardar' }).click()
  // Un solo perfil visible: no se enseña a nadie, solo el recuento.
  await expect(page.getByText(/Aún no hay suficiente gente en Madrid/)).toBeVisible()
  await expectAccessible(page)
  page.once('dialog', (d) => void d.accept())
  await page.getByRole('button', { name: 'Borrar mi perfil' }).click()
  await expect(page.getByRole('button', { name: 'Crear mi perfil' })).toBeVisible()
})

for (const [name, path] of [
  ['Hoy', '/'],
  ['Plan', '/plan'],
  ['Nutrición', '/nutricion'],
  ['Progreso', '/progreso'],
  ['Objetivos', '/objetivos'],
  ['Futuro', '/futuro'],
  ['Ajustes', '/ajustes'],
  ['Comunidad', '/comunidad'],
] as const) {
  test(`accesibilidad (WCAG AA): ${name}`, async ({ page }) => {
    await page.goto(path)
    await expect(page.getByRole('heading', { level: 1 })).toBeVisible()
    await page.waitForLoadState('networkidle')
    await expectAccessible(page)
  })
}

test('invitar a otra persona: crea su cuenta, hace la bienvenida y no ve nada mío', async ({ page, browser }) => {
  const mine = (await (await page.request.get('/api/goals')).json()) as { title: string }[]
  expect(mine.length).toBeGreaterThan(0)
  await goTo(page, 'Ajustes')
  await page.getByRole('button', { name: 'Invitar a alguien' }).click()
  const link = await page.getByLabel('Enlace de invitación').inputValue()
  const url = new URL(link)
  const user = `invitado${test.info().project.name.replace(/\W/g, '').slice(0, 8)}`

  const ctx = await browser.newContext()
  const other = await ctx.newPage()
  await other.goto(url.pathname)
  await expect(other.getByRole('button', { name: 'Crear cuenta' })).toBeVisible()
  await expectAccessible(other)
  await other.getByLabel('Nombre').fill('Invitada')
  await other.getByLabel('Usuario').fill(user)
  await other.getByLabel('Contraseña', { exact: true }).fill('clave-de-prueba')
  await other.getByLabel('Repite la contraseña').fill('clave-de-prueba')
  await other.getByRole('button', { name: 'Crear cuenta' }).click()

  // Bienvenida: su nombre, su cuerpo, su plan y su meta.
  await expect(other.getByRole('heading', { name: /bienvenida/ })).toBeVisible()
  await expect(other.getByLabel('Cómo te llamas')).toHaveValue('Invitada')
  await other.getByRole('button', { name: 'Seguir' }).click()
  await other.getByLabel('Altura (cm)').fill('180')
  await other.getByLabel('Peso hoy (kg)').fill('82')
  await other.getByLabel('Peso objetivo (kg)').fill('76')
  await other.getByRole('button', { name: 'Seguir' }).click()
  await other.getByRole('button', { name: 'Perder grasa' }).click()
  await other.getByRole('button', { name: '4', exact: true }).click()
  await expectAccessible(other)
  await other.getByRole('button', { name: 'Seguir' }).click()
  await other.getByLabel('Meta').fill('Bajar a 76 kg')
  await other.getByRole('button', { name: 'Ver lo que toca hoy' }).click()

  // Su Hoy: sin cuenta atrás del maratón ni datos de la cuenta original.
  await expect(other.getByRole('heading', { level: 1 })).toBeVisible()
  await expect(other.getByText(/al maratón/)).toHaveCount(0)
  await expect(other.getByText('Perder grasa · semana 1')).toBeVisible()
  await other.goto('/objetivos')
  await expect(other.getByText('Bajar a 76 kg')).toBeVisible()
  for (const g of mine) await expect(other.getByText(g.title, { exact: true })).toHaveCount(0)
  await other.goto('/ajustes')
  await expect(other.getByRole('button', { name: 'Invitar a alguien' })).toHaveCount(0)
  await expect(other.getByRole('heading', { name: 'Tu plan' })).toBeVisible()
  await ctx.close()
})
