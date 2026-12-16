import { useEffect, useState } from "react";
import { api, errorText } from "./api";
import { ExcludedPlants } from "./Results";
import { Sensitivity } from "./Sensitivity";
import { numberText, strategyText, weightTermNames, type Recommendation, type Trace } from "./selectionData";
import "./analysis.css";

function TraceMatrix({trace, ranking}: {trace: Trace; ranking: Recommendation["ranking"]}) {
  const [plantId, setPlantId] = useState("");
  const [criterionCode, setCriterionCode] = useState("");
  const criteria = new Map(trace.criteria.map((criterion) => [criterion.code, criterion]));
  const plants = new Map(ranking.map((plant) => [plant.plantId, plant.plantLabel]));
  const matrix = trace.matrix.filter((cell) => (!plantId || cell.plantId === plantId)
    && (!criterionCode || cell.criterion === criterionCode));

  return <section className="panel analysis-panel" aria-labelledby="matrix-title">
    <h2 id="matrix-title">Матрица расчёта</h2>
    <p>Показатель S — сумма вкладов по критериям, R — наибольший вклад. Место определяется по Q.</p>
    <div className="fields analysis-filters">
      <label>Сорт<select value={plantId} onChange={(event) => setPlantId(event.target.value)}>
        <option value="">Все сорта</option>
        {ranking.map((plant) => <option key={plant.plantId} value={plant.plantId}>{plant.plantLabel}</option>)}
      </select></label>
      <label>Критерий<select value={criterionCode} onChange={(event) => setCriterionCode(event.target.value)}>
        <option value="">Все критерии</option>
        {trace.criteria.map((criterion) => <option key={criterion.code} value={criterion.code}>{criterion.name}</option>)}
      </select></label>
    </div>
    {matrix.length ? <div className="analysis-matrix" tabIndex={0} role="region" aria-label="Матрица расчёта">
      <table className="analysis-table">
        <thead><tr>{["Сорт", "Критерий", "Вес", "Нечёткая оценка", "Числовая оценка", "Лучшее / худшее", "Вклад в S и R"]
          .map((label) => <th key={label} scope="col">{label}</th>)}</tr></thead>
        <tbody>{matrix.map((cell) => {
          const criterion = criteria.get(cell.criterion);
          const extrema = trace.extrema[cell.criterion];
          return <tr key={cell.plantId + ":" + cell.criterion}>
            <th scope="row">{plants.get(cell.plantId)}</th>
            <td>{criterion?.name ?? cell.criterion}
              {criterion && <small>{criterion.direction === "MIN" ? "Минимум" : "Максимум"}{criterion.unit && ` · ${criterion.unit}`}</small>}
            </td>
            <td>{numberText(trace.weights[cell.criterion])}
              {criterion && <small>{weightTermNames[criterion.weightTerm] ?? criterion.weightTerm}</small>}
            </td>
            <td className="analysis-numbers">({cell.aggregated.map(numberText).join(" · ")})</td>
            <td>{numberText(cell.crisp)}</td>
            <td className="analysis-numbers">{numberText(extrema?.best)} / {numberText(extrema?.worst)}</td>
            <td>{numberText(cell.loss)}</td>
          </tr>;
        })}</tbody>
      </table>
    </div> : <p className="notice">Для этих фильтров нет оценок.</p>}
    {!!trace.disabledCriteria.length && <details className="analysis-disabled">
      <summary>Критерии вне расчёта ({trace.disabledCriteria.length})</summary>
      <ul>{trace.disabledCriteria.map(({code, reason}) => <li key={code}>
        {code} · {reason === "ZERO_WEIGHT" ? "Нулевой вес" : "Недостаточно данных об участке"}
      </li>)}</ul>
    </details>}
  </section>;
}

function CompromiseChecks({trace, result}: {trace: Trace; result: Recommendation}) {
  const {acceptableAdvantage, acceptableStability, dq} = trace.checks;
  const labels = result.ranking.filter((plant) => result.compromise.includes(plant.plantId)).map((plant) => plant.plantLabel);
  return <section className="panel analysis-panel" aria-labelledby="compromise-title">
    <h2 id="compromise-title">Проверка компромисса</h2>
    <div className="analysis-checks">
      <div><h3>C1 · Достаточное преимущество</h3>
        <strong>{acceptableAdvantage ? "Выполнено" : "Не выполнено"}</strong>
        <p>Разность Q двух лучших сортов должна быть не меньше порога DQ = {numberText(dq)}.</p>
      </div>
      <div><h3>C2 · Устойчивость</h3>
        <strong>{acceptableStability ? "Выполнено" : "Не выполнено"}</strong>
        <p>Лидер по Q должен также иметь минимальное значение S или R.</p>
      </div>
    </div>
    <p>Компромиссный набор · <strong>{labels.join(", ")}</strong></p>
  </section>;
}

export function Analysis({resultId}: {resultId: string}) {
  const [result, setResult] = useState<Recommendation>();
  const [trace, setTrace] = useState<Trace>();
  const [error, setError] = useState("");
  useEffect(() => {
    const controller = new AbortController();
    const path = "/recommendations/" + resultId;
    (async () => {
      const current = await api<Recommendation>(path, {signal: controller.signal});
      setResult(current);
      if (current.traceAvailable) setTrace(await api<Trace>(path + "/trace", {signal: controller.signal}));
    })().catch((failure) => { if (!controller.signal.aborted) setError(errorText(failure)); });
    return () => controller.abort();
  }, [resultId]);

  return <section className="selection-page analysis-page">
    <a className="back-link" href={"#result/" + resultId}>← Результат подбора</a>
    <div className="result-heading">
      <div><h1>Объяснение расчёта</h1>
        {trace && <p>Исходный расчёт · стратегия v = {strategyText(trace.v)}</p>}
      </div>
      {trace && result?.outcome === "RANKED" && <button className="button button-outline" type="button"
        onClick={() => document.getElementById("sensitivity-title")?.focus()}>Перейти к анализу чувствительности</button>}
    </div>
    {error && <p className="inline-error" role="alert">{error}</p>}
    {!error && (!result || (result.traceAvailable && !trace)) && <p role="status">Загружаем трассу расчёта…</p>}
    {result && !result.traceAvailable && <p className="notice">Для этого результата трасса недоступна.</p>}
    {result?.outcome === "EMPTY" && <p className="notice">Нет подходящих сортов. Проверьте причины исключения.</p>}
    {result?.outcome === "SINGLE" && <p className="notice">Подошёл один сорт. Для сравнения сценариев нужны хотя бы два.</p>}
    {trace && result && <>
      {result.outcome === "RANKED" && <CompromiseChecks trace={trace} result={result} />}
      {!!trace.matrix.length && <TraceMatrix trace={trace} ranking={result.ranking} />}
      {result.outcome === "RANKED" && <Sensitivity result={result} trace={trace} />}
    </>}
    {result && <ExcludedPlants items={result.excluded} />}
  </section>;
}
