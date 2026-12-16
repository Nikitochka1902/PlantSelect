import { randomUUID } from 'node:crypto';
import { expect, test, type Page, type Response } from '@playwright/test';
import type { Recommendation, SelectionExample, Trace } from '../src/selectionData';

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
  await page.getByRole('combobox', { name: 'Набор критериев' }).selectOption({ label: 'Учебный набор · вручную' });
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
  const result = await response.json() as Recommendation;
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

type ScenarioRanking = Pick<Recommendation, 'ranking' | 'compromise'>;
type Scenario = (ScenarioRanking & { index: number; v: string }) | { index: number; error: { code: string } };

test('T-E04 · сравнение весов и v сохраняет исходный расчёт', async ({ page }) => {
  await wizard(page, '2000');
  const { result } = await runRecommendation(page);
  expect(result.outcome).toBe('RANKED');
  const endpoint = `/recommendations/${result.id}`;

  const openTrace = () => submit(page, endpoint + '/trace', 'GET', () =>
    page.getByRole('link', { name: 'Объяснение расчёта' }).click());
  const originalTrace = await (await openTrace()).json() as Trace;
  expect(originalTrace.snapshotHash).toBeTruthy();
  await expect(page.getByRole('heading', { name: 'Объяснение расчёта' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Матрица расчёта' })).toBeVisible();
  const metric = new Intl.NumberFormat('ru-RU', { maximumFractionDigits: 3 });
  const leadingPlant = result.ranking[0];
  const rating = originalTrace.matrix.find((cell) => cell.criterion === 'C1' && cell.plantId === leadingPlant.plantId);
  if (!rating) throw new Error('Expected price rating for the leading cultivar');

  const matrix = page.getByRole('region', { name: 'Матрица расчёта' })
    .filter({ has: page.getByRole('combobox', { name: 'Сорт', exact: true }) });
  await matrix.getByRole('combobox', { name: 'Сорт', exact: true }).selectOption(leadingPlant.plantId);
  await matrix.getByRole('combobox', { name: 'Критерий', exact: true }).selectOption('C1');
  await expect(matrix.getByRole('row')).toHaveCount(2);
  await expect(matrix.getByRole('rowheader')).toHaveText(leadingPlant.plantLabel);
  const cells = matrix.getByRole('row').last().getByRole('cell');
  await expect(cells.nth(1)).toContainText(metric.format(Number(originalTrace.weights.C1)));
  await expect(cells.nth(3)).toHaveText(metric.format(Number(rating.crisp)));
  await expect(cells.nth(5)).toHaveText(metric.format(Number(rating.loss)));
  for (const [heading, passed] of [
    ['C1 · Достаточное преимущество', originalTrace.checks.acceptableAdvantage],
    ['C2 · Устойчивость', originalTrace.checks.acceptableStability],
  ] as const) {
    const check = page.getByRole('heading', { name: heading }).locator('..');
    await expect(check.getByText(passed ? 'Выполнено' : 'Не выполнено', { exact: true })).toBeVisible();
  }

  const scenarioForm = (number: number) => page.getByRole('group', { name: `Сценарий ${number}`, exact: true });
  for (const [index, v] of ['0', '0.5', '1'].entries()) {
    await expect(scenarioForm(index + 1).getByLabel('Стратегия v', { exact: true })).toHaveValue(v);
  }
  const addScenario = page.getByRole('button', { name: 'Добавить сценарий' });
  await addScenario.click();
  const priceOnly = scenarioForm(4);
  const price = priceOnly.getByRole('combobox', { name: 'Стоимость растения', exact: true });
  for (const weight of await priceOnly.getByRole('combobox').all()) await weight.selectOption('0');
  await price.selectOption('VH');

  await addScenario.click();
  const zeroWeights = scenarioForm(5);
  for (const weight of await zeroWeights.getByRole('combobox').all()) await weight.selectOption('0');
  await addScenario.click();
  const invalidStrategy = scenarioForm(6);
  await invalidStrategy.getByLabel('Стратегия v', { exact: true }).fill('2');

  const response = await submit(page, endpoint + '/sensitivity', 'POST', () =>
    page.getByRole('button', { name: 'Сравнить сценарии' }).click());
  const analysis = await response.json() as { id: string; snapshotHash: string; scenarios: Scenario[] };
  expect(analysis.id).toBe(result.id);
  expect(analysis.snapshotHash).toBe(originalTrace.snapshotHash);
  expect(analysis.scenarios.map((scenario) => scenario.index)).toEqual([0, 1, 2, 3, 4, 5]);
  const successful = analysis.scenarios.filter((scenario) => 'ranking' in scenario);
  expect(successful).toHaveLength(4);
  expect(successful.map((scenario) => Number(scenario.v))).toEqual([0, 0.5, 1, 0.5]);
  expect(successful[1].ranking).toEqual(result.ranking);
  expect(successful[1].compromise).toEqual(result.compromise);
  const order = (scenario: ScenarioRanking) => scenario.ranking.map(({ plantId }) => plantId);
  expect(order(successful[0])).not.toEqual(order(successful[2]));
  expect(order(successful[3])).not.toEqual(order(result));
  expect(successful[3].ranking[0].plantLabel).toBe('Bobo');
  await expect(zeroWeights.getByRole('alert')).toBeVisible();
  await expect(invalidStrategy.getByRole('alert')).toBeVisible();

  const comparison = page.getByRole('table', { name: 'Сравнение сценариев' });
  const chart = page.getByRole('img', { name: 'Изменение мест' });
  await expect(chart).toBeVisible();
  const displayed = [
    { key: 'baseline', label: 'Исходный', ...result },
    ...successful.map((scenario) => ({
      key: String(scenario.index + 1), label: `Сценарий ${scenario.index + 1}`, ...scenario,
    })),
  ];
  const originalRanks = new Map(result.ranking.map((plant) => [plant.plantId, plant.rankQ]));
  for (const { key, label, ranking, compromise } of displayed) {
    for (const plant of ranking) {
      const row = comparison.getByRole('row')
        .filter({ has: page.getByRole('cell', { name: new RegExp(`^${label}`) }) })
        .filter({ has: page.getByRole('rowheader', { name: plant.plantLabel, exact: true }) });
      const values = row.locator('th, td');
      await expect(values.nth(2)).toHaveText(String(plant.rankQ));
      const gain = (originalRanks.get(plant.plantId) ?? plant.rankQ) - plant.rankQ;
      const delta = key === 'baseline' ? '—' : gain > 0 ? `↑ ${gain}` : gain < 0 ? `↓ ${-gain}` : '0';
      await expect(values.nth(3)).toHaveText(delta);
      const metrics = [plant.s, plant.r, plant.q].map((value) => metric.format(Number(value)));
      for (const [index, value] of metrics.entries()) await expect(values.nth(index + 4)).toHaveText(value);
      await expect(values.nth(7)).toHaveText(compromise.includes(plant.plantId) ? 'Да' : 'Нет');

      const point = chart.locator(`[data-plant-id="${plant.plantId}"][data-scenario-id="${key}"]`);
      await expect(point).toHaveAttribute('data-rank', String(plant.rankQ));
      const expectedWidth = 100 * (ranking.length + 1 - plant.rankQ) / ranking.length;
      const barWidth = await point.locator('[style*="width"]').evaluate((bar) => Number.parseFloat((bar as HTMLElement).style.width));
      expect(barWidth).toBeCloseTo(expectedWidth, 3);
    }
  }
  await expect(comparison.getByRole('cell', { name: /^Сценарий [56]\b/ })).toHaveCount(0);
  await expect(chart.locator('[data-scenario-id="5"], [data-scenario-id="6"]')).toHaveCount(0);
  await noVisibleOriginLabel(page);

  const [reopened] = await Promise.all([
    page.waitForResponse((response) => requestTo(response, endpoint, 'GET')),
    page.goto(`/#result/${result.id}`),
  ]);
  expect(await reopened.json()).toEqual(result);
  expect(await (await openTrace()).json()).toEqual(originalTrace);
});

test('Учебные примеры заполняют условия участка и позволяют рассчитать 20 сортов', async ({ page }) => {
  await page.goto('/#wizard');
  const examplesResponse = await page.request.get('/api/v1/criteria/examples');
  expect(examplesResponse.ok()).toBe(true);
  const { items } = await examplesResponse.json() as { items: SelectionExample[] };
  expect(items.map((item) => item.title)).toEqual(['Пример 1', 'Пример 2', 'Пример 3']);
  const picker = page.getByRole('combobox', { name: 'Набор критериев' });
  const description = page.getByRole('region', { name: 'Описание примера' });
  await expect(picker.locator('option:checked')).toHaveText('Пример 1');

  const fields = [
    ['winterMin', 'spinbutton', 'Минимум зимой, °C'],
    ['lightCode', 'combobox', 'Освещённость'],
    ['soilCode', 'combobox', 'Тип почвы'],
    ['ph', 'spinbutton', 'Кислотность, pH'],
    ['moistureCode', 'combobox', 'Влажность'],
    ['area', 'spinbutton', 'Доступная площадь, м²'],
    ['heightLimit', 'spinbutton', 'Предельная высота, м'],
    ['widthLimit', 'spinbutton', 'Предельная ширина, м'],
  ] as const;
  for (const [index, example] of items.entries()) {
    await picker.selectOption({ label: example.title });
    await expect(description).toContainText(example.description);
    const sentences = example.description.split(/[.!?](?:\s+|$)/).filter(Boolean);
    expect(sentences.length).toBeGreaterThanOrEqual(3);
    expect(sentences.length).toBeLessThanOrEqual(5);
    for (const [field, role, name] of fields) {
      const value = example.conditions[field];
      if (value === null) throw new Error(`Missing ${field} in ${example.title}`);
      await expect(page.getByRole(role, { name, exact: true })).toHaveValue(value);
    }
    if (index === 1) {
      const ph = page.getByRole('spinbutton', { name: 'Кислотность, pH' });
      await ph.fill('6.17');
      await expect(ph).toHaveValue('6.17');
    }
  }

  const wideExample = items[2];
  await page.getByRole('button', { name: 'Далее', exact: true }).click();
  await expect(page.getByRole('spinbutton', { name: 'Бюджет на растение, ₽' })).toHaveValue(wideExample.settings.maxBudget ?? '');
  await expect(page.getByRole('combobox', { name: 'Класс предложения' })).toHaveValue(wideExample.offerClass);
  await page.getByRole('button', { name: 'Далее', exact: true }).click();
  await expect(page.getByRole('slider', { name: 'Стратегия v' })).toHaveValue(String(Number(wideExample.v)));
  const { result, response } = await runRecommendation(page);
  const request = response.request().postDataJSON();
  expect(request.setId).toBe(wideExample.setId);
  expect(request.inline).toEqual(wideExample.conditions);
  expect(request.overrides.weights).toEqual(wideExample.weights);
  expect(result.ranking).toHaveLength(20);
  expect(new Set(result.ranking.map((plant) => plant.plantId)).size).toBe(20);
  await page.getByText(/^Исключённые сорта \(/).click();
  const whiteCaps = page.getByRole('listitem').filter({ hasText: 'White Caps' });
  await expect(whiteCaps).toHaveText('White Caps · Нет предложения выбранного класса, Нет данных о зимостойкости, ' +
    'Нет данных о высоте взрослого куста, Нет данных о ширине взрослого куста, ' +
    'Нет данных о подходящем освещении, Нет данных о подходящей почве и влажности');
  await noVisibleOriginLabel(page);
});
