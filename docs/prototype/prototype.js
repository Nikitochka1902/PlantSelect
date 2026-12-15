"use strict";

const fixtures = window.PLANTSELECT_EXAMPLE;
const plants = fixtures.catalog;
const rankById = new Map(fixtures.ranking.map((item) => [item.plantId, item]));
const money = new Intl.NumberFormat("ru-RU", {
  style: "currency", currency: "RUB", maximumFractionDigits: 0,
});
const decimal = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 3 });
const screenNames = {
  catalog: "Каталог гортензий", wizard: "Подбор", result: "Результат подбора",
  compare: "Сравнение сортов", trace: "Объяснение расчёта", sensitivity: "Анализ чувствительности",
};
const criteria = {
  C1: "Стоимость", C2: "Зимостойкость", C3: "Декоративность", C4: "Период цветения",
  C5: "Сложность ухода", C6: "Устойчивость", C7: "Освещённость", C8: "Почва",
  C9: "Срок до декоративного эффекта", C10: "Размер",
};
const reasons = {
  ABOVE_BUDGET: "Выше бюджета", OFFER_CLASS_UNAVAILABLE: "Нет предложения выбранного класса",
  OUT_OF_STOCK: "Нет в наличии", WINTER_LIMIT: "Недостаточная зимостойкость",
  WINTER_UNKNOWN: "Зимостойкость не подтверждена", CRITERION_VALUE_UNKNOWN: "Нет значения критерия",
  EXPERT_PANEL_INCOMPLETE: "Экспертная панель заполнена частично",
};
const weights = [
  ["0", "Не учитывать"], ["VL", "Очень низкая"], ["L", "Низкая"],
  ["ML", "Ниже средней"], ["M", "Средняя"], ["MH", "Выше средней"],
  ["H", "Высокая"], ["VH", "Очень высокая"],
];
const state = {
  search: "", filter: "all", screen: "catalog", step: 0, reached: 0,
  selected: new Set(), sample: "fixed", sensitivity: "strategy",
};
const element = (id) => document.getElementById(id);
const form = element("wizard-form");
const field = (name) => form.elements.namedItem(name);
const escapeHTML = (value) => String(value ?? "").replace(/[&<>"']/g, (character) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
})[character]);
const labelById = new Map(plants.map((plant) => [plant.id, plant.label]));
const plantById = new Map(plants.map((plant) => [plant.id, plant]));
const text = (value) => value === null || value === undefined ? "—" : decimal.format(Number(value));
const descriptionByLabel = {
  Limelight: "Крупные светло-зелёные соцветия.",
  Bobo: "Компактный куст с белыми соцветиями.",
  "Vanille Fraise": "Соцветия меняют окраску от светлой до розовой.",
  "Polar Bear": "Крупные белые метёлки.",
  "Little Lime": "Компактный сорт со светло-зелёными соцветиями.",
  Phantom: "Пышные кремово-белые соцветия.",
  "Pinky-Winky": "Конусовидные соцветия с розовеющим основанием.",
  Skyfall: "Объёмные светлые соцветия.",
};
const artByLabel = {
  Limelight: 0, Bobo: 1, "Vanille Fraise": 2, "Polar Bear": 3,
  "Little Lime": 0, Phantom: 3, "Pinky-Winky": 2, Skyfall: 1,
};
const catalogOrder = ["Limelight", "Bobo", "Vanille Fraise", "Polar Bear", "Little Lime", "Phantom", "Pinky-Winky", "Skyfall"];
const flower = (plant) => `<div class="flower flower-${artByLabel[plant.label] ?? 0}" aria-hidden="true"></div>`;
const countLabel = (count) => `${count} ${count === 1 ? "сорт" : count >= 2 && count <= 4 ? "сорта" : "сортов"}`;

function renderCatalog() {
  const search = state.search.toLocaleLowerCase("ru").trim();
  const shown = [...plants].sort((a, b) => catalogOrder.indexOf(a.label) - catalogOrder.indexOf(b.label))
    .filter((plant) => (plant.label + " " + plant.cultivar).toLocaleLowerCase("ru").includes(search))
    .filter((plant) => state.filter === "all" ||
      (state.filter === "budget" && plant.price <= 1500) ||
      (state.filter === "stock" && plant.available));
  element("plant-grid").innerHTML = shown.map((plant) => `
    <article class="plant-card">
      ${flower(plant)}
      <div class="plant-card-content">
        <h3>${escapeHTML(plant.label)}</h3>
        <p>${escapeHTML(descriptionByLabel[plant.label] ?? "Гортензия метельчатая.")}</p>
        <div class="card-footer">
          <strong>${money.format(plant.price)}</strong>
          <button type="button" class="button button-outline" data-plant="${escapeHTML(plant.id)}"
            aria-label="Подробнее о ${escapeHTML(plant.label)}">Подробнее <span aria-hidden="true">↗</span></button>
        </div>
      </div>
    </article>`).join("");
  element("catalog-count").textContent = countLabel(shown.length);
  element("catalog-empty").hidden = shown.length > 0;
  document.querySelectorAll("[data-filter]").forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.filter === state.filter));
  });
}

function openPlant(plant, opener) {
  const dialog = element("plant-dialog");
  element("plant-detail").innerHTML = `${flower(plant)}
    <div class="dialog-body">
      <h2 id="plant-dialog-title">${escapeHTML(plant.label)}</h2>
      <p>${escapeHTML(descriptionByLabel[plant.label] ?? "Гортензия метельчатая.")}</p>
      <dl>
        <div><dt>Сорт</dt><dd>${escapeHTML(plant.cultivar)}</dd></div>
        <div><dt>Предложение DEMO</dt><dd>${money.format(plant.price)}</dd></div>
        <div><dt>Класс</dt><dd>Контейнер 3 л · 2 года</dd></div>
        <div><dt>Наличие в примере</dt><dd>${plant.available ? "В наличии" : "Нет в наличии"}</dd></div>
      </dl>
      <a class="button button-forest" href="#wizard" data-close-dialog>Перейти к подбору</a>
    </div>`;
  dialog.showModal();
  dialog.addEventListener("close", () => {
    if (opener.closest("[data-screen]")?.hidden === false) opener.focus();
  }, { once: true });
}

function setupWeights() {
  const defaults = { C1: "H", C3: "VH", C5: "MH" };
  element("weight-grid").innerHTML = Object.entries(criteria).map(([code, name]) =>
    `<label>${escapeHTML(name)} <select name="${code}">${weights.map(([value, label]) =>
      `<option value="${value}" ${value === (defaults[code] ?? "M") ? "selected" : ""}>${label}</option>`).join("")}</select></label>`
  ).join("");
}

function formState() {
  return Object.fromEntries(new FormData(form));
}

function renderSummary() {
  const settings = formState();
  const entries = [
    ["Категория", "Гортензии метельчатые"],
    ["Свет", settings.light],
    ["Почва", settings.soil],
    ["Зимний минимум", settings.winter ? `${settings.winter} °C` : "Не указан"],
    ["Бюджет", settings.budget !== "" ? money.format(Number(settings.budget)) : "Без ограничения"],
    ["В наличии", field("available").checked ? "Обязательно" : "Любое"],
    ["Режим", settings.mode === "advanced" ? "Расширенный" : "Простой"],
  ];
  element("wizard-summary").innerHTML = entries.map(([name, value]) =>
    `<div><dt>${name}</dt><dd>${escapeHTML(value)}</dd></div>`).join("");
  element("weighted-fields").hidden = settings.mode !== "advanced";
  element("mode-help").textContent = settings.mode === "advanced"
    ? "Выберите веса и стратегию. Нулевой вес отключает критерий."
    : "Веса берутся из опубликованного набора, стратегия v = 0,5.";
  element("strategy-value").textContent = text(settings.strategy);
}

function showStep(step, focus = false) {
  state.step = step;
  document.querySelectorAll("[data-step]").forEach((button) => {
    const number = Number(button.dataset.step);
    button.disabled = number > state.reached;
    if (number === step) button.setAttribute("aria-current", "step");
    else button.removeAttribute("aria-current");
    element(`step-${number}`).hidden = number !== step;
  });
  element("step-back").hidden = step === 0;
  element("step-next").textContent = step === 2 ? "Показать пример результата →" : "Далее →";
  element("wizard-error").hidden = true;
  form.querySelectorAll("[aria-invalid]").forEach((input) => input.removeAttribute("aria-invalid"));
  if (focus) element(`step-${step}`).querySelector("input, select, button")?.focus();
  renderSummary();
}

function invalid(fieldName, message) {
  const input = field(fieldName);
  const targetStep = Number(input.closest("fieldset").id.at(-1));
  if (targetStep !== state.step) showStep(targetStep);
  input.setAttribute("aria-invalid", "true");
  input.focus();
  element("wizard-error").textContent = message;
  element("wizard-error").hidden = false;
  return false;
}

function validateStep() {
  const data = formState();
  if (state.step === 0) {
    if (!field("winter").validity.valid) return invalid("winter", "Укажите температуру от −80 до +20 °C.");
    if (!field("ph").validity.valid) return invalid("ph", "Укажите pH от 0 до 14.");
  }
  if (state.step === 1) {
    if (!field("budget").validity.valid) return invalid("budget", "Бюджет должен быть целым неотрицательным числом.");
    if (field("checkWinter").checked && data.winter === "") return invalid("winter", "Для проверки зимостойкости укажите минимум зимой.");
    if (field("checkLight").checked && data.light === "Не указано") return invalid("light", "Укажите освещённость участка.");
    if (field("checkSoil").checked) {
      if (data.soil === "Не указано") return invalid("soil", "Укажите тип почвы.");
      if (data.ph === "") return invalid("ph", "Укажите pH почвы.");
      if (data.moisture === "Не указана") return invalid("moisture", "Укажите влажность почвы.");
    }
  }
  if (state.step === 2 && data.mode === "advanced") {
    if (Object.keys(criteria).every((code) => data[code] === "0")) return invalid("C1", "Оставьте хотя бы один положительный вес.");
    if (data.C7 !== "0" && data.light === "Не указано") return invalid("light", "Для критерия освещённости укажите условия участка.");
    if (data.C8 !== "0") {
      if (data.soil === "Не указано") return invalid("soil", "Для критерия почвы укажите тип почвы.");
      if (data.ph === "") return invalid("ph", "Для критерия почвы укажите pH.");
      if (data.moisture === "Не указана") return invalid("moisture", "Для критерия почвы укажите влажность.");
    }
    const widthMin = field("widthMin");
    const widthMax = field("widthMax");
    if (!widthMin.validity.valid) return invalid("widthMin", "Ширина должна быть неотрицательной.");
    if (!widthMax.validity.valid) return invalid("widthMax", "Ширина должна быть неотрицательной.");
    if (data.C10 !== "0" && (data.widthMin === "" || data.widthMax === "")) {
      return invalid("widthMin", "Для критерия размера укажите обе границы ширины.");
    }
    if (data.widthMin !== "" && data.widthMax !== "" && Number(data.widthMin) > Number(data.widthMax)) {
      return invalid("widthMax", "Верхняя граница ширины должна быть не меньше нижней.");
    }
  }
  return true;
}

function advanceWizard(event) {
  event.preventDefault();
  if (!validateStep()) return;
  if (state.step < 2) {
    state.reached = Math.max(state.step + 1, state.reached);
    showStep(state.step + 1, true);
    return;
  }
  state.selected.clear();
  const data = formState();
  const expected = {
    winter: "-20", light: "Полутень", soil: "Суглинок", ph: "6", moisture: "Умеренная",
    budget: "2000", mode: "advanced", strategy: "0.5", widthMin: "0.8", widthMax: "2",
    C1: "H", C2: "M", C3: "VH", C4: "M", C5: "MH", C6: "M", C7: "M", C8: "M", C9: "M", C10: "M",
  };
  const identical = Object.entries(expected).every(([key, value]) => data[key] === value)
    && data.available && data.checkWinter && !data.checkSoil && !data.checkLight;
  state.sample = data.budget !== "" && Number(data.budget) === 0 ? "empty" : identical ? "fixed" : "reference";
  location.hash = "#result";
}

function exclusions() {
  if (state.sample !== "empty") return fixtures.excluded;
  return [
    ...plants.map((plant) => ({ plantId: plant.id, plantLabel: plant.label, reasons: [{code: "ABOVE_BUDGET"}] })),
    ...fixtures.excluded.filter((plant) => !plantById.has(plant.plantId)),
  ];
}

function renderResult() {
  const displayed = state.sample === "empty" ? [] : fixtures.ranking;
  element("result-summary").textContent = displayed.length
    ? `${countLabel(displayed.length)} в рейтинге · порядок по индексу Q`
    : "При бюджете 0 ₽ все демонстрационные предложения стоят дороже.";
  element("result-notice").textContent = state.sample === "reference"
    ? "Показан заранее рассчитанный пример DEMO с бюджетом 2 000 ₽. Изменённые параметры доступны в мастере."
    : state.sample === "empty" ? "Демонстрационный сценарий с нулевым бюджетом."
    : "Результат на данных DEMO · бюджет 2 000 ₽ · контейнер 3 л · 2 года";
  element("result-rows").innerHTML = displayed.map((item) => {
    const plant = plantById.get(item.plantId);
    return `<article class="panel result-card">
      <span class="rank">№ ${item.rankQ}</span>
      ${flower(plant)}
      <div><h3><button type="button" class="text-button" data-plant="${escapeHTML(plant.id)}">${escapeHTML(plant.label)}</button></h3>
      ${fixtures.compromise.includes(plant.id) ? '<span class="selection">Компромиссный вариант</span>' : ""}</div>
      <strong>${money.format(item.offer.price)}</strong>
      <div class="score">Q ${text(item.q)}</div>
      <label class="result-toggle"><input type="checkbox" data-compare="${escapeHTML(plant.id)}"
        ${state.selected.has(plant.id) ? "checked" : ""}> Сравнить</label>
    </article>`;
  }).join("");
  element("no-results").hidden = displayed.length > 0;
  const rejected = exclusions();
  const missingOffer = rejected.filter((row) => row.reasons[0]?.code === "OFFER_CLASS_UNAVAILABLE");
  const detailed = rejected.filter((row) => row.reasons[0]?.code !== "OFFER_CLASS_UNAVAILABLE");
  const explanations = detailed.map((row) => `<li><strong>${escapeHTML(row.plantLabel)}</strong> · ${
    row.reasons.map((reason) => escapeHTML((reasons[reason.code] ?? reason.code) +
      (reason.criterion ? ` (${criteria[reason.criterion] ?? reason.criterion})` : ""))).join(", ")}</li>`);
  if (missingOffer.length) explanations.push(`<li>Нет предложений выбранного класса · ${countLabel(missingOffer.length)}</li>`);
  element("excluded-count").textContent = `(${rejected.length})`;
  element("exclusion-list").innerHTML = explanations.join("");
  updateComparisonState();
}

function updateComparisonState() {
  element("selected-count").textContent = `(${state.selected.size})`;
  element("open-compare").setAttribute("aria-disabled", String(state.selected.size < 2));
  for (const input of document.querySelectorAll("[data-compare]")) {
    input.disabled = state.selected.size >= 3 && !input.checked;
  }
}

function renderComparison() {
  const selected = [...state.selected].map((id) => rankById.get(id)).filter(Boolean);
  if (selected.length < 2) {
    element("comparison-content").innerHTML = '<p>Выберите хотя бы два сорта из расчёта.</p><a class="button button-outline" href="#result">Вернуться к результату</a>';
    return;
  }
  const metrics = [
    ["Предложение DEMO", (item) => money.format(item.offer.price)],
    ["Место по Q", (item) => item.rankQ], ["Индекс Q", (item) => text(item.q)],
    ["Суммарная потеря S", (item) => text(item.s)], ["Худший вклад R", (item) => text(item.r)],
    ["Компромисс", (item) => fixtures.compromise.includes(item.plantId) ? "Входит" : "Вне набора"],
  ];
  element("comparison-content").innerHTML = `<div class="scroll-table"><table>
    <thead><tr><th scope="col">Показатель</th>${selected.map((item) => `<th scope="col">
      ${escapeHTML(labelById.get(item.plantId))}
      <button type="button" class="text-button" data-remove="${escapeHTML(item.plantId)}"
        aria-label="Убрать ${escapeHTML(labelById.get(item.plantId))} из сравнения">×</button></th>`).join("")}</tr></thead>
    <tbody>${metrics.map(([label, getter]) => `<tr><th scope="row">${label}</th>${selected.map((item) =>
      `<td>${getter(item)}</td>`).join("")}</tr>`).join("")}</tbody>
  </table></div>`;
}

function renderTrace() {
  const shown = state.sample === "empty" ? { matrix: [], weights: {}, extrema: {}, checks: {} } : fixtures.trace;
  const checkText = (value) => value === true ? "Выполнено" : value === false ? "Не выполнено" : "—";
  element("trace-checks").innerHTML = `<h2>Проверка компромисса</h2><dl>
    <div><dt>C1 · приемлемое преимущество</dt><dd>${checkText(shown.checks.acceptableAdvantage)}</dd></div>
    <div><dt>C2 · устойчивость решения</dt><dd>${checkText(shown.checks.acceptableStability)}</dd></div>
    <div><dt>Порог DQ</dt><dd>${text(shown.checks.dq)}</dd></div>
    <div><dt>Стратегия v</dt><dd>${state.sample === "empty" ? "—" : text(fixtures.request.v)}</dd></div>
  </dl>`;
  const selector = element("trace-criterion");
  const code = Object.hasOwn(shown.weights, selector.value) ? selector.value : Object.keys(shown.weights)[0];
  selector.innerHTML = Object.keys(shown.weights).map((id) => `<option value="${id}" ${id === code ? "selected" : ""}>
    ${id} · ${escapeHTML(criteria[id])}</option>`).join("");
  selector.disabled = !code;
  if (!code) {
    element("trace-table").innerHTML = '<p>Матрица пуста. Проверьте причины исключений в результате.</p>';
    return;
  }
  const rows = shown.matrix.filter((cell) => cell.criterion === code);
  const extrema = shown.extrema[code] ?? {};
  element("trace-table").innerHTML = `<p>Вес ${text(shown.weights[code])} · лучшее ${text(extrema.best)} · худшее ${text(extrema.worst)}</p>
    <div class="scroll-table"><table><thead><tr><th scope="col">Сорт</th><th scope="col">Трапеция</th>
    <th scope="col">Значение COA</th><th scope="col">Вклад</th></tr></thead>
    <tbody>${rows.map((row) => `<tr><th scope="row">${escapeHTML(labelById.get(row.plantId))}</th>
      <td>(${row.aggregated.map(text).join("; ")})</td><td>${text(row.crisp)}</td><td>${text(row.loss)}</td></tr>`).join("")}</tbody></table></div>`;
}

function renderSensitivity() {
  document.querySelectorAll("[data-sensitivity]").forEach((button) => {
    button.setAttribute("aria-pressed", String(button.dataset.sensitivity === state.sensitivity));
  });
  const examples = fixtures.sensitivity?.[state.sensitivity] ?? [];
  if (!examples.length) {
    element("sensitivity-content").innerHTML = `<p>На этом экране можно будет сравнить ${state.sensitivity === "strategy" ? "результаты при v = 0, 0,5 и 1" : "результаты при разных весах критериев"}.</p>`;
    return;
  }
  element("sensitivity-content").innerHTML = `<div class="scroll-table"><table>
    <thead><tr><th scope="col">Сценарий</th><th scope="col">Первое место по Q</th><th scope="col">Компромисс</th></tr></thead>
    <tbody>${examples.map((example) => `<tr><th scope="row">${escapeHTML(example.label)}</th>
    <td>${escapeHTML(labelById.get(example.ranking[0]))}</td>
    <td>${example.compromise.map((id) => escapeHTML(labelById.get(id))).join(", ")}</td></tr>`).join("")}</tbody></table></div>`;
}

function route(scroll = true) {
  const hash = location.hash.slice(1);
  if (hash === "main") return;
  const next = Object.hasOwn(screenNames, hash) ? hash : "catalog";
  const old = state.screen;
  state.screen = next;
  document.querySelectorAll("[data-screen]").forEach((screen) => { screen.hidden = screen.dataset.screen !== next; });
  document.querySelectorAll("[data-nav]").forEach((link) => {
    if (link.dataset.nav === (next === "catalog" ? "catalog" : "wizard")) link.setAttribute("aria-current", "page");
    else link.removeAttribute("aria-current");
  });
  document.title = `PlantSelect — ${screenNames[next]}`;
  if (next === "catalog") renderCatalog();
  if (next === "wizard") showStep(state.step);
  if (next === "result") renderResult();
  if (next === "compare") renderComparison();
  if (next === "trace") renderTrace();
  if (next === "sensitivity") renderSensitivity();
  if (scroll && old !== next) {
    document.querySelector(`[data-screen="${next}"] h1`).focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
}

document.addEventListener("click", (event) => {
  const button = event.target.closest("button, a");
  if (!button) return;
  if (button.dataset.filter) {
    state.filter = button.dataset.filter;
    renderCatalog();
  }
  if (button.dataset.plant) openPlant(plantById.get(button.dataset.plant), button);
  if (button.dataset.step !== undefined) showStep(Number(button.dataset.step), true);
  if (button.dataset.sensitivity) {
    state.sensitivity = button.dataset.sensitivity;
    renderSensitivity();
  }
  if (button.dataset.remove) {
    state.selected.delete(button.dataset.remove);
    renderComparison();
    element("comparison-content").querySelector("button, a")?.focus();
  }
  if (button.hasAttribute("data-close-dialog")) element("plant-dialog").close();
  if (button.id === "open-compare" && state.selected.size < 2) event.preventDefault();
});
document.addEventListener("change", (event) => {
  if (event.target.dataset.compare) {
    const id = event.target.dataset.compare;
    if (event.target.checked) state.selected.add(id);
    else state.selected.delete(id);
    updateComparisonState();
  }
});
element("catalog-search").addEventListener("input", (event) => {
  state.search = event.target.value;
  renderCatalog();
});
element("clear-catalog").addEventListener("click", () => {
  state.search = "";
  state.filter = "all";
  element("catalog-search").value = "";
  renderCatalog();
  element("catalog-search").focus();
});
element("step-back").addEventListener("click", () => showStep(state.step - 1, true));
element("trace-criterion").addEventListener("change", renderTrace);
form.addEventListener("submit", advanceWizard);
form.addEventListener("input", renderSummary);
window.addEventListener("hashchange", route);
setupWeights();
route(false);
