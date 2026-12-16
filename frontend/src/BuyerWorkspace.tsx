import { useState } from "react";
import { api } from "./api";
import {
  ArchiveButton, Feedback, FormShell, LIGHT, MOISTURE, OptionField, ResourceStatus,
  SOIL, formText, formatMoney, formattedDate, optionalText, outcomeNames, scoreNames,
  useAction, useRows, useSets,
} from "./workspaceShared";
import type { CriteriaSet, Paged, Weight } from "./workspaceShared";

type Conditions = Partial<Record<
  "regionCode" | "climateZone" | "winterMin" | "lightCode" | "soilCode" |
  "ph" | "moistureCode" | "area" | "heightLimit" | "widthLimit", string | null
>>;
type Garden = { id: string; name: string; conditions: Conditions; version: number };
type Settings = {
  offerClass: string; maxBudget?: string | null; desiredPrice?: string | null;
  requireAvailable: boolean; requireWinter: boolean; requireLight: boolean; requireSoil: boolean;
  purpose?: string | null; desiredDecorativeness?: string | null; desiredBloomDays?: number | null;
  maxCare?: string | null; desiredHeight?: [string, string] | null; desiredWidth?: [string, string] | null;
};
type Preference = {
  id: string; gardenId: string; setId: string; name: string; settings: Settings;
  weights: Record<string, Weight>; version: number;
};
type HistoryRow = { id: string; startedAt: string; outcome: string; replaySource: "LIVE" | "SNAPSHOT" | null };

const conditionKeys: (keyof Conditions)[] = [
  "regionCode", "climateZone", "winterMin", "lightCode", "soilCode", "ph", "moistureCode", "area", "heightLimit", "widthLimit",
];

function displayOption(options: readonly (readonly [string, string])[], value?: string | null) {
  return options.find(([key]) => key === value)?.[1] ?? value ?? "Не указано";
}

function GardenForm({ item, cancel, save, busy }: {
  item?: Garden; cancel: () => void; save: (name: string, conditions: Conditions) => void; busy: boolean;
}) {
  const conditions = item?.conditions ?? {};
  return <FormShell title={item ? "Редактирование участка" : "Новый участок"} cancel={cancel} busy={busy}
    submit="Сохранить участок" onSubmit={(data) => save(formText(data, "name"),
      Object.fromEntries(conditionKeys.map((key) => [key, optionalText(data, key)])))}>
    <div className="fields workspace-fields">
      <label>Название участка<input maxLength={100} name="name" required defaultValue={item?.name} /></label>
      <label>Регион <input name="regionCode" placeholder="Например, RU-SPE" pattern="[A-Za-z0-9][A-Za-z0-9_\-]{0,63}" defaultValue={conditions.regionCode ?? ""} /></label>
      <label>Климатическая зона<input name="climateZone" pattern="[A-Za-z0-9][A-Za-z0-9_\-]{0,63}" defaultValue={conditions.climateZone ?? ""} /></label>
      <label>Минимум зимой, °C<input name="winterMin" type="number" step=".01" min="-80" max="20" defaultValue={conditions.winterMin ?? ""} /></label>
      <OptionField label="Освещённость" name="lightCode" options={LIGHT} initial={conditions.lightCode} />
      <OptionField label="Тип почвы" name="soilCode" options={SOIL} initial={conditions.soilCode} />
      <label>Кислотность, pH<input name="ph" type="number" step=".01" min="0" max="14" defaultValue={conditions.ph ?? ""} /></label>
      <OptionField label="Влажность" name="moistureCode" options={MOISTURE} initial={conditions.moistureCode} />
      <label>Площадь, м²<input name="area" type="number" step=".001" min=".001" defaultValue={conditions.area ?? ""} /></label>
      <label>Предельная высота, м<input name="heightLimit" type="number" step=".001" min=".001" max="99999" defaultValue={conditions.heightLimit ?? ""} /></label>
      <label>Предельная ширина, м<input name="widthLimit" type="number" step=".001" min=".001" max="99999" defaultValue={conditions.widthLimit ?? ""} /></label>
    </div>
  </FormShell>;
}

export function Gardens() {
  const rows = useRows<Garden>("/garden-profiles");
  const action = useAction();
  const [editing, setEditing] = useState<Garden | "new" | null>(null);
  return <>
    <div className="workspace-section-heading"><h2>Сохранённые участки</h2>
      <button className="button button-forest" onClick={() => setEditing("new")} disabled={action.busy}>Добавить участок</button>
    </div>
    <Feedback action={action} />
    {editing && <GardenForm key={editing === "new" ? "create" : editing.id + editing.version}
      item={editing === "new" ? undefined : editing} busy={action.busy} cancel={() => setEditing(null)}
      save={(name, conditions) => void action.run(async () => {
        if (editing === "new") await api("/garden-profiles", { method: "POST", body: { name, conditions } });
        else await api("/garden-profiles/" + editing.id, { method: "PATCH", body: { name, conditions, expectedVersion: editing.version } });
        setEditing(null);
        rows.refresh();
      }, "Участок сохранён.")} />}
    <ResourceStatus state={rows} />
    {rows.value?.length === 0 && <p className="notice">Участков пока нет. Добавьте первый участок, чтобы сохранить его параметры.</p>}
    <div className="workspace-cards">
      {rows.value?.map((item) => <article className="panel workspace-card" key={item.id}>
        <h3>{item.name}</h3>
        <dl className="workspace-facts">
          <div><dt>Зимний минимум</dt><dd>{item.conditions.winterMin != null ? item.conditions.winterMin + " °C" : "Не указан"}</dd></div>
          <div><dt>Освещённость</dt><dd>{displayOption(LIGHT, item.conditions.lightCode)}</dd></div>
          <div><dt>Тип почвы</dt><dd>{displayOption(SOIL, item.conditions.soilCode)}</dd></div>
          <div><dt>Кислотность</dt><dd>{item.conditions.ph != null ? item.conditions.ph + " pH" : "Не указана"}</dd></div>
        </dl>
        <div className="workspace-actions">
          <button type="button" className="button button-outline" onClick={() => setEditing(item)} disabled={action.busy}>Редактировать</button>
          <ArchiveButton disabled={action.busy} subject="Участок и связанные пресеты исчезнут из списка."
            onArchive={() => void action.run(async () => {
              await api("/garden-profiles/" + item.id, { method: "DELETE", headers: { "If-Match": String(item.version) } });
              if (editing !== "new" && editing?.id === item.id) setEditing(null);
              rows.refresh();
            }, "Участок перемещён в архив.")} />
        </div>
      </article>)}
    </div>
  </>;
}

const inputWeights = (criteria: CriterionChoice[], data: FormData) => Object.fromEntries(criteria.flatMap(({ code }) => {
  const value = formText(data, "weight_" + code);
  return value ? [[code, value === "0" ? 0 : value]] : [];
}));
type CriterionChoice = { code: string; name: string };
const defaultCriteria: CriterionChoice[] = [
  { code: "C1", name: "Стоимость" }, { code: "C2", name: "Зимостойкость" }, { code: "C3", name: "Декоративность" },
  { code: "C4", name: "Продолжительность цветения" }, { code: "C5", name: "Сложность ухода" },
  { code: "C6", name: "Устойчивость к заболеваниям" }, { code: "C7", name: "Освещённость" }, { code: "C8", name: "Почва" },
  { code: "C9", name: "Срок до декоративного эффекта" }, { code: "C10", name: "Предельные размеры" },
];
const weightChoices = ["VL", "L", "ML", "M", "MH", "H", "VH"].map((code) => [code, scoreNames[code]] as const);
const ratingChoices = ["VP", "P", "MP", "F", "MG", "G", "VG"].map((code) => [code, scoreNames[code]] as const);

function setLabel(set: CriteriaSet) {
  return "Версия " + set.version + (set.provenance === "REAL" ? " · Рабочий набор" : " · Учебный набор");
}

function PreferenceForm({ item, gardens, sets, cancel, save, busy }: {
  item?: Preference; gardens: Garden[]; sets: CriteriaSet[]; cancel: () => void;
  save: (name: string, gardenId: string, setId: string, settings: Settings, weights: Record<string, Weight>) => void;
  busy: boolean;
}) {
  const [setId, setSetId] = useState(item?.setId ?? sets[0]?.id ?? "");
  const [validation, setValidation] = useState("");
  const settings = item?.settings;
  const criteria = sets.find((set) => set.id === setId)?.criteria ?? defaultCriteria;
  function submit(data: FormData) {
    const readRange = (name: string): [string, string] | null => {
      const value = formText(data, name);
      const maximum = formText(data, name + "Max");
      if (!value && !maximum) return null;
      if (!value || !maximum || Number(value) > Number(maximum)) throw new Error("Укажите обе границы размера в порядке возрастания.");
      return [value, maximum];
    };
    setValidation("");
    try {
      const bloom = optionalText(data, "desiredBloomDays");
      save(formText(data, "name"), item?.gardenId ?? formText(data, "gardenId"), setId, {
        offerClass: formText(data, "offerClass"), maxBudget: optionalText(data, "maxBudget"),
        desiredPrice: optionalText(data, "desiredPrice"), purpose: optionalText(data, "purpose"),
        requireAvailable: data.has("requireAvailable"), requireWinter: data.has("requireWinter"),
        requireLight: data.has("requireLight"), requireSoil: data.has("requireSoil"),
        desiredHeight: readRange("desiredHeight"), desiredWidth: readRange("desiredWidth"),
        desiredDecorativeness: optionalText(data, "desiredDecorativeness"), maxCare: optionalText(data, "maxCare"),
        desiredBloomDays: bloom == null ? null : Number(bloom),
      }, inputWeights(criteria, data) as Record<string, Weight>);
    } catch (failure) {
      setValidation(failure instanceof Error ? failure.message : "Проверьте значения.");
    }
  }
  return <FormShell title={item ? "Редактирование пресета" : "Новый пресет"} cancel={cancel} busy={busy}
    submit="Сохранить пресет" onSubmit={submit}>
    {validation && <p className="inline-error" role="alert">{validation}</p>}
    <div className="fields workspace-fields">
      <label>Название пресета<input maxLength={100} required name="name" defaultValue={item?.name} /></label>
      <label>Участок<select name="gardenId" required disabled={Boolean(item)} defaultValue={item?.gardenId ?? ""}>
        <option value="">Выберите участок</option>
        {gardens.map((garden) => <option value={garden.id} key={garden.id}>{garden.name}</option>)}
      </select></label>
      <label>Набор критериев<select required value={setId} disabled={Boolean(item)} onChange={(event) => setSetId(event.target.value)}>
        <option value="">Выберите набор</option>
        {sets.map((set) => <option key={set.id} value={set.id}>{setLabel(set)}</option>)}
        {item && !sets.some((set) => set.id === item.setId) && <option value={item.setId}>Предыдущая версия</option>}
      </select></label>
      <label>Класс предложения<input maxLength={100} required name="offerClass" defaultValue={settings?.offerClass ?? "C3-Y2"} /></label>
      <label>Максимальный бюджет, ₽<input name="maxBudget" type="number" step=".01" min="0" defaultValue={settings?.maxBudget ?? ""} /></label>
      <label>Желаемая цена, ₽<input name="desiredPrice" type="number" step=".01" min="0" defaultValue={settings?.desiredPrice ?? ""} /></label>
    </div>
    <div className="workspace-checks">
      <label><input name="requireAvailable" type="checkbox" defaultChecked={settings?.requireAvailable ?? true} /> Только в наличии</label>
      <label><input name="requireWinter" type="checkbox" defaultChecked={settings?.requireWinter} /> Проверять зимостойкость</label>
      <label><input name="requireLight" type="checkbox" defaultChecked={settings?.requireLight} /> Проверять освещённость</label>
      <label><input name="requireSoil" type="checkbox" defaultChecked={settings?.requireSoil} /> Проверять почву</label>
    </div>
    <details className="workspace-details">
      <summary>Дополнительные условия</summary>
      <div className="fields workspace-fields">
        <label>Код назначения<input name="purpose" pattern="[A-Za-z0-9][A-Za-z0-9_\-]{0,63}" defaultValue={settings?.purpose ?? ""} /></label>
        <label>Желаемое цветение, дней<input name="desiredBloomDays" type="number" min="0" max="366" defaultValue={settings?.desiredBloomDays ?? ""} /></label>
        <OptionField label="Декоративность" name="desiredDecorativeness" options={ratingChoices} initial={settings?.desiredDecorativeness} />
        <OptionField label="Сложность ухода" name="maxCare" options={ratingChoices} initial={settings?.maxCare} />
        {([["desiredHeight", "Высота"], ["desiredWidth", "Ширина"]] as const).map(([field, label]) =>
          <div className="workspace-double-field" key={field}>
            <label>{label} от, м<input name={field} type="number" min="0" max="99999" step=".001" defaultValue={settings?.[field]?.[0]} /></label>
            <label>До, м<input name={field + "Max"} type="number" min="0" max="99999" step=".001" defaultValue={settings?.[field]?.[1]} /></label>
          </div>)}
      </div>
    </details>
    <details className="workspace-details">
      <summary>Веса критериев</summary>
      <div className="fields workspace-fields">
        {criteria.map((criterion) => <OptionField key={setId + criterion.code} label={criterion.name}
          name={"weight_" + criterion.code} initial={String(item?.weights[criterion.code] ?? "")}
          options={[["0", "Не учитывать"], ...weightChoices]} blank="Вес набора" />)}
      </div>
    </details>
  </FormShell>;
}

export function Preferences() {
  const rows = useRows<Preference>("/preference-profiles");
  const gardens = useRows<Garden>("/garden-profiles");
  const sets = useSets();
  const action = useAction();
  const [editing, setEditing] = useState<Preference | "new" | null>(null);
  return <>
    <div className="workspace-section-heading"><h2>Пресеты подбора</h2>
      <button className="button button-forest" onClick={() => setEditing("new")}
        disabled={action.busy || !gardens.value?.length || !sets.value?.length}>Создать пресет</button>
    </div>
    <Feedback action={action} />
    <ResourceStatus state={gardens} /><ResourceStatus state={sets} /><ResourceStatus state={rows} />
    {gardens.value?.length === 0 && <p className="notice">Сначала <a href="#gardens">добавьте участок</a>.</p>}
    {sets.value?.length === 0 && <p className="notice">Нет опубликованных наборов критериев.</p>}
    {editing && gardens.value && sets.value && <PreferenceForm
      key={editing === "new" ? "create" : editing.id + editing.version} item={editing === "new" ? undefined : editing}
      gardens={gardens.value} sets={sets.value} cancel={() => setEditing(null)} busy={action.busy}
      save={(name, gardenId, setId, settings, weights) => void action.run(async () => {
        if (editing === "new") await api("/preference-profiles", { method: "POST", body: { name, gardenId, setId, settings, weights } });
        else await api("/preference-profiles/" + editing.id, {
          method: "PATCH", body: { name, settings, weights, expectedVersion: editing.version },
        });
        setEditing(null);
        rows.refresh();
      }, "Пресет сохранён.")} />}
    {rows.value?.length === 0 && gardens.value?.length && sets.value?.length ? <p className="notice">У вас пока нет сохранённых пресетов.</p> : null}
    <div className="workspace-cards">{rows.value?.map((item) => <article className="panel workspace-card" key={item.id}>
      <h3>{item.name}</h3><p>{gardens.value?.find((garden) => garden.id === item.gardenId)?.name}</p>
      <dl className="workspace-facts">
        <div><dt>Бюджет</dt><dd>{item.settings.maxBudget ? formatMoney(item.settings.maxBudget) : "Без ограничения"}</dd></div>
        <div><dt>Класс предложения</dt><dd>{item.settings.offerClass}</dd></div>
      </dl>
      <div className="workspace-actions">
        <button className="button button-outline" onClick={() => setEditing(item)} disabled={action.busy}>Редактировать</button>
        <ArchiveButton disabled={action.busy} subject="Пресет исчезнет из списка."
          onArchive={() => void action.run(async () => {
            await api("/preference-profiles/" + item.id, { method: "DELETE", headers: { "If-Match": String(item.version) } });
            if (editing !== "new" && editing?.id === item.id) setEditing(null);
            rows.refresh();
          }, "Пресет перемещён в архив.")} />
      </div>
    </article>)}</div>
  </>;
}

export function History() {
  const [outcome, setOutcome] = useState("");
  const path = "/recommendations" + (outcome ? "?outcome=" + outcome : "");
  return <HistoryItems key={outcome} path={path} outcome={outcome} setOutcome={setOutcome} />;
}

function HistoryItems({ path, outcome, setOutcome }: { path: string; outcome: string; setOutcome: (outcome: string) => void }) {
  const [page, setPage] = useState<Paged<HistoryRow> | null>(null);
  const action = useAction();
  const rows = useRows<HistoryRow>(path);
  return <>
    <div className="workspace-section-heading"><h2>Сохранённые расчёты</h2>
      <label className="workspace-filter">Исход<select value={outcome} onChange={(event) => setOutcome(event.target.value)}>
        <option value="">Все расчёты</option>
        {Object.entries(outcomeNames).map(([key, name]) => <option value={key} key={key}>{name}</option>)}
      </select></label>
    </div>
    <ResourceStatus state={rows} /><Feedback action={action} />
    {rows.value?.length === 0 && <p className="notice">В истории пока нет таких расчётов. <a href="#wizard">Начать подбор</a></p>}
    <div className="workspace-list">{(page?.items ?? rows.value)?.map((item) => <article className="panel workspace-list-item" key={item.id}>
      <div><h3>{outcomeNames[item.outcome] ?? "Расчёт"}</h3>
        <p>{formattedDate(item.startedAt)}{item.replaySource && (item.replaySource === "LIVE" ? " · Повтор по актуальным данным" : " · Повтор по снимку")}</p></div>
      <div className="workspace-actions">
        <a className="button button-outline" href={"#result/" + item.id}>Открыть расчёт</a>
        {(["SNAPSHOT", "LIVE"] as const).map((source) => <button key={source} type="button"
          className="button button-outline" disabled={action.busy} onClick={() => void action.run(async () => {
            const result = await api<{ id: string }>("/recommendations/" + item.id + "/rerun", { method: "POST", body: { source } });
            location.hash = "#result/" + result.id;
          })}>{source === "SNAPSHOT" ? "По снимку" : "По актуальным данным"}</button>)}
      </div>
    </article>)}</div>
  </>;
}
