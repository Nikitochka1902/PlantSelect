import { useState } from "react";
import { api, displaySource } from "./api";
import {
  ArchiveButton, ErrorNotice, Feedback, FormShell, ResourceStatus, formText, formatMoney,
  optionalText, plantLabel, roleNames, useAction, useRows, useSets,
} from "./workspaceShared";
import type { Category, PlantRow, Role, Scale, WorkspaceUser } from "./workspaceShared";

const tabs = [
  ["plants", "Сорта"], ["categories", "Категории"], ["users", "Роли пользователей"], ["sets", "Наборы критериев"],
] as const;
type AdminTab = typeof tabs[number][0];
const statusNames: Record<PlantRow["status"], string> = {
  DRAFT: "Черновик", ACTIVE: "Опубликован", ARCHIVED: "В архиве",
};
type Offer = {
  id?: string; sku: string; classCode: string; containerL: string; ageGroup: string; price: string;
  available: boolean; observedAt: string; source: string;
};
type CharacteristicKey = "heightMin" | "heightMax" | "widthMin" | "widthMax" | "winterLow" | "winterHigh" |
  "bloomDaysLow" | "bloomDaysHigh" | "effectYearsLow" | "effectYearsHigh";
type Characteristics = Partial<Record<CharacteristicKey, string | number | null>> & {
  source: string; observedAt: string; siteConstraints?: Record<string, unknown> | null;
};
type PlantDetail = PlantRow & { characteristics: Characteristics | null; offers: Offer[] };
type UserRecord = WorkspaceUser & { version: number };
const formatDateField = (date: string) => date.slice(0, 10);

function dateValue(value: string) {
  return value + "T12:00:00Z";
}

function cleanSku(sku: string) {
  return sku.replace(/^demo[-_ ]+/i, "");
}

export default function AdminWorkspace({ user }: { user: WorkspaceUser }) {
  const [tab, setTab] = useState<AdminTab>("plants");
  return <>
    <div className="workspace-subnav" aria-label="Административные разделы">
      {tabs.map(([value, name]) => <button key={value} type="button" className="button button-outline"
        aria-pressed={tab === value} onClick={() => setTab(value)}>{name}</button>)}
    </div>
    {tab === "plants" && <PlantAdmin />}
    {tab === "categories" && <CategoryAdmin />}
    {tab === "users" && <RoleAdmin user={user} />}
    {tab === "sets" && <SetAdmin />}
  </>;
}

function PlantAdmin() {
  const rows = useRows<PlantRow>("/admin/plants");
  const categories = useRows<Category>("/categories");
  const [editing, setEditing] = useState<PlantDetail | "new" | null>(null);
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("");
  const action = useAction();
  const search = query.trim().toLocaleLowerCase("ru");
  const visible = rows.value?.filter((row) =>
    (!status || row.status === status) &&
    (plantLabel(row) + " " + row.cultivar + " " + row.species).toLocaleLowerCase("ru").includes(search));
  function patch(item: PlantDetail, values: object, success: string) {
    void action.run(async () => {
      const updated = await api<PlantDetail>("/plants/" + item.id, {
        method: "PATCH", body: { expectedVersion: item.version, ...values },
      });
      setEditing(updated);
      rows.refresh();
    }, success);
  }
  return <>
    <div className="workspace-section-heading">
      <h2>Сорта каталога</h2>
      <button className="button button-forest" type="button" disabled={action.busy || !categories.value?.length}
        onClick={() => setEditing("new")}>Добавить сорт</button>
    </div>
    <ResourceStatus state={rows} /><ResourceStatus state={categories} /><Feedback action={action} />
    {editing === "new" && categories.value && <FormShell title="Новый сорт" busy={action.busy}
      cancel={() => setEditing(null)} submit="Создать черновик" onSubmit={(data) => void action.run(async () => {
        const created = await api<PlantDetail>("/plants", { method: "POST", body: {
          species: formText(data, "species"), cultivar: formText(data, "cultivar"), categoryId: formText(data, "categoryId"),
          tradeName: optionalText(data, "tradeName"), source: formText(data, "source"),
        } });
        setEditing(created);
        rows.refresh();
      }, "Черновик создан.")}>
      <div className="fields workspace-fields">
        <label>Категория<select name="categoryId" required defaultValue={categories.value[0]?.id ?? ""}>
          <option value="">Выберите категорию</option>
          {categories.value.map((category) => <option value={category.id} key={category.id}>{category.name}</option>)}
        </select></label>
        <label>Вид<input name="species" maxLength={160} required defaultValue="Hydrangea paniculata" /></label>
        <label>Название сорта<input name="cultivar" maxLength={160} required /></label>
        <label>Торговое название<input name="tradeName" maxLength={160} /></label>
        <label className="workspace-full-field">Источник<input name="source" maxLength={1500} required /></label>
      </div>
    </FormShell>}
    {editing && editing !== "new" && <PlantEditor key={editing.id + editing.version} item={editing} busy={action.busy}
      cancel={() => setEditing(null)} save={(values) => patch(editing, values, "Карточка сохранена.")}
      changeStatus={(next) => patch(editing, { status: next }, next === "ACTIVE" ? "Сорт опубликован." : "Сорт перемещён в архив.")} />}
    <div className="workspace-filters">
      <label>Поиск сорта<input type="search" value={query} onChange={(event) => setQuery(event.target.value)} /></label>
      <label>Статус<select value={status} onChange={(event) => setStatus(event.target.value)}>
        <option value="">Все статусы</option>
        {Object.entries(statusNames).map(([key, name]) => <option key={key} value={key}>{name}</option>)}
      </select></label>
    </div>
    {visible?.length === 0 && <p className="notice">Сорта с такими параметрами отсутствуют.</p>}
    <div className="workspace-list">{visible?.map((row) => <article className="panel workspace-list-item" key={row.id}>
      <div><h3>{plantLabel(row)}</h3><p>{row.species} · {statusNames[row.status]}</p></div>
      <button className="button button-outline" type="button" disabled={action.busy} onClick={() => void action.run(async () => {
        setEditing(await api<PlantDetail>("/admin/plants/" + row.id));
      })}>Открыть карточку</button>
    </article>)}</div>
  </>;
}

const ranges: [CharacteristicKey, CharacteristicKey, string, string, string, string | undefined][] = [
  ["heightMin", "heightMax", "Высота, м", "0.001", "0.001", "99999"],
  ["widthMin", "widthMax", "Ширина, м", "0.001", "0.001", "99999"],
  ["winterLow", "winterHigh", "Зимостойкость, °C", "0.01", "-80", "20"],
  ["bloomDaysLow", "bloomDaysHigh", "Цветение, дней", "1", "0", "366"],
  ["effectYearsLow", "effectYearsHigh", "До декоративного эффекта, лет", "0.001", "0", "99999"],
];

function PlantEditor({ item, busy, save, changeStatus, cancel }: {
  item: PlantDetail; busy: boolean; save: (values: object) => void;
  changeStatus: (status: "ACTIVE" | "ARCHIVED") => void; cancel: () => void;
}) {
  const observed = item.characteristics;
  const [validation, setValidation] = useState("");
  const [capture, setCapture] = useState(Boolean(observed));
  const [offers, setOffers] = useState(item.offers.map((offer, key) => ({ offer, key })));
  const [offersChanged, setOffersChanged] = useState(false);
  const [counter, setCounter] = useState(item.offers.length);
  const itemSource = displaySource(item.source);
  const observedSource = observed ? displaySource(observed.source) : "";
  const today = new Date().toISOString().slice(0, 10);

  function submit(data: FormData) {
    setValidation("");
    const name = optionalText(data, "tradeName");
    const source = formText(data, "source");
    const patch: Record<string, unknown> = {
      tradeName: name,
      source: source === itemSource ? item.source : source,
    };
    if (capture) {
      const values: Record<string, unknown> = {};
      for (const [low, high, label] of ranges) {
        const from = optionalText(data, low);
        const to = optionalText(data, high);
        if (Boolean(from) !== Boolean(to) || (from && to && Number(from) > Number(to))) {
          setValidation("Укажите обе границы в порядке возрастания. Параметр «" + label + "».");
          return;
        }
        values[low] = from === null || low !== "bloomDaysLow" ? from : Number(from);
        values[high] = to === null || high !== "bloomDaysHigh" ? to : Number(to);
      }
      const enteredSource = formText(data, "observedSource");
      const date = formText(data, "observedAt");
      patch.characteristics = {
        source: observed && enteredSource === observedSource ? observed.source : enteredSource,
        observedAt: observed && date === formatDateField(observed.observedAt) ? observed.observedAt : dateValue(date),
        siteConstraints: observed?.siteConstraints ?? {},
        ...values,
      };
    } else if (observed) {
      patch.characteristics = null;
    }
    if (offersChanged) {
      if (offers.some(({ offer }) => [offer.sku, offer.classCode, offer.containerL, offer.ageGroup, offer.price, offer.observedAt, offer.source]
        .some((value) => !value.trim()))) {
        setValidation("Заполните все поля предложений.");
        return;
      }
      patch.offers = offers.map(({ offer }) => ({
        sku: offer.sku, classCode: offer.classCode, containerL: offer.containerL,
        ageGroup: offer.ageGroup, price: offer.price, available: offer.available,
        observedAt: offer.observedAt, source: offer.source,
      }));
    }
    save(patch);
  }

  function updateOffer(key: number, patch: Partial<Offer>) {
    setOffers((current) => current.map((row) => row.key === key ? { ...row, offer: { ...row.offer, ...patch } } : row));
    setOffersChanged(true);
  }

  return <>
    <FormShell title={"Карточка сорта · " + plantLabel(item)} busy={busy} submit="Сохранить карточку" onSubmit={submit}
      cancel={cancel}>
      {validation && <p role="alert" className="inline-error">{validation}</p>}
      <p className="field-help">{statusNames[item.status]} · Версия {item.version}</p>
      <div className="fields workspace-fields">
        <label>Торговое название<input name="tradeName" maxLength={160} defaultValue={item.tradeName ?? ""} /></label>
        <label>Источник каталога<input name="source" maxLength={1500} required defaultValue={itemSource} /></label>
      </div>
      <label className="workspace-toggle"><input type="checkbox" checked={capture}
        onChange={(event) => setCapture(event.target.checked)} /> Заполнить характеристики</label>
      {capture && <div className="fields workspace-fields">
        <label>Источник характеристик<input name="observedSource" required maxLength={1500} defaultValue={observedSource} /></label>
        <label>Дата наблюдения<input name="observedAt" required type="date" defaultValue={observed ? formatDateField(observed.observedAt) : today} /></label>
        {ranges.map(([lo, hi, label, step, min, max]) => <div key={lo} className="workspace-double-field">
          <label>{label} от<input name={lo} type="number" step={step} min={min} max={max} defaultValue={observed?.[lo] ?? ""} /></label>
          <label>До<input name={hi} aria-label={label + " до"} type="number" step={step} min={min} max={max} defaultValue={observed?.[hi] ?? ""} /></label>
        </div>)}
      </div>}
      <details className="workspace-details">
        <summary>Предложения · {offers.length}</summary>
        {offers.map(({ offer, key }) => <fieldset className="workspace-offer" key={key}>
          <legend>{cleanSku(offer.sku) || "Новое предложение"}</legend>
          <div className="fields workspace-fields">
            <label>Артикул<input value={cleanSku(offer.sku)} required maxLength={160}
              onChange={(event) => updateOffer(key, { sku: event.target.value })} /></label>
            <label>Класс предложения<input value={offer.classCode} required maxLength={160}
              onChange={(event) => updateOffer(key, { classCode: event.target.value })} /></label>
            <label>Объём контейнера, л<input value={offer.containerL} required type="number" step=".001" min=".001" max="99999"
              onChange={(event) => updateOffer(key, { containerL: event.target.value })} /></label>
            <label>Возрастная группа<input value={offer.ageGroup} required maxLength={160}
              onChange={(event) => updateOffer(key, { ageGroup: event.target.value })} /></label>
            <label>Цена, ₽<input value={offer.price} required type="number" step=".01" min="0"
              onChange={(event) => updateOffer(key, { price: event.target.value })} /></label>
            <label>Дата обновления<input required type="date" value={formatDateField(offer.observedAt)}
              onChange={(event) => updateOffer(key, { observedAt: dateValue(event.target.value) })} /></label>
            <label>Источник предложения<input required maxLength={1500} value={displaySource(offer.source)}
              onChange={(event) => updateOffer(key, { source: event.target.value })} /></label>
            <label className="workspace-checkbox"><input type="checkbox" checked={offer.available}
              onChange={(event) => updateOffer(key, { available: event.target.checked })} /> В наличии</label>
          </div>
          <button type="button" className="button button-outline" onClick={() => {
            setOffers((current) => current.filter((entry) => entry.key !== key));
            setOffersChanged(true);
          }}>Убрать предложение</button>
        </fieldset>)}
        <button type="button" className="button button-outline" onClick={() => {
          setOffers((current) => [...current, {
            key: counter, offer: { sku: "", classCode: "", containerL: "", ageGroup: "", price: "", available: true, observedAt: dateValue(today), source: "" },
          }]);
          setCounter((value) => value + 1);
          setOffersChanged(true);
        }}>Добавить предложение</button>
      </details>
      <div className="workspace-actions workspace-publication">
        {item.status !== "ACTIVE" && <button className="button button-outline" type="button" disabled={busy}
          onClick={() => changeStatus("ACTIVE")}>Опубликовать</button>}
        {item.status !== "ARCHIVED" && <ArchiveButton disabled={busy} subject="Сорт исчезнет из публичного каталога."
          onArchive={() => changeStatus("ARCHIVED")} />}
      </div>
    </FormShell>
  </>;
}

function CategoryAdmin() {
  const rows = useRows<Category>("/categories");
  const [editing, setEditing] = useState<Category | "new" | null>(null);
  const action = useAction();
  return <>
    <div className="workspace-section-heading"><h2>Категории каталога</h2>
      <button className="button button-forest" type="button" onClick={() => setEditing("new")}>Добавить категорию</button>
    </div>
    <ResourceStatus state={rows} /><Feedback action={action} />
    {editing && <FormShell key={editing === "new" ? "new" : editing.id + editing.version}
      title={editing === "new" ? "Новая категория" : "Редактирование категории"} busy={action.busy}
      cancel={() => setEditing(null)} submit="Сохранить категорию" onSubmit={(data) => void action.run(async () => {
        const name = formText(data, "name");
        if (editing === "new") await api("/categories", { method: "POST", body: { name, code: formText(data, "code") } });
        else await api("/categories/" + editing.id, { method: "PATCH", body: { name, active: editing.active, expectedVersion: editing.version } });
        setEditing(null);
        rows.refresh();
      }, "Категория сохранена.")}>
      <div className="fields workspace-fields">
        <label>Название категории<input required name="name" maxLength={160} defaultValue={editing === "new" ? "" : editing.name} /></label>
        {editing === "new" && <label>Код<input required name="code" pattern="[A-Z][A-Z0-9_]{0,39}" /></label>}
      </div>
    </FormShell>}
    <div className="workspace-list">{rows.value?.map((row) => <article className="panel workspace-list-item" key={row.id}>
      <div><h3>{row.name}</h3><p>{row.code}</p></div>
      <button className="button button-outline" type="button" onClick={() => setEditing(row)}>Переименовать</button>
    </article>)}</div>
  </>;
}

function RoleAdmin({ user }: { user: WorkspaceUser }) {
  const rows = useRows<UserRecord>("/users");
  const [editing, setEditing] = useState<UserRecord | null>(null);
  const [query, setQuery] = useState("");
  const action = useAction();
  const users = rows.value?.filter((row) => row.email.toLowerCase().includes(query.trim().toLowerCase()));
  return <>
    <div className="workspace-section-heading"><h2>Роли пользователей</h2>
      <label className="workspace-filter">Фильтр по email<input type="search" value={query} onChange={(event) => setQuery(event.target.value)} /></label>
    </div>
    <ResourceStatus state={rows} /><Feedback action={action} />
    {editing && <FormShell key={editing.id + editing.version} title={"Роли · " + editing.email} busy={action.busy}
      cancel={() => setEditing(null)} submit="Сохранить роли" onSubmit={(data) => void action.run(async () => {
        const roles = Object.keys(roleNames).filter((role) => data.has(role) || (role === "ADMIN" && editing.id === user.id));
        await api("/users/" + editing.id + "/roles", { method: "PATCH", body: { roles, expectedVersion: editing.version } });
        setEditing(null);
        rows.refresh();
      }, "Роли сохранены.")}>
      <div className="workspace-checks">
        {Object.entries(roleNames).map(([role, label]) => <label key={role}>
          <input type="checkbox" name={role} defaultChecked={editing.roles.includes(role)} disabled={role === "ADMIN" && editing.id === user.id} /> {label}
        </label>)}
      </div>
    </FormShell>}
    {users?.length === 0 && <p className="notice">Пользователи по этому запросу не найдены.</p>}
    <div className="workspace-list">{users?.map((row) => <article className="panel workspace-list-item" key={row.id}>
      <div><h3>{row.email}</h3><p>{row.roles.map((role) => roleNames[role as Role] ?? role).join(", ") || "Без ролей"}</p></div>
      <button className="button button-outline" type="button" onClick={() => setEditing(row)}>Изменить роли</button>
    </article>)}</div>
  </>;
}

function SetAdmin() {
  const categories = useRows<Category>("/categories");
  const experts = useRows<UserRecord>("/users?role=EXPERT&status=active");
  const ratingScales = useRows<Scale>("/linguistic-scales?purpose=RATING");
  const weightScales = useRows<Scale>("/linguistic-scales?purpose=WEIGHT");
  const sets = useSets();
  const [showForm, setShowForm] = useState(false);
  const [validation, setValidation] = useState(false);
  const action = useAction();
  return <>
    <div className="workspace-section-heading"><h2>Наборы критериев</h2>
      <button className="button button-forest" type="button"
        disabled={!categories.value?.length || (experts.value?.length ?? 0) < 2}
        onClick={() => setShowForm(true)}>Новый набор</button>
    </div>
    {[categories, experts, ratingScales, weightScales, sets].map((state, index) => <ResourceStatus key={index} state={state} />)}
    <Feedback action={action} />
    {experts.value && experts.value.length < 2 && <p className="notice">Назначьте роль эксперта двум или более активным пользователям.</p>}
    {showForm && <FormShell title="Новый набор критериев" busy={action.busy} cancel={() => setShowForm(false)}
      submit="Опубликовать набор" onSubmit={(data) => {
        const expertIds = data.getAll("expert");
        setValidation(expertIds.length < 2);
        if (expertIds.length < 2) return;
        void action.run(async () => {
          await api("/criteria/sets", { method: "POST", body: {
            categoryId: formText(data, "categoryId"), provenance: formText(data, "provenance"), expertIds,
            ratingScaleId: optionalText(data, "ratingScaleId"), weightScaleId: optionalText(data, "weightScaleId"),
          } });
          setShowForm(false);
          sets.refresh();
        }, "Набор опубликован.");
      }}>
      {validation && <p className="inline-error" role="alert">Выберите как минимум двух экспертов.</p>}
      <div className="fields workspace-fields">
        <label>Категория<select required name="categoryId" defaultValue={categories.value?.[0]?.id}>
          {categories.value?.map((row) => <option key={row.id} value={row.id}>{row.name}</option>)}
        </select></label>
        <label>Назначение набора<select name="provenance" defaultValue="REAL"><option value="REAL">Рабочий набор</option>
          <option value="DEMO">Учебный набор</option>
        </select></label>
        <label>Шкала оценок<select name="ratingScaleId"><option value="">По умолчанию</option>
          {ratingScales.value?.map((row) => <option value={row.id} key={row.id}>Шкала оценок · версия {row.version}</option>)}
        </select></label>
        <label>Шкала весов<select name="weightScaleId"><option value="">По умолчанию</option>
          {weightScales.value?.map((row) => <option value={row.id} key={row.id}>Шкала весов · версия {row.version}</option>)}
        </select></label>
      </div>
      <fieldset className="workspace-expert-picker">
        <legend>Эксперты</legend>
        {experts.value?.map((expert) => <label key={expert.id}><input type="checkbox" name="expert" value={expert.id} /> {expert.email}</label>)}
      </fieldset>
    </FormShell>}
    {sets.value?.length === 0 && <p className="notice">Опубликованных наборов критериев пока нет.</p>}
    <div className="workspace-list">{sets.value?.map((row) => <article className="panel workspace-list-item" key={row.id}>
      <div><h3>{categories.value?.find((category) => category.id === row.categoryId)?.name ?? "Набор критериев"}</h3>
        <p>Версия {row.version} · {row.provenance === "REAL" ? "Рабочий набор" : "Учебный набор"} · Критериев {row.criteria.length}</p></div>
    </article>)}</div>
  </>;
}
