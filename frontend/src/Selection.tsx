import { useEffect, useRef, useState, type FormEvent } from "react";
import { api, ApiError } from "./api";
import {
  allPages, errorMessage, numberText, priceFormat, weightTermNames, type Category, type Conditions,
  type CriterionSet, type Garden, type OfferClass, type Preset, type Recommendation, type Scale,
  type SelectionExample, type Settings,
} from "./selectionData";
import "./catalog-selection.css";

export { Results } from "./Results";

const emptyConditions: Conditions = {
  winterMin: null, lightCode: null, soilCode: null, ph: null, moistureCode: null,
  area: null, heightLimit: null, widthLimit: null,
};
const lightOptions = [["SUN", "Солнце"], ["PARTIAL_SHADE", "Полутень"], ["SHADE", "Тень"]];
const soilOptions = [["LOAM", "Суглинок"], ["CLAY", "Глина"], ["SAND", "Песок"], ["PEAT", "Торфяная"]];
const moistureOptions = [["NORMAL", "Умеренная"], ["WET", "Влажная"], ["DRY", "Сухая"]];
interface Draft {
  step: number;
  categoryId: string;
  setId: string;
  exampleId: string;
  gardenId: string;
  presetId: string;
  offerClass: string;
  conditions: Conditions;
  budget: string;
  available: boolean;
  checkWinter: boolean;
  checkLight: boolean;
  checkSoil: boolean;
  widthFrom: string;
  widthTo: string;
  heightFrom: string;
  heightTo: string;
  mode: "SIMPLE" | "ADVANCED";
  v: string;
  weights: Record<string, string>;
}

const emptyPreferences = {
  presetId: "", weights: {}, budget: "", available: true, checkWinter: false, checkLight: false,
  checkSoil: false, widthFrom: "", widthTo: "", heightFrom: "", heightTo: "",
};

function emptyDraft(): Draft {
  return {
    ...emptyPreferences, step: 0, categoryId: "", setId: "", exampleId: "", gardenId: "", offerClass: "",
    conditions: {...emptyConditions}, mode: "SIMPLE", v: "0.5",
  };
}

function preferenceFields(settings: Settings, weights: Preset["weights"]) {
  return {
    budget: settings.maxBudget ?? "", available: settings.requireAvailable,
    checkWinter: settings.requireWinter, checkLight: settings.requireLight, checkSoil: settings.requireSoil,
    widthFrom: settings.desiredWidth?.[0] ?? "", widthTo: settings.desiredWidth?.[1] ?? "",
    heightFrom: settings.desiredHeight?.[0] ?? "", heightTo: settings.desiredHeight?.[1] ?? "",
    weights: Object.fromEntries(Object.entries(weights).map(([code, value]) => [code, String(value)])),
  };
}

function exampleFields(example: SelectionExample): Partial<Draft> {
  return {
    ...preferenceFields(example.settings, example.weights),
    exampleId: example.id, setId: example.setId, gardenId: "", presetId: "",
    conditions: {...example.conditions}, offerClass: example.offerClass, mode: "ADVANCED", v: example.v,
  };
}

function forCategory(categoryId: string, {sets, examples}: Setup) {
  const categorySets = sets.filter((item) => item.categoryId === categoryId);
  const realSet = categorySets.find((item) => item.provenance === "REAL");
  const example = realSet ? undefined : examples.find((item) => categorySets.some((set) => set.id === item.setId));
  return {
    categoryId, setId: (realSet ?? categorySets[0])?.id ?? "", exampleId: "", offerClass: "", presetId: "", weights: {},
    ...(example && exampleFields(example)),
  };
}

function setLabel(set: CriterionSet) {
  return set.provenance === "REAL" ? `Основной набор · версия ${set.version}` : "Учебный набор · вручную";
}

let previousDraft: {buyer: boolean; draft: Draft} | null = null;

interface Setup {
  categories: Category[];
  sets: CriterionSet[];
  examples: SelectionExample[];
  scales: Scale[];
  gardens: Garden[];
  presets: Preset[];
}

export function Wizard({buyer}: {buyer: boolean}) {
  const [draft, setDraft] = useState<Draft>(() => previousDraft && previousDraft.buyer === buyer ? previousDraft.draft : emptyDraft());
  const [setup, setSetup] = useState<Setup | null>(null);
  const [offerClasses, setOfferClasses] = useState<OfferClass[]>([]);
  const [classError, setClassError] = useState(false);
  const [initialError, setInitialError] = useState("");
  const [submitError, setSubmitError] = useState("");
  const [retry, setRetry] = useState(0);
  const [classesRetry, setClassesRetry] = useState(0);
  const [submitting, setSubmitting] = useState(false);
  const stepTitle = useRef<HTMLHeadingElement>(null);
  const failure = useRef<HTMLDivElement>(null);
  const idempotency = useRef<{body: string; key: string} | null>(null);
  const mounted = useRef(true);

  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; };
  }, []);
  useEffect(() => {
    const controller = new AbortController();
    const {signal} = controller;
    setInitialError("");
    setSetup(null);
    Promise.all([
      allPages<Category>("/categories", signal),
      allPages<CriterionSet>("/criteria/sets?provenance=REAL", signal),
      allPages<CriterionSet>("/criteria/sets?provenance=DEMO", signal),
      api<{items: SelectionExample[]}>("/criteria/examples", {signal}),
      allPages<Scale>("/linguistic-scales?purpose=WEIGHT", signal),
      buyer ? allPages<Garden>("/garden-profiles", signal) : Promise.resolve([]),
      buyer ? allPages<Preset>("/preference-profiles", signal) : Promise.resolve([]),
    ]).then(([categories, real, practice, {items: examples}, scales, gardens, presets]) => {
      if (signal.aborted) return;
      const sets = [...real, ...practice];
      const loaded = {categories, sets, examples, scales, gardens, presets};
      setSetup(loaded);
      setDraft((current) => {
        const categoryId = categories.some((category) => category.id === current.categoryId)
          ? current.categoryId : sets[0]?.categoryId ?? categories[0]?.id ?? "";
        const validSet = sets.some((set) => set.id === current.setId && set.categoryId === categoryId);
        const validExample = !current.exampleId || examples.some((item) => item.id === current.exampleId && item.setId === current.setId);
        if (!validSet || !validExample) return {...current, ...forCategory(categoryId, loaded), step: 0};
        const gardenId = gardens.some((garden) => garden.id === current.gardenId) ? current.gardenId : "";
        const presetId = presets.some((preset) => preset.id === current.presetId
          && preset.gardenId === gardenId && preset.setId === current.setId) ? current.presetId : "";
        return {...current, categoryId, gardenId, presetId};
      });
    }, (error: unknown) => {
      if (!signal.aborted) setInitialError(errorMessage(error, "Подбор сейчас недоступен. Попробуйте ещё раз."));
    });
    return () => controller.abort();
  }, [buyer, retry]);

  useEffect(() => {
    if (!draft.categoryId) return;
    const categoryId = draft.categoryId;
    const controller = new AbortController();
    setClassError(false);
    setOfferClasses([]);
    api<{items: OfferClass[]}>(`/plants/offer-classes?categoryId=${encodeURIComponent(categoryId)}`, {
      signal: controller.signal,
    }).then(({items}) => {
      if (controller.signal.aborted) return;
      setOfferClasses(items);
      setDraft((current) => current.categoryId !== categoryId ? current : ({
        ...current,
        offerClass: items.some((item) => item.code === current.offerClass) || current.presetId
          ? current.offerClass : items[0]?.code ?? "",
      }));
    }, () => {
      if (!controller.signal.aborted) setClassError(true);
    });
    return () => controller.abort();
  }, [draft.categoryId, classesRetry]);

  useEffect(() => {
    previousDraft = {buyer, draft};
  }, [buyer, draft]);

  const set = setup?.sets.find((item) => item.id === draft.setId);
  const example = setup?.examples.find((item) => item.id === draft.exampleId && item.setId === draft.setId);
  const categorySets = setup?.sets.filter((item) => item.categoryId === draft.categoryId) ?? [];
  const categoryExamples = setup?.examples.filter((item) => categorySets.some((config) => config.id === item.setId)) ?? [];
  const garden = setup?.gardens.find((item) => item.id === draft.gardenId);
  const preset = setup?.presets.find((item) => item.id === draft.presetId);
  const conditions = garden?.conditions ?? draft.conditions;
  const weightTerms = setup?.scales.find((item) => item.id === set?.weightScaleId)?.terms;
  const selectedPresetOptions = setup?.presets.filter((item) => item.gardenId === draft.gardenId && item.setId === draft.setId) ?? [];

  function update(values: Partial<Draft>) {
    setDraft((current) => ({...current, ...values}));
  }

  function go(step: number) {
    update({step});
    setSubmitError("");
    requestAnimationFrame(() => stepTitle.current?.focus());
  }

  function showError(text: string) {
    setSubmitError(text);
    requestAnimationFrame(() => failure.current?.focus());
  }

  function changeCategory(categoryId: string) {
    if (setup) update({...leaveExample(), ...forCategory(categoryId, setup)});
  }

  function leaveExample(): Partial<Draft> {
    return example ? {...emptyPreferences, conditions: {...emptyConditions}, mode: "SIMPLE", v: "0.5"} : {};
  }

  function changeSet(value: string) {
    const selected = setup?.examples.find((item) => item.id === value);
    update(selected ? exampleFields(selected) : {...emptyPreferences, ...leaveExample(), exampleId: "", setId: value});
    setSubmitError("");
  }

  function changePreset(id: string) {
    const item = setup?.presets.find((item) => item.id === id);
    if (!item) {
      update(emptyPreferences);
      return;
    }
    update({...preferenceFields(item.settings, item.weights), presetId: item.id, offerClass: item.settings.offerClass});
  }

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting) return;
    if (!set) { showError("Выберите опубликованный набор критериев."); return; }
    if (draft.step === 0) { go(1); return; }
    if (!draft.offerClass) { showError("Выберите класс предложения."); return; }
    const hasSoil = Boolean(conditions.soilCode && conditions.ph !== null && conditions.moistureCode);
    if (draft.checkWinter && conditions.winterMin === null) {
      showError("Для проверки зимостойкости укажите минимальную температуру на шаге «Участок».");
      return;
    }
    if (draft.checkLight && !conditions.lightCode) {
      showError("Для проверки освещённости укажите условия света на шаге «Участок».");
      return;
    }
    if (draft.checkSoil && !hasSoil) {
      showError("Для проверки почвы укажите тип, pH и влажность на шаге «Участок».");
      return;
    }
    if (draft.step === 1) { go(2); return; }

    const width = interval(draft.widthFrom, draft.widthTo);
    const height = interval(draft.heightFrom, draft.heightTo);
    if (width === false || height === false) {
      showError("Укажите обе границы желаемой высоты или ширины в порядке возрастания.");
      return;
    }
    const criteriaReady: Record<string, boolean> = {C7: Boolean(conditions.lightCode), C8: hasSoil, C10: Boolean(width || height)};
    const activeTerms = set.criteria.map((criterion) => {
      const explicit = draft.mode === "ADVANCED" ? draft.weights[criterion.code] : undefined;
      return explicit ?? (criteriaReady[criterion.code] === false ? "0" : criterion.defaultTermCode);
    });
    const inapplicable = set.criteria.find((criterion, index) => criteriaReady[criterion.code] === false && activeTerms[index] !== "0");
    if (inapplicable) {
      showError(`Для критерия «${inapplicable.name}» заполните условия участка или выберите «Не учитывать».`);
      return;
    }
    if (activeTerms.every((term) => term === "0")) { showError("Оставьте хотя бы один положительный вес."); return; }

    // The sample configuration uses the research contract even when using the simple form.
    const mode = set.provenance === "DEMO" ? "RESEARCH" : draft.mode;
    const overrides = draft.mode === "ADVANCED" || (mode === "RESEARCH" && preset)
      ? Object.fromEntries(set.criteria.flatMap((criterion, index) => {
        if (!preset && !Object.hasOwn(draft.weights, criterion.code)) return [];
        const value = activeTerms[index];
        return [[criterion.code, value === "0" ? 0 : value]];
      })) : {};
    const body = {
      setId: set.id, mode, offerClass: draft.offerClass,
      ...(garden ? {gardenId: garden.id} : {inline: conditions}),
      ...(preset ? {preferenceId: preset.id} : {}),
      ...(mode !== "SIMPLE" ? {v: draft.mode === "ADVANCED" ? draft.v : "0.5"} : {}),
      overrides: {
        settings: {
          maxBudget: draft.budget || null, requireAvailable: draft.available, requireWinter: draft.checkWinter,
          requireLight: draft.checkLight, requireSoil: draft.checkSoil, desiredWidth: width, desiredHeight: height,
        },
        weights: overrides,
      },
    };
    setSubmitError("");
    setSubmitting(true);
    try {
      const serialized = JSON.stringify(body);
      if (buyer && idempotency.current?.body !== serialized) {
        idempotency.current = {body: serialized, key: crypto.randomUUID()};
      }
      const result = await api<Recommendation>("/recommendations", {
        method: "POST", body,
        headers: buyer && idempotency.current ? {"Idempotency-Key": idempotency.current.key} : undefined,
      });
      if (mounted.current) {
        previousDraft = {buyer, draft};
        window.location.hash = `#result/${result.id}`;
      }
    } catch (error) {
      if (mounted.current) showError(recommendationError(error));
    } finally {
      if (mounted.current) setSubmitting(false);
    }
  }


  return <div className="selection-page">
    <a className="selection-back" href="#catalog">← Каталог</a>
    <div className="selection-heading"><div>
      <h1>Подбор для вашего сада</h1>
      <p>Укажите условия участка, ограничения и важность критериев.</p>
    </div></div>
    {initialError && <div className="selection-notice" role="alert">
      <p>{initialError}</p><button className="selection-button" type="button" onClick={() => setRetry(retry + 1)}>Повторить</button>
    </div>}
    {!setup && !initialError && <p role="status">Загружаем настройки подбора…</p>}
    {setup && <div className="selection-wizard-layout">
      <form className="selection-panel" onSubmit={(event) => void submit(event)}>
        <ol className="selection-steps" aria-label="Шаги подбора">
          {["Участок", "Ограничения", "Критерии"].map((label, index) => <li key={label}>
            <button type="button" onClick={() => go(index)} disabled={submitting || index > draft.step}
              aria-current={index === draft.step ? "step" : undefined}><span>{index + 1}</span> {label}</button>
          </li>)}
        </ol>
        {submitError && <div className="selection-error" ref={failure} tabIndex={-1} role="alert">{submitError}</div>}
        {draft.step === 0 && <fieldset className="selection-fields">
          <h2 tabIndex={-1} ref={stepTitle}>Условия участка</h2>
          <div className="selection-grid">
            <label>Категория <select value={draft.categoryId} onChange={(event) => changeCategory(event.target.value)} required>
              {!setup.categories.length && <option value="">Нет опубликованных категорий</option>}
              {setup.categories.map((category) => <option key={category.id} value={category.id}>{category.name}</option>)}
            </select></label>
            <label>Набор критериев <select value={draft.exampleId || draft.setId}
              onChange={(event) => changeSet(event.target.value)} aria-describedby={example ? "selection-example-description" : undefined} required>
              {!set && <option value="">Нет опубликованного набора</option>}
              {categoryExamples.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
              {categorySets.map((item) =>
                <option key={item.id} value={item.id}>{setLabel(item)}</option>
              )}
            </select></label>
            {example && <aside className="selection-example" role="region" aria-label="Описание примера">
              <p id="selection-example-description" aria-live="polite">{example.description}</p>
            </aside>}
            {buyer && <label>Профиль участка <select value={draft.gardenId} onChange={(event) => {
              update({...emptyPreferences, ...leaveExample(), exampleId: "", gardenId: event.target.value});
            }}>
              <option value="">{example ? "Условия из примера" : "Ввести условия вручную"}</option>
              {setup.gardens.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}
            </select></label>}
            {buyer && garden && <label>Профиль предпочтений <select value={draft.presetId} onChange={(event) => changePreset(event.target.value)}>
              <option value="">Настроить вручную</option>
              {selectedPresetOptions.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}
            </select></label>}
            {!garden && <ConditionFields value={draft.conditions} onChange={(conditions) => update({conditions})} />}
          </div>
          {garden && <p className="selection-muted">Для расчёта используются сохранённые условия участка «{garden.name}».</p>}
        </fieldset>}
        {draft.step === 1 && <fieldset className="selection-fields">
          <h2 tabIndex={-1} ref={stepTitle}>Обязательные ограничения</h2>
          <p>Сорт исключается, если предложение или условия участка не проходят проверку.</p>
          {classError && <div className="selection-error" role="alert">
            Не удалось загрузить классы предложений. <button className="selection-button selection-small" type="button"
              onClick={() => setClassesRetry(classesRetry + 1)}>Повторить</button>
          </div>}
          <div className="selection-grid">
            <label>Класс предложения <select required value={draft.offerClass} onChange={(event) => update({offerClass: event.target.value})}>
              {!draft.offerClass && <option value="">Выберите класс предложения</option>}
              {draft.offerClass && !offerClasses.some((item) => item.code === draft.offerClass) &&
                <option value={draft.offerClass}>{draft.offerClass}</option>}
              {offerClasses.map((item) => <option value={item.code} key={item.code}>{item.code} · контейнер {numberText(item.containerL)} л</option>)}
            </select></label>
            <NumberField label="Бюджет на растение, ₽" value={draft.budget} min={0} step="0.01"
              onChange={(budget) => update({budget})} />
          </div>
          {!offerClasses.length && !classError && !draft.offerClass && <p className="selection-muted">Для этой категории пока нет предложений.</p>}
          <div className="selection-checks">
            <Check label="Только в наличии" checked={draft.available} onChange={(available) => update({available})} />
            <Check label="Учитывать зимнюю температуру" checked={draft.checkWinter} onChange={(checkWinter) => update({checkWinter})} />
            <Check label="Требовать совместимый свет" checked={draft.checkLight} onChange={(checkLight) => update({checkLight})} />
            <Check label="Требовать совместимую почву" checked={draft.checkSoil} onChange={(checkSoil) => update({checkSoil})} />
          </div>
        </fieldset>}
        {draft.step === 2 && <fieldset className="selection-fields" disabled={submitting}>
          <h2 tabIndex={-1} ref={stepTitle}>Важность критериев</h2>
          <div className="selection-radios" aria-label="Режим подбора">
            <label><input type="radio" name="selection-mode" checked={draft.mode === "SIMPLE"}
              onChange={() => update({mode: "SIMPLE"})} /> Простой</label>
            <label><input type="radio" name="selection-mode" checked={draft.mode === "ADVANCED"}
              onChange={() => update({mode: "ADVANCED"})} /> Расширенный</label>
          </div>
          <p>{draft.mode === "SIMPLE" ? "Используются веса набора и стратегия v = 0,5."
            : "Выберите свои веса. Нулевой вес отключает критерий."}</p>
          <div className="selection-grid selection-dimensions">
            <NumberField label="Желаемая ширина от, м" min={0} step="0.001" value={draft.widthFrom} onChange={(widthFrom) => update({widthFrom})} />
            <NumberField label="Желаемая ширина до, м" min={0} step="0.001" value={draft.widthTo} onChange={(widthTo) => update({widthTo})} />
            <NumberField label="Желаемая высота от, м" min={0} step="0.001" value={draft.heightFrom} onChange={(heightFrom) => update({heightFrom})} />
            <NumberField label="Желаемая высота до, м" min={0} step="0.001" value={draft.heightTo} onChange={(heightTo) => update({heightTo})} />
          </div>
          {draft.mode === "ADVANCED" && <>
            <div className="selection-grid">
              {set?.criteria.map((criterion) => {
                const available = criterion.code === "C7" ? Boolean(conditions.lightCode)
                  : criterion.code === "C8" ? Boolean(conditions.soilCode && conditions.ph != null && conditions.moistureCode)
                  : criterion.code === "C10" ? Boolean((draft.widthFrom && draft.widthTo) || (draft.heightFrom && draft.heightTo))
                  : true;
                return <label key={criterion.code}>{criterion.name}
                  <select value={draft.weights[criterion.code] ?? (available ? criterion.defaultTermCode : "0")}
                    onChange={(event) => update({weights: {...draft.weights, [criterion.code]: event.target.value}})}>
                    <option value="0">Не учитывать</option>
                    {weightTerms?.map((term) => <option key={term.code} value={term.code}>{weightTermNames[term.code] ?? term.code}</option>)}
                  </select>
                  {!available && <small>Нужны дополнительные условия</small>}
                </label>;
              })}
            </div>
            <label className="selection-range">Стратегия v <output>{numberText(draft.v)}</output>
              <input aria-label="Стратегия v" type="range" min={0} max={1} step="0.01" value={draft.v} onChange={(event) => update({v: event.target.value})} />
              <span>Наибольший вклад <span>Суммарная оценка</span></span>
            </label>
          </>}
        </fieldset>}
        <div className="selection-actions">
          {draft.step > 0 && <button className="selection-button" type="button" disabled={submitting}
            onClick={() => go(draft.step - 1)}>← Назад</button>}
          <button className="selection-button selection-primary" disabled={submitting || !set} type="submit">
            {submitting ? "Рассчитываем подбор…" : draft.step === 2 ? "Подобрать сорта" : "Далее"}
          </button>
        </div>
      </form>
      <aside className="selection-panel selection-summary">
        <h2>Параметры подбора</h2>
        <dl>
          <div><dt>Категория</dt><dd>{setup.categories.find((category) => category.id === draft.categoryId)?.name ?? "—"}</dd></div>
          {set && <div><dt>Набор критериев</dt><dd>{example?.title ?? setLabel(set)}</dd></div>}
          <div><dt>Участок</dt><dd>{garden?.name ?? (example ? "Условия из примера" : "Ручной ввод")}</dd></div>
          <div><dt>Свет</dt><dd>{lightOptions.find(([value]) => value === conditions.lightCode)?.[1] ?? "Не указан"}</dd></div>
          <div><dt>Зимний минимум</dt><dd>{conditions.winterMin !== null ? `${numberText(conditions.winterMin)} °C` : "Не указан"}</dd></div>
          <div><dt>Бюджет</dt><dd>{draft.budget === "" ? "Без ограничения" : priceFormat.format(Number(draft.budget))}</dd></div>
          <div><dt>Режим</dt><dd>{draft.mode === "SIMPLE" ? "Простой" : "Расширенный"}</dd></div>
        </dl>
      </aside>
    </div>}
  </div>;
}

function interval(low: string, high: string): [string, string] | null | false {
  if (low === "" && high === "") return null;
  if (low === "" || high === "" || Number(low) > Number(high)) return false;
  return [low, high];
}

function NumberField({label, value, min, max, step, onChange}: {
  label: string; value: string; min: number; max?: number; step: string; onChange: (value: string) => void;
}) {
  return <label>{label} <input type="number" value={value} min={min} max={max} step={step}
    onChange={(event) => onChange(event.target.value)} /></label>;
}

function Check({label, checked, onChange}: {label: string; checked: boolean; onChange: (value: boolean) => void}) {
  return <label><input type="checkbox" checked={checked} onChange={(event) => onChange(event.target.checked)} /> {label}</label>;
}

function ConditionFields({value, onChange}: {value: Conditions; onChange: (value: Conditions) => void}) {
  const change = (key: keyof Conditions, raw: string) => onChange({...value, [key]: raw === "" ? null : raw});
  const selectField = (key: keyof Conditions, label: string, options: string[][]) => <label>{label}
    <select value={value[key] ?? ""} onChange={(event) => change(key, event.target.value)}>
      <option value="">Не указано</option>
      {options.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
    </select>
  </label>;
  return <>
    <NumberField label="Минимум зимой, °C" value={value.winterMin ?? ""} min={-80} max={20} step="0.01"
      onChange={(raw) => change("winterMin", raw)} />
    {selectField("lightCode", "Освещённость", lightOptions)}
    {selectField("soilCode", "Тип почвы", soilOptions)}
    <NumberField label="Кислотность, pH" value={value.ph ?? ""} min={0} max={14} step="0.01"
      onChange={(raw) => change("ph", raw)} />
    {selectField("moistureCode", "Влажность", moistureOptions)}
    <NumberField label="Доступная площадь, м²" value={value.area ?? ""} min={0.001} step="0.001" onChange={(raw) => change("area", raw)} />
    <NumberField label="Предельная высота, м" value={value.heightLimit ?? ""} min={0.001} step="0.001"
      onChange={(raw) => change("heightLimit", raw)} />
    <NumberField label="Предельная ширина, м" value={value.widthLimit ?? ""} min={0.001} step="0.001"
      onChange={(raw) => change("widthLimit", raw)} />
  </>;
}

function recommendationError(error: unknown) {
  if (error instanceof ApiError && error.status === 422) {
    const fields = error.fieldErrors?.map((item) => (item.field ?? "").toLowerCase()) ?? [];
    if (fields.some((field) => field.includes("budget"))) return "Проверьте сумму бюджета. Используйте не более двух знаков после запятой.";
    if (fields.some((field) => field.includes("weights"))) return "Проверьте выбранные веса критериев.";
    if (fields.some((field) => field.includes("inline"))) return "Проверьте значения условий на шаге «Участок».";
    return "Проверьте класс предложения, заполненность условий и веса критериев.";
  }
  return errorMessage(error, "Не удалось выполнить подбор. Повторите отправку.");
}
