import { useEffect, useState } from "react";
import { api, errorText } from "./api";
import { PlantPhoto } from "./Catalog";
import { numberText, priceFormat } from "./selectionData";
import type { Recommendation, Trace } from "./selectionData";

const reasons: Record<string, string> = {
  ABOVE_BUDGET: "Выше бюджета", OFFER_CLASS_UNAVAILABLE: "Нет предложения выбранного класса",
  OUT_OF_STOCK: "Нет в наличии", WINTER_LIMIT: "Недостаточная зимостойкость",
  WINTER_UNKNOWN: "Нет данных о зимостойкости", CRITERION_VALUE_UNKNOWN: "Нет значения критерия",
  EXPERT_PANEL_INCOMPLETE: "Экспертная панель заполнена частично",
  LIGHT_INCOMPATIBLE: "Освещённость не подходит", SOIL_INCOMPATIBLE: "Почва не подходит",
  HEIGHT_LIMIT: "Превышена высота", WIDTH_LIMIT: "Превышена ширина", AREA_LIMIT: "Недостаточно места",
  HEIGHT_UNKNOWN: "Нет данных о высоте взрослого куста",
  WIDTH_UNKNOWN: "Нет данных о ширине взрослого куста",
  AREA_UNKNOWN: "Нет данных о ширине взрослого куста",
  LIGHT_UNKNOWN: "Нет данных о подходящем освещении",
  SOIL_UNKNOWN: "Нет данных о подходящей почве и влажности",
  PURPOSE_UNKNOWN: "Нет данных о применении в посадках",
  PURPOSE_INCOMPATIBLE: "Сорт не подходит для выбранного типа посадки",
};

export function ExcludedPlants({items}: {items: Recommendation["excluded"]}) {
  if (!items.length) return null;
  return <details className="panel result-exclusions">
    <summary>Исключённые сорта ({items.length})</summary>
    <p>Если для обязательной проверки не хватает сведений о сорте, он исключается из подбора. Для расчёта площади нужна ширина взрослого куста.</p>
    <ul>{items.map((item) => {
      const labels = new Set(item.reasons.map(({code, criterion}) =>
        (reasons[code] ?? "Причина не указана") + (criterion ? ` (${criterion})` : "")));
      return <li key={item.plantId}><strong>{item.plantLabel}</strong> · {[...labels].join(", ")}</li>;
    })}</ul>
  </details>;
}

function initialSelection(id: string) {
  try {
    const value = JSON.parse(sessionStorage.getItem("plantselect:compare:" + id) ?? "[]");
    return Array.isArray(value) ? value.filter((item): item is string => typeof item === "string").slice(0, 3) : [];
  } catch { return []; }
}

export function Results({resultId, compare}: {resultId: string; compare?: boolean; buyer?: boolean}) {
  const [result, setResult] = useState<Recommendation>();
  const [trace, setTrace] = useState<Trace>();
  const [error, setError] = useState("");
  const [traceError, setTraceError] = useState("");
  const [selected, setSelected] = useState(() => initialSelection(resultId));
  useEffect(() => {
    const controller = new AbortController();
    api<Recommendation>("/recommendations/" + resultId, {signal: controller.signal}).then(setResult)
      .catch((failure) => { if (!controller.signal.aborted) setError(errorText(failure)); });
    return () => controller.abort();
  }, [resultId]);
  useEffect(() => {
    if (!compare || !result?.traceAvailable) return;
    const controller = new AbortController();
    api<Trace>("/recommendations/" + resultId + "/trace", {signal: controller.signal}).then(setTrace)
      .catch((failure) => { if (!controller.signal.aborted) setTraceError(errorText(failure)); });
    return () => controller.abort();
  }, [compare, resultId, result?.traceAvailable]);

  const toggle = (id: string) => {
    const next = selected.includes(id) ? selected.filter((item) => item !== id) : [...selected, id].slice(0, 3);
    setSelected(next);
    try { sessionStorage.setItem("plantselect:compare:" + resultId, JSON.stringify(next)); } catch {}
  };

  return <section className="selection-page">
    <a className="back-link" href={compare ? "#result/" + resultId : "#wizard"}>{compare ? "← Результат" : "← Изменить параметры"}</a>
    <div className="result-heading">
      <div>
        <h1>{compare ? "Сравнение сортов" : "Результат подбора"}</h1>
        {result && <p>{result.outcome === "EMPTY" ? "Проверьте обязательные ограничения." : `Подходящих сортов — ${result.ranking.length}`}</p>}
      </div>
      {!compare && result && <div className="result-actions">
        {result.traceAvailable && <a className="button button-outline" href={"#analysis/" + resultId}>Объяснение расчёта</a>}
        {selected.length >= 2 && <a className="button button-forest" href={"#compare/" + resultId}>Сравнить ({selected.length})</a>}
      </div>}
    </div>
    {!result && !error && <p role="status">Загружаем результат…</p>}
    {error && <div className="notice" role="alert">{error} <a href="#wizard">Начать новый подбор</a></div>}
    {result && !compare && <>
      {result.outcome === "EMPTY" && <section className="notice"><h2>Нет подходящих предложений</h2><a href="#wizard">Изменить параметры</a></section>}
      <div className="result-list">{result.ranking.map((item) => <article className="panel result-card" key={item.plantId}>
        <span className="result-position">№ {item.rankQ}</span>
        <PlantPhoto label={item.plantLabel} className="result-photo" />
        <div><h2><a href={"#plant/" + item.plantId}>{item.plantLabel}</a></h2>
          {result.compromise.includes(item.plantId) && <span className="result-compromise">Компромиссный вариант</span>}</div>
        <strong>{priceFormat.format(Number(item.offer.price))}</strong>
        <div>Q {numberText(item.q)}</div>
        <label><input type="checkbox" aria-label={"Сравнить " + item.plantLabel} checked={selected.includes(item.plantId)}
          disabled={selected.length >= 3 && !selected.includes(item.plantId)} onChange={() => toggle(item.plantId)} /> Сравнить</label>
      </article>)}</div>
      <ExcludedPlants items={result.excluded} />
    </>}
    {result && compare && (() => {
      const shown = result.ranking.filter((item) => selected.includes(item.plantId));
      if (shown.length < 2) return <p className="notice">Выберите хотя бы два сорта в результате подбора.</p>;
      return <div className="panel comparison-panel">
        {traceError && <p role="alert">{traceError}</p>}
        <table><thead><tr><th scope="col">Показатель</th>{shown.map((item) => <th scope="col" key={item.plantId}>{item.plantLabel}
          <button type="button" className="button button-outline" aria-label={"Убрать " + item.plantLabel} onClick={() => toggle(item.plantId)}>×</button></th>)}</tr></thead>
          <tbody>
            <tr><th scope="row">Цена</th>{shown.map((item) => <td key={item.plantId}>{priceFormat.format(Number(item.offer.price))}</td>)}</tr>
            {(["q", "s", "r"] as const).map((metric) => <tr key={metric}><th scope="row">{metric.toUpperCase()}</th>
              {shown.map((item) => <td key={item.plantId}>{numberText(item[metric])}</td>)}</tr>)}
            {trace?.criteria.map((criterion) => <tr key={criterion.code}><th scope="row">{criterion.name}{criterion.unit ? " · " + criterion.unit : ""}</th>
              {shown.map((item) => <td key={item.plantId}>{numberText(trace.matrix.find((cell) => cell.plantId === item.plantId && cell.criterion === criterion.code)?.crisp)}</td>)}</tr>)}
          </tbody></table>
      </div>;
    })()}
  </section>;
}
