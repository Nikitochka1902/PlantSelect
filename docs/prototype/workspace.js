(function workspace() {
  "use strict";

  const view = document.querySelector("#workspace-view");
  const modal = document.querySelector("#workspace-dialog");
  const dialogContent = document.querySelector("#dialog-content");
  const primaryAction = document.querySelector("#primary-action");
  const toast = document.querySelector("#toast");
  const sessionLink = document.querySelector("#session-link");
  const plantingCategory = "Гортензии метельчатые";
  const demoSource = "DEMO · вымышленные условия питомника, версия 1";
  const sampleEmail = "demo@example.org";
  const rubles = new Intl.NumberFormat("ru-RU", { style: "currency", currency: "RUB", maximumFractionDigits: 0 });
  const decimal = new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 2 });
  const dates = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "long", year: "numeric" });

  const state = {
    sequence: 10,
    screen: "gardens",
    session: false,
    email: "",
    registrations: new Set([sampleEmail]),
    historyFilter: "all",
    expertFilter: "all",
    adminFilter: "all",
    gardens: [
      { id: 1, name: "Сад у террасы", temperature: -20, light: "Полутень", soil: "Суглинок", ph: 6, moisture: "Умеренная" },
      { id: 2, name: "Северная сторона", temperature: -25, light: "Тень", soil: "Глина", ph: 6.5, moisture: "Влажная", width: 1.5 },
    ],
    preferences: [
      { id: 3, name: "Цветение у террасы", garden: 1, budget: 2000, stock: true, winter: true, price: "H", decorative: "VH", care: "MH" },
    ],
    runs: [
      { id: 4, title: "Сад у террасы", date: new Date("2026-12-15T12:15:00Z"), budget: 2000, status: "RANKED", source: "Первичный подбор" },
      { id: 5, title: "Северная сторона", date: new Date("2026-12-14T12:15:00Z"), budget: 900, status: "EMPTY", source: "Первичный подбор" },
    ],
    reviews: [
      { id: 6, plant: "Limelight", criterion: "Декоративность", revisions: [
        { term: "G", source: demoSource, comment: "Выразительная форма соцветий в образце карточки.", date: "14 декабря 2026 г." },
        { term: "VG", source: demoSource, comment: "После сравнения с другими образцами оценка повышена.", date: "15 декабря 2026 г." },
      ] },
      { id: 7, plant: "Polar Bear", criterion: "Сложность ухода", revisions: [] },
      { id: 8, plant: "Bobo", criterion: "Устойчивость к болезням", revisions: [] },
    ],
    plants: [
      { id: 6, cultivar: "Limelight", species: "Hydrangea paniculata", status: "ACTIVE", low: 1.5, high: 2.5, source: demoSource },
      { id: 7, cultivar: "Polar Bear", species: "Hydrangea paniculata", status: "ACTIVE", low: 1.4, high: 1.9, source: demoSource },
      { id: 8, cultivar: "Bobo", species: "Hydrangea paniculata", status: "DRAFT", low: 0.6, high: 1, source: demoSource },
    ],
  };

  const pages = {
    gardens: { title: "Мои участки", description: "Сохраните условия участка и используйте их в следующем подборе.", action: ["create-garden", "Добавить участок"] },
    preferences: { title: "Мои предпочтения", description: "Сохраните бюджет, ограничения и важность критериев для участка.", action: ["create-preference", "Создать пресет"] },
    history: { title: "История подборов", description: "Откройте расчёт или посмотрите, как запускается его повтор." },
    expert: { title: "Панель эксперта", description: "Заполняйте критерии своей панели и просматривайте историю изменений." },
    admin: { title: "Управление каталогом", description: "Сохраняйте черновики, редактируйте характеристики и публикуйте сорта.", action: ["create-plant", "Добавить сорт"] },
    login: { title: "Вход в PlantSelect", description: "Откройте кабинет с демонстрационной учётной записью." },
    register: { title: "Создание аккаунта", description: "Пройдите пробную регистрацию и перейдите ко входу." },
  };

  const stockStatuses = {
    ACTIVE: ["Опубликован", ""],
    DRAFT: ["Черновик", "waiting"],
    ARCHIVED: ["В архиве", "muted"],
  };
  const runStatuses = {
    RANKED: ["Есть рекомендации", ""],
    SINGLE: ["Подошёл один сорт", ""],
    EMPTY: ["Ничего не подошло", "waiting"],
  };
  const weightOptions = [
    ["", "По умолчанию"], ["0", "Не учитывать"], ["VL", "Очень низкая"], ["L", "Низкая"],
    ["ML", "Ниже средней"], ["M", "Средняя"], ["MH", "Выше средней"], ["H", "Высокая"], ["VH", "Очень высокая"],
  ];
  const assessmentOptions = [
    ["", "Выберите термин"], ["VP", "Очень низкая"], ["P", "Низкая"], ["MP", "Ниже средней"],
    ["F", "Средняя"], ["MG", "Выше средней"], ["G", "Высокая"], ["VG", "Очень высокая"],
  ];

  const escape = value => String(value ?? "").replace(/[&<>"']/g, symbol => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;",
  })[symbol]);
  const button = (action, label, id = "", modifier = "") => {
    const classes = ["button", modifier].filter(Boolean).join(" ");
    return `<button type="button" class="${classes}" data-action="${action}" data-id="${escape(id)}">${escape(label)}</button>`;
  };
  const pill = ([label, type]) => `<span class="status${type ? " status-" + type : ""}">${label}</span>`;
  const pair = (key, value) => `<div><dt>${escape(key)}</dt><dd>${escape(value)}</dd></div>`;
  const option = (value, label, selected) => `<option value="${escape(value)}"${String(value) === String(selected) ? " selected" : ""}>${escape(label)}</option>`;
  const select = (name, label, values, selected, modifier = "", required = false) => `
    <label class="field ${modifier}">${escape(label)}
      <select name="${name}"${required ? " required" : ""}>
        ${values.map(value => Array.isArray(value) ? option(...value, selected) : option(value, value, selected)).join("")}
      </select>
    </label>`;
  const input = (name, label, value = "", attributes = "", modifier = "") => `
    <label class="field ${modifier}">${escape(label)}
      <input name="${name}" value="${escape(value)}" ${attributes}>
    </label>`;
  const textarea = (name, label, value = "", required = false) => `
    <label class="field field-wide">${escape(label)}
      <textarea name="${name}" rows="3" maxlength="400"${required ? " required" : ""}>${escape(value)}</textarea>
    </label>`;
  const check = (name, label, enabled) => `
    <label class="checkbox-label"><input type="checkbox" name="${name}"${enabled ? " checked" : ""}>${escape(label)}</label>`;
  const footer = (text = "Сохранить") => `
    <p class="form-error" role="alert"></p>
    <div class="form-actions"><button type="submit" class="button button-primary">${escape(text)}</button>
    <button type="button" class="button button-outline" data-action="close">Отмена</button></div>`;
  const empty = (title, text, action = "") => `<article class="card empty card-feature"><h2>${title}</h2><p>${text}</p>${action}</article>`;
  const toggle = (group, value, selected, label) => `
    <button type="button" class="button button-outline" data-filter="${group}" data-value="${value}"
      aria-pressed="${value === selected}">${label}</button>`;

  function currentScreen() {
    const route = location.hash.slice(1);
    return Object.hasOwn(pages, route) ? route : "gardens";
  }

  function activeGardens() {
    return state.gardens.filter(garden => !garden.archived);
  }

  function renderGardens() {
    const gardens = activeGardens();
    const cards = gardens.map(garden => `
      <article class="card">
        <h2>${escape(garden.name)}</h2>
        <dl class="data-list">
          ${pair("Зимний минимум", garden.temperature === "" ? "Не указан" : `${decimal.format(garden.temperature)} °C`)}
          ${pair("Освещённость", garden.light || "Не указана")}
          ${pair("Тип почвы", garden.soil || "Не указан")}
          ${pair("Кислотность", garden.ph === "" ? "Не указана" : `${decimal.format(garden.ph)} pH`)}
        </dl>
        <div class="card-actions">
          ${button("edit-garden", "Редактировать", garden.id, "button-outline")}
          ${button("archive-garden", "В архив", garden.id, "button-outline")}
        </div>
      </article>`).join("");
    return `<div class="collection">${cards || empty(
      "Участков пока нет", "Добавьте условия участка, чтобы создать для него пресет.",
      button("create-garden", "Добавить участок", "", "button-primary"),
    )}</div>`;
  }

  function renderPreferences() {
    const gardens = activeGardens();
    const preferences = state.preferences.filter(item => !item.archived && gardens.some(garden => garden.id === item.garden));
    const cards = preferences.map(item => {
      const garden = gardens.find(garden => garden.id === item.garden);
      const priorities = [["Стоимость", item.price], ["Декоративность", item.decorative], ["Уход", item.care]];
      return `<article class="card">
        <div class="card-body"><h2>${escape(item.name)}</h2><p>${escape(garden.name)} · C3-Y2</p></div>
        <dl class="data-list">
          ${pair("Бюджет", item.budget === "" ? "Без ограничения" : rubles.format(item.budget))}
          ${pair("Наличие", item.stock ? "Только в наличии" : "Любое")}
          ${priorities.map(([label, code]) => pair(label, weightOptions.find(([value]) => value === code)[1])).join("")}
        </dl>
        <div class="card-actions">
          ${button("edit-preference", "Редактировать", item.id, "button-outline")}
          ${button("archive-preference", "В архив", item.id, "button-outline")}
        </div>
      </article>`;
    }).join("");
    return `<div class="collection">${cards || empty(
      "Пресетов пока нет", "Создайте участок и сохраните для него предпочтения.",
      gardens.length ? button("create-preference", "Создать пресет", "", "button-primary")
        : `<a class="button button-primary" href="#gardens">Открыть участки</a>`,
    )}</div>`;
  }

  function renderHistory() {
    const runs = state.runs.filter(run => state.historyFilter === "all" || run.status === state.historyFilter);
    const rows = [...runs].sort((a, b) => b.date - a.date || b.id - a.id).map(run => `
      <tr>
        <td><strong>${escape(run.title)}</strong><br><span class="meta">${escape(run.source)}</span></td>
        <td>${dates.format(run.date)}</td>
        <td>${pill(runStatuses[run.status])}</td>
        <td>${button("open-run", "Открыть", run.id, "button-outline")}</td>
      </tr>`).join("");
    return `
      <div class="toggle-row" aria-label="Исход подбора">
        ${toggle("history", "all", state.historyFilter, "Все")}
        ${toggle("history", "RANKED", state.historyFilter, "Есть рекомендации")}
        ${toggle("history", "EMPTY", state.historyFilter, "Без результата")}
      </div>
      ${rows ? `<div class="card table-wrap"><table class="record-table">
        <caption class="sr-only">Сохранённые подборы</caption>
        <thead><tr><th scope="col">Подбор</th><th scope="col">Дата</th><th scope="col">Исход</th><th scope="col">Результат</th></tr></thead>
        <tbody>${rows}</tbody>
      </table></div>` : empty("Нет подборов", "Выберите другой фильтр или начните новый подбор.", `<a class="button button-primary" href="index.html#wizard">Начать подбор</a>`)}
    `;
  }

  function renderExpert() {
    const completed = state.reviews.filter(item => item.revisions.length).length;
    const reviews = state.reviews.filter(item => state.expertFilter === "all" || !item.revisions.length);
    return `
      <div class="notice"><span>Панель DEMO · Гортензии метельчатые</span><strong>Заполнено ${completed} из ${state.reviews.length}</strong></div>
      <div class="toggle-row" aria-label="Заполненность">
        ${toggle("expert", "all", state.expertFilter, "Все критерии")}
        ${toggle("expert", "pending", state.expertFilter, "Требуют оценки")}
      </div>
      <div class="collection">${reviews.map(item => {
        const last = item.revisions.at(-1);
        return `<article class="card">
          <div class="cards-line"><h2>${escape(item.plant)}</h2>
            ${pill(last ? ["Оценено", ""] : ["Ожидает оценки", "waiting"])}</div>
          <div class="card-body"><p>${escape(item.criterion)}</p>
            ${last ? `<p class="meta">Термин ${escape(last.term)} · Ревизия ${item.revisions.length}</p>` : ""}</div>
          <div class="card-actions">
            ${button("edit-review", last ? "Пересмотреть" : "Оценить", item.id, "button-outline")}
            ${last ? button("review-revisions", "Ревизии", item.id, "button-outline") : ""}
          </div>
        </article>`;
      }).join("") || empty("Очередь заполнена", "Все критерии в этой панели оценены.")}</div>`;
  }

  function renderAdmin() {
    const plants = state.plants.filter(plant => state.adminFilter === "all" || plant.status === state.adminFilter);
    const rows = plants.map(plant => `
      <tr>
        <td><strong>${escape(plant.cultivar)}</strong><br><span class="meta"><i>${escape(plant.species)}</i></span></td>
        <td>${pill(stockStatuses[plant.status])}</td>
        <td>${plant.low === "" ? "Не указана" : `${decimal.format(plant.low)}–${decimal.format(plant.high)} м`}</td>
        <td>${button("edit-plant", "Редактировать", plant.id, "button-outline")}</td>
      </tr>`).join("");
    return `
      <div class="toggle-row" aria-label="Статус сорта">
        ${toggle("admin", "all", state.adminFilter, "Все сорта")}
        ${toggle("admin", "DRAFT", state.adminFilter, "Черновики")}
        ${toggle("admin", "ACTIVE", state.adminFilter, "Опубликованные")}
        ${toggle("admin", "ARCHIVED", state.adminFilter, "Архив")}
      </div>
      ${rows ? `<div class="card table-wrap"><table class="record-table">
        <caption class="sr-only">Записи каталога</caption>
        <thead><tr><th scope="col">Сорт</th><th scope="col">Статус</th><th scope="col">Высота</th><th scope="col">Действие</th></tr></thead>
        <tbody>${rows}</tbody>
      </table></div>` : empty("Нет сортов с таким статусом", "Выберите другой статус или добавьте черновик.", button("create-plant", "Добавить сорт", "", "button-primary"))}`;
  }

  function renderAuth(mode) {
    const registering = mode === "register";
    return `<form class="card form-card" data-form="${mode}">
      <div class="notice">Демонстрационная форма. Используйте вымышленные данные.</div>
      ${input("email", "Электронная почта", state.email, 'type="email" placeholder="demo@example.org" autocomplete="off" required maxlength="160"')}
      ${input("password", "Пароль", "", 'type="password" minlength="12" maxlength="128" autocomplete="off" required aria-describedby="password-hint"')}
      <p class="meta" id="password-hint">Минимум 12 символов.</p>
      ${check("show-password", "Показать пароль", false)}
      <p class="form-error" role="alert"></p>
      <div class="form-actions">
        <button type="submit" class="button button-primary">${registering ? "Создать аккаунт" : "Войти"}</button>
        ${registering ? "" : button("fill-demo-login", "Заполнить пример", "", "button-outline")}
      </div>
      <div class="auth-links"><p>${registering ? "Уже есть аккаунт?" : "Первый раз здесь?"}</p>
        <a href="${registering ? "#login" : "#register"}">${registering ? "Войти" : "Создать аккаунт"}</a></div>
    </form>`;
  }

  const renderers = {
    gardens: renderGardens, preferences: renderPreferences, history: renderHistory,
    expert: renderExpert, admin: renderAdmin, login: renderAuth, register: renderAuth,
  };

  function render({ focus = false } = {}) {
    const page = pages[state.screen];
    const title = document.querySelector("#page-title");
    title.textContent = page.title;
    document.title = `${page.title} — PlantSelect`;
    document.querySelector("#page-description").textContent = page.description;
    primaryAction.innerHTML = page.action ? button(...page.action, "", "button-primary") : "";
    sessionLink.textContent = state.session ? "Выйти" : "Войти";
    sessionLink.href = state.session ? "#gardens" : "#login";
    for (const link of document.querySelectorAll("[data-screen]")) {
      if (link.dataset.screen === state.screen) link.setAttribute("aria-current", "page");
      else link.removeAttribute("aria-current");
    }
    view.innerHTML = renderers[state.screen](state.screen);
    if (focus) title.focus();
  }

  function route() {
    if (location.hash === "#workspace-main") return;
    state.screen = currentScreen();
    if (modal.open) modal.close();
    render({ focus: true });
  }

  let toastTimer;
  function notify(message) {
    clearTimeout(toastTimer);
    toast.textContent = message;
    toastTimer = setTimeout(() => { toast.textContent = ""; }, 4500);
  }

  function dialog(title, intro, content) {
    dialogContent.innerHTML = `<h2 id="dialog-title" tabindex="-1">${escape(title)}</h2>
      ${intro ? `<p class="dialog-lead">${escape(intro)}</p>` : ""}${content}`;
    if (!modal.open) modal.showModal();
    (dialogContent.querySelector('input:not([type="checkbox"]), select') || document.querySelector("#dialog-title")).focus();
  }

  function record(collection, id) {
    return state[collection].find(item => item.id === Number(id));
  }

  function gardenEditor(id) {
    const item = record("gardens", id) || {};
    const choose = (name, label, values) => select(name, label, [["", "Не указано"], ...values], item[name] ?? "");
    dialog(id ? "Редактировать участок" : "Новый участок", "",
      `<form data-form="garden" data-id="${escape(id)}">
        <div class="form-grid">
          ${input("name", "Название участка", item.name, 'required maxlength="100"', "field-wide")}
          ${input("temperature", "Зимний минимум, °C", item.temperature, 'type="number" min="-80" max="20" step="0.1"')}
          ${choose("light", "Освещённость", ["Солнце", "Полутень", "Тень"])}
          ${choose("soil", "Тип почвы", ["Суглинок", "Глина", "Песок"])}
          ${input("ph", "Кислотность, pH", item.ph, 'type="number" min="0" max="14" step="0.1"')}
          ${choose("moisture", "Влажность", ["Умеренная", "Влажная", "Сухая"])}
          ${input("width", "Допустимая ширина, м", item.width, 'type="number" min="0.01" step="0.01" max="99999"')}
          ${input("height", "Допустимая высота, м", item.height, 'type="number" min="0.01" step="0.01" max="99999"')}
          ${input("area", "Доступная площадь, м²", item.area, 'type="number" min="0.01" step="0.01"')}
        </div>${footer()}
      </form>`);
  }

  function preferenceEditor(id) {
    const gardens = activeGardens();
    if (!gardens.length) {
      dialog("Сначала нужен участок", "Создайте участок, чтобы сохранить пресет.",
        `${button("create-garden", "Добавить участок", "", "button-primary")}`);
      return;
    }
    const item = record("preferences", id) || { garden: gardens[0].id, stock: true, winter: true };
    dialog(id ? "Редактировать пресет" : "Новый пресет", "Набор DEMO · Контейнер 3 л · Возраст 2 года",
      `<form data-form="preference" data-id="${escape(id)}">
        <div class="form-grid">
          ${input("name", "Название пресета", item.name, 'required maxlength="100"', "field-wide")}
          ${id ? `<div><p class="meta">Участок</p><strong>${escape(gardens.find(garden => garden.id === item.garden).name)}</strong></div>`
            : select("garden", "Участок", gardens.map(garden => [garden.id, garden.name]), item.garden)}
          ${input("budget", "Бюджет, ₽", item.budget, 'type="number" min="0" step="1" max="9999999"')}
          ${check("stock", "Только в наличии", item.stock)}
          ${check("winter", "Проверять зимний минимум", item.winter)}
        </div>
        <fieldset class="fieldset">
          <legend>Важность критериев</legend>
          <div class="form-grid">
            ${select("price", "Стоимость", weightOptions, item.price ?? "")}
            ${select("decorative", "Декоративность", weightOptions, item.decorative ?? "")}
            ${select("care", "Сложность ухода", weightOptions, item.care ?? "")}
          </div>
        </fieldset>${footer()}
      </form>`);
  }

  function archivePrompt(collection, id) {
    const item = record(collection, id);
    const garden = collection === "gardens";
    dialog(`Архивировать «${item.name}»?`, garden ? "Связанные пресеты тоже исчезнут из списка." : "Пресет исчезнет из списка. Сохранённые результаты будут доступны в истории.",
      `<div class="form-actions">${button(garden ? "confirm-garden" : "confirm-preference", "Архивировать", id, "button-danger")}
        ${button("close", "Отмена", "", "button-outline")}</div>`);
  }

  function runDetail(id) {
    const run = record("runs", id);
    const result = run.status === "EMPTY"
      ? `<a class="button button-outline" href="index.html#wizard">Изменить параметры</a>`
      : `<a class="button button-outline" href="index.html#result">Открыть пример результата</a>`;
    dialog(run.title, `${dates.format(run.date)} · ${run.source}`, `
      <dl class="data-list">
        ${pair("Исход", runStatuses[run.status][0])}
        ${pair("Бюджет", rubles.format(run.budget))}
      </dl>
      <div class="form-actions">${result}</div>
      <div class="form-actions">
        ${button("repeat-snapshot", "Повторить по снимку", id, "button-primary")}
        ${button("repeat-live", "Повторить с актуальными данными", id, "button-outline")}
      </div>`);
  }

  function reviewEditor(id) {
    const item = record("reviews", id);
    const last = item.revisions.at(-1) || {};
    dialog(`${item.plant} · Оценка`, `${item.criterion} · Панель DEMO`,
      `<form data-form="review" data-id="${id}">
        <div class="form-grid">
          ${select("term", "Термин шкалы", assessmentOptions, last.term ?? "", "field-wide", true)}
          ${input("source", "Источник", last.source ?? demoSource, 'required maxlength="160"', "field-wide")}
          ${textarea("comment", "Обоснование", last.comment, true)}
        </div>${footer("Сохранить ревизию")}
      </form>`);
  }

  function reviewHistory(id) {
    const item = record("reviews", id);
    dialog(`${item.plant} · Ревизии`, item.criterion, `<ol class="revision-list">
      ${item.revisions.map(revision => `<li>
        <strong>${escape(revision.term)}</strong> · <span class="meta">${escape(revision.date)}</span>
        <p>${escape(revision.comment)}</p><p class="meta">${escape(revision.source)}</p></li>`).join("")}
    </ol>`);
  }

  function plantEditor(id) {
    const item = record("plants", id) || { species: "Hydrangea paniculata", status: "DRAFT" };
    dialog(id ? "Карточка сорта" : "Новый сорт", plantingCategory,
      `<form data-form="plant" data-id="${escape(id)}">
        <div class="form-grid">
          ${input("cultivar", "Название сорта", item.cultivar, 'required maxlength="100"')}
          ${input("species", "Ботанический вид", item.species, 'required maxlength="100"')}
          ${input("low", "Мин. высота взрослого растения, м", item.low, 'type="number" min="0.1" max="20" step="0.1"')}
          ${input("high", "Макс. высота взрослого растения, м", item.high, 'type="number" min="0.1" max="20" step="0.1"')}
          ${input("source", "Источник характеристик", item.source ?? demoSource, 'required maxlength="160"', "field-wide")}
          ${id ? select("status", "Статус", Object.entries(stockStatuses).map(([code, [label]]) => [code, label]), item.status) : ""}
        </div>${footer(id ? "Сохранить изменения" : "Сохранить черновик")}
      </form>`);
  }

  function finishDialog(message) {
    modal.close();
    render();
    const landing = primaryAction.querySelector("button") || document.querySelector("#page-title");
    landing.focus();
    notify(message);
  }

  const actions = {
    "create-garden": () => gardenEditor(""),
    "edit-garden": gardenEditor,
    "archive-garden": id => archivePrompt("gardens", id),
    "confirm-garden": id => {
      record("gardens", id).archived = true;
      finishDialog("Участок перемещён в архив.");
    },
    "create-preference": () => preferenceEditor(""),
    "edit-preference": preferenceEditor,
    "archive-preference": id => archivePrompt("preferences", id),
    "confirm-preference": id => {
      record("preferences", id).archived = true;
      finishDialog("Пресет перемещён в архив.");
    },
    "open-run": runDetail,
    "repeat-snapshot": id => duplicateRun(id, "По снимку"),
    "repeat-live": id => duplicateRun(id, "С актуальными данными"),
    "edit-review": reviewEditor,
    "review-revisions": reviewHistory,
    "create-plant": () => plantEditor(""),
    "edit-plant": plantEditor,
    "close": () => modal.close(),
    "fill-demo-login": () => {
      const form = view.querySelector("form");
      form.elements.email.value = sampleEmail;
      form.elements.password.value = "plantselect-demo";
      form.elements.email.focus();
    },
  };

  function duplicateRun(id, source) {
    const item = record("runs", id);
    state.runs.push({ ...item, id: ++state.sequence, date: new Date(), source });
    state.historyFilter = "all";
    finishDialog("Демонстрационный повтор появился в истории.");
  }

  function formError(form, message, field) {
    form.querySelector(".form-error").textContent = message;
    if (field) {
      form.elements[field].setAttribute("aria-invalid", "true");
      form.elements[field].focus();
    }
  }

  function valueOf(form, name) {
    return form.elements[name].value.trim();
  }

  function readValues(form, names) {
    return Object.fromEntries(names.map(name => [name, valueOf(form, name)]));
  }

  function saveRecord(collection, id, fields) {
    const existing = record(collection, id);
    if (existing) Object.assign(existing, fields);
    else state[collection].push({ id: ++state.sequence, ...fields });
  }

  const submissions = {
    garden(form) {
      const fields = readValues(form, ["name", "temperature", "light", "soil", "ph", "moisture", "width", "height", "area"]);
      if (fields.name.length < 1) return formError(form, "Укажите название участка.", "name");
      saveRecord("gardens", form.dataset.id, fields);
      if (state.screen !== "gardens") location.hash = "gardens";
      finishDialog("Участок сохранён.");
    },
    preference(form) {
      const fields = readValues(form, ["name", "budget", "price", "decorative", "care"]);
      if (!fields.name) return formError(form, "Укажите название пресета.", "name");
      fields.garden = form.elements.garden ? Number(valueOf(form, "garden"))
        : record("preferences", form.dataset.id).garden;
      fields.stock = form.elements.stock.checked;
      fields.winter = form.elements.winter.checked;
      const duplicate = state.preferences.some(item => !item.archived && item.id !== Number(form.dataset.id)
        && fields.garden === item.garden && item.name.toLocaleLowerCase("ru") === fields.name.toLocaleLowerCase("ru"));
      if (duplicate) return formError(form, "На этом участке уже есть пресет с таким названием.", "name");
      saveRecord("preferences", form.dataset.id, fields);
      finishDialog("Пресет сохранён.");
    },
    review(form) {
      const fields = readValues(form, ["term", "source", "comment"]);
      const incomplete = Object.keys(fields).find(field => !fields[field]);
      if (incomplete) return formError(form, "Укажите оценку, источник и обоснование.", incomplete);
      const item = record("reviews", form.dataset.id);
      item.revisions.push({ ...fields, date: dates.format(new Date()) });
      finishDialog("Новая ревизия оценки сохранена.");
    },
    plant(form) {
      const id = form.dataset.id;
      const fields = readValues(form, ["cultivar", "species", "low", "high", "source"]);
      const incomplete = ["cultivar", "species", "source"].find(field => !fields[field]);
      if (incomplete) return formError(form, "Заполните название, вид и источник.", incomplete);
      if (Boolean(fields.low) !== Boolean(fields.high) || (fields.low && Number(fields.low) > Number(fields.high))) {
        return formError(form, "Укажите обе границы в порядке возрастания.", "low");
      }
      const duplicate = state.plants.some(item => item.id !== Number(id)
        && item.cultivar.toLowerCase() === fields.cultivar.toLowerCase()
        && item.species.toLowerCase() === fields.species.toLowerCase());
      if (duplicate) return formError(form, "Эта запись уже есть в каталоге.", "cultivar");
      fields.status = id ? valueOf(form, "status") : "DRAFT";
      saveRecord("plants", id, fields);
      state.adminFilter = "all";
      finishDialog(id ? "Карточка сорта обновлена." : "Черновик сорта сохранён.");
    },
    login(form) {
      const email = valueOf(form, "email").toLowerCase();
      state.email = email;
      if (!state.registrations.has(email)) return formError(form, "Проверьте почту или заполните пример.", "email");
      state.session = true;
      location.hash = "gardens";
      notify("Демонстрационный вход выполнен.");
    },
    register(form) {
      const email = valueOf(form, "email").toLowerCase();
      state.email = email;
      if (state.registrations.has(email)) return formError(form, "Такая демонстрационная запись уже существует. Откройте вход.", "email");
      state.registrations.add(email);
      location.hash = "login";
      notify("Аккаунт создан для этой демонстрации.");
    },
  };

  window.addEventListener("hashchange", route);
  document.addEventListener("click", event => {
    const element = event.target.closest("[data-action], [data-filter]");
    if (!element) return;
    if (element.dataset.filter) {
      state[`${element.dataset.filter}Filter`] = element.dataset.value;
      render();
      const selected = view.querySelector('[aria-pressed="true"]');
      if (selected) selected.focus();
      return;
    }
    actions[element.dataset.action](element.dataset.id);
  });

  sessionLink.addEventListener("click", event => {
    if (!state.session) return;
    event.preventDefault();
    state.session = false;
    location.hash = "login";
    notify("Вы вышли из демонстрационного кабинета.");
  });

  document.addEventListener("input", event => {
    const form = event.target.closest("form[data-form]");
    if (!form) return;
    event.target.removeAttribute("aria-invalid");
    form.querySelector(".form-error").textContent = "";
    if (event.target.name === "show-password") {
      form.elements.password.type = event.target.checked ? "text" : "password";
    }
  });

  document.addEventListener("submit", event => {
    const form = event.target;
    if (!form.dataset.form) return;
    event.preventDefault();
    submissions[form.dataset.form](form);
  });

  state.screen = currentScreen();
  render();
})();
