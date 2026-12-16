import { randomUUID } from 'node:crypto';
import { expect, test, type Page, type Response } from '@playwright/test';

const noOriginLabel = /\bDEMO\b/i;
const gardenName = 'Мой сад для подбора';
const testPassword = 'garden-' + randomUUID();

function requestTo(response: Response, endpoint: string, method: string) {
  return new URL(response.url()).pathname === '/api/v1' + endpoint
    && response.request().method() === method;
}

async function submit(page: Page, endpoint: string, method: string, click: () => Promise<void>) {
  const [response] = await Promise.all([page.waitForResponse((response) =>
    requestTo(response, endpoint, method)), click()]);
  if (!response.ok()) throw new Error(`${method} ${endpoint} returned ${response.status()}\n${await response.text()}`);
  return response;
}

async function credentials(page: Page, email: string, password: string) {
  await page.getByLabel('Электронная почта').fill(email);
  await page.getByLabel('Пароль', { exact: true }).fill(password);
}

async function signIn(page: Page, email: string, password: string) {
  await page.goto('/#login');
  await credentials(page, email, password);
  await submit(page, '/auth/login', 'POST', () => page.getByRole('button', { name: 'Войти', exact: true }).click());
}

async function wizard(page: Page, budget: string, savedGarden?: string) {
  await page.goto('/#wizard');
  await expect(page.getByRole('heading', { name: 'Подбор для вашего сада' })).toBeVisible();
  if (savedGarden) {
    await page.getByLabel('Профиль участка').selectOption({ label: savedGarden });
  }
  await page.getByRole('button', { name: 'Далее', exact: true }).click();
  await page.getByLabel('Бюджет на растение, ₽').fill(budget);
  await page.getByRole('button', { name: 'Далее', exact: true }).click();
}

async function runRecommendation(page: Page) {
  const response = await submit(page, '/recommendations', 'POST', () =>
    page.getByRole('button', { name: 'Подобрать сорта' }).click());
  const result = await response.json() as {
    id: string;
    outcome: string;
    ranking: { plantLabel: string }[];
    excluded: { reasons: { code: string }[] }[];
  };
  await expect(page).toHaveURL(new RegExp(`#result/${result.id}$`));
  await expect(page.getByRole('heading', { name: 'Результат подбора' })).toBeVisible();
  return { response, result };
}

async function noVisibleOriginLabel(page: Page) {
  await expect(page.locator('body')).not.toContainText(noOriginLabel);
}

test('T-E01 · покупатель создаёт участок, сравнивает сорта и открывает историю', async ({ page }) => {
  const email = `buyer-${randomUUID()}@example.org`;
  await page.goto('/#register');
  await credentials(page, email, testPassword);
  await submit(page, '/auth/register', 'POST', () =>
    page.getByRole('button', { name: 'Создать аккаунт' }).click());
  await expect(page).toHaveURL(/#login$/);
  await expect(page.getByLabel('Электронная почта')).toHaveValue(email);
  await page.getByLabel('Пароль', { exact: true }).fill(testPassword);
  await submit(page, '/auth/login', 'POST', () => page.getByRole('button', { name: 'Войти', exact: true }).click());

  await expect(page).toHaveURL(/#gardens$/);
  await page.getByRole('button', { name: 'Добавить участок' }).click();
  await page.getByLabel('Название участка').fill(gardenName);
  await page.getByLabel('Минимум зимой, °C').fill('-20');
  await submit(page, '/garden-profiles', 'POST', () => page.getByRole('button', { name: 'Сохранить участок' }).click());
  await expect(page.getByText(gardenName, { exact: true })).toBeVisible();

  await wizard(page, '2000', gardenName);
  await page.getByText('Расширенный', { exact: true }).click();
  const { result, response } = await runRecommendation(page);
  expect(result.outcome).toBe('RANKED');
  expect(await response.headerValue('x-recommendation-token')).toBeNull();
  expect(result.ranking.length).toBeGreaterThanOrEqual(2);
  for (const { plantLabel } of result.ranking.slice(0, 2)) {
    await page.getByRole('checkbox', { name: `Сравнить ${plantLabel}`, exact: true }).check();
  }
  await page.getByRole('link', { name: 'Сравнить (2)' }).click();
  await expect(page).toHaveURL(new RegExp(`#compare/${result.id}$`));
  for (const { plantLabel } of result.ranking.slice(0, 2)) {
    await expect(page.getByRole('columnheader', { name: new RegExp(plantLabel) })).toBeVisible();
  }

  await page.goto('/#history');
  const open = page.getByRole('link', { name: 'Открыть расчёт' });
  await expect(open).toBeVisible();
  await open.click();
  await expect(page).toHaveURL(new RegExp(`#result/${result.id}$`));
  await expect(page.getByRole('heading', { name: 'Результат подбора' })).toBeVisible();
  await noVisibleOriginLabel(page);
});

test('T-E02 · гость исправляет ограничения и открывает свой результат', async ({ page }) => {
  await page.goto('/#catalog');
  await expect(page.getByRole('heading', { name: 'Каталог сортов' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Limelight', exact: true })).toBeVisible();
  await noVisibleOriginLabel(page);
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(1440);
  const screenshot = process.env.PLANTSELECT_E2E_CATALOG_SCREENSHOT;
  if (screenshot) await page.screenshot({ path: screenshot, animations: 'disabled' });
  await page.getByRole('link', { name: 'Подробнее о Limelight' }).click();
  await expect(page.getByRole('heading', { name: 'Limelight', exact: true })).toBeVisible();
  await expect(page.getByRole('cell', { name: /1\s*490(?:,00)?\s*₽/ })).toBeVisible();
  await expect(page.getByRole('cell', { name: 'В наличии' })).toBeVisible();
  await noVisibleOriginLabel(page);

  await wizard(page, '0');
  const empty = await runRecommendation(page);
  expect(empty.result.outcome).toBe('EMPTY');
  expect(empty.result.excluded.some((plant) => plant.reasons.some((reason) => reason.code === 'ABOVE_BUDGET'))).toBe(true);
  await expect(page.getByText(/нет подходящих/i).first()).toBeVisible();

  await page.getByRole('link', { name: '← Изменить параметры' }).click();
  await page.getByRole('button', { name: /Ограничения/ }).click();
  await page.getByLabel('Бюджет на растение, ₽').fill('2000');
  await page.getByRole('button', { name: 'Далее', exact: true }).click();
  const { result, response } = await runRecommendation(page);
  expect(result.outcome).toBe('RANKED');
  const token = await response.headerValue('x-recommendation-token');
  expect(token).toBeTruthy();
  expect(page.url()).not.toContain(token);
  const [read] = await Promise.all([
    page.waitForRequest((request) => new URL(request.url()).pathname === `/api/v1/recommendations/${result.id}`
      && request.method() === 'GET'),
    page.reload(),
  ]);
  expect(await read.headerValue('x-recommendation-token')).toBe(token);
  await expect(page.getByRole('heading', { name: 'Результат подбора' })).toBeVisible();
  await noVisibleOriginLabel(page);

  const browser = page.context().browser();
  if (!browser) throw new Error('Expected a browser');
  const separateSession = await browser.newPage();
  try {
    const [denied] = await Promise.all([
      separateSession.waitForResponse((response) =>
        requestTo(response, `/recommendations/${result.id}`, 'GET')),
      separateSession.goto(page.url()),
    ]);
    expect(denied.status()).toBe(404);
  } finally {
    await separateSession.close();
  }
});

test('T-E03 · эксперт выставляет оценку и сохраняет новую ревизию', async ({ page }) => {
  const email = process.env.PLANTSELECT_E2E_EXPERT_EMAIL;
  const password = process.env.PLANTSELECT_E2E_EXPERT_PASSWORD;
  if (!email || !password) throw new Error('Expert fixture credentials missing');
  await signIn(page, email, password);
  await expect(page).toHaveURL(/#expert$/);
  await page.getByRole('button', { name: 'Новая оценка' }).click();
  const form = page.locator('form').filter({
    has: page.getByRole('button', { name: 'Сохранить оценку' }),
  });
  await form.getByRole('combobox', { name: 'Сорт', exact: true }).selectOption({ label: 'Big Ben' });
  await form.getByRole('combobox', { name: 'Критерий', exact: true }).selectOption({ label: 'Декоративность' });
  await form.getByRole('combobox', { name: 'Оценка', exact: true }).selectOption('G');
  await form.getByLabel('Источник', { exact: true }).fill('Садовое наблюдение для проверки');
  await form.getByLabel('Обоснование').fill('Однородные соцветия на обоих контрольных кустах');
  const created = await submit(page, '/expert-assessments', 'POST', () =>
    form.getByRole('button', { name: 'Сохранить оценку' }).click());
  const assessment = await created.json() as { id: string; version: number };
  expect(assessment.version).toBe(1);
  const item = page.getByRole('article').filter({ has: page.getByRole('heading', { name: 'Big Ben', exact: true }) });
  await item.getByRole('button', { name: 'Пересмотреть' }).click();
  await form.getByRole('combobox', { name: 'Оценка', exact: true }).selectOption('MG');
  await form.getByLabel('Обоснование').fill('Повторная оценка после завершения цветения');
  const updated = await submit(page, `/expert-assessments/${assessment.id}`, 'PATCH', () =>
    form.getByRole('button', { name: 'Сохранить оценку' }).click());
  expect((await updated.json()).version).toBe(2);
  await item.getByRole('button', { name: 'История оценок' }).click();
  await expect(item.getByText('Ревизия 1', { exact: false })).toBeVisible();
  await expect(page.getByText('Повторная оценка после завершения цветения', { exact: true }).last()).toBeVisible();
  await page.getByText('Полнота экспертных оценок', { exact: true }).click();
  const coverage = page.getByRole('row').filter({ has: page.getByRole('rowheader', { name: 'Big Ben', exact: true }) });
  await expect(coverage.getByRole('cell', { name: '1 из 2', exact: true })).toBeVisible();
  await noVisibleOriginLabel(page);
});
