import { Fragment, useEffect, useRef, useState, type FormEvent } from "react";
import { api, errorText } from "./api";
import { numberText, strategyText, weightTermNames, type Recommendation, type Trace } from "./selectionData";

type ScenarioInput = {id: number; v: string; weights: Record<string, string | 0>};
type Ranking = Pick<Recommendation, "ranking" | "compromise">;
type ScenarioError = {code: string; fieldErrors: {field: string; code: string}[]};
type ScenarioResult = {index: number} & (Ranking & {v: string} | {error: ScenarioError});
type Series = Ranking & {key: string; name: string; v: string};

const MAX_SCENARIOS = 8;

function scenarioErrorText(error: ScenarioError) {
  if (error.code === "ALL_ZERO_WEIGHTS") return "Задайте положительный вес хотя бы одному критерию.";
  if (error.fieldErrors.some((field) => field.field === "v")) return "Укажите число от 0 до 1 для стратегии v.";
  if (["UNKNOWN_WEIGHT_TERM", "INACTIVE_CRITERION"].includes(error.code)) return "Выберите веса из шкалы этого расчёта.";
  return "Проверьте параметры сценария.";
}

function RankChart({baseline, series}: {baseline: Ranking; series: Series[]}) {
  const columns = series.map((entry) => new Map(entry.ranking.map(({plantId, rankQ}) => [plantId, rankQ])));
  return <figure className="analysis-chart">
    <figcaption>Изменение мест <span>Чем длиннее полоса, тем выше место.</span></figcaption>
    <div className="scroll-table" tabIndex={0} role="region" aria-label="График рейтингов">
      <div role="img" aria-label="Изменение мест" className="analysis-chart-grid"
        style={{gridTemplateColumns: `minmax(9rem, 1fr) repeat(${series.length}, minmax(7.5rem, 1fr))`}}>
        <span className="analysis-chart-heading">Сорт</span>
        {series.map((entry) => <span className="analysis-chart-heading" key={entry.key}>{entry.name}
          <small>v = {strategyText(entry.v)}</small></span>)}
        {baseline.ranking.map((plant) => <Fragment key={plant.plantId}>
          <span className="analysis-chart-label">{plant.plantLabel}</span>
          {series.map((entry, index) => {
            const rank = columns[index].get(plant.plantId);
            if (rank === undefined) return <span key={entry.key}>—</span>;
            const width = 100 * (entry.ranking.length + 1 - rank) / entry.ranking.length;
            return <div key={entry.key} className="analysis-chart-point" data-plant-id={plant.plantId}
              data-scenario-id={entry.key} data-rank={rank}>
              <span>{rank}</span><div className="analysis-chart-track">
                <div className="analysis-chart-bar" style={{width: `${width}%`}} />
              </div>
            </div>;
          })}
        </Fragment>)}
      </div>
    </div>
  </figure>;
}

function RankingComparison({baseline, series}: {baseline: Ranking; series: Series[]}) {
  const originalRanks = new Map(baseline.ranking.map(({plantId, rankQ}) => [plantId, rankQ]));
  return <div className="scroll-table" tabIndex={0} role="region" aria-label="Таблица рейтингов">
    <table className="analysis-table analysis-ranking">
      <caption>Сравнение сценариев</caption>
      <thead><tr>{["Сценарий", "Сорт", "Место по Q", "Изменение места", "S", "R", "Q", "Компромисс"]
        .map((label) => <th key={label} scope="col">{label}</th>)}</tr></thead>
      {series.map((entry) => <tbody key={entry.key}>
        {entry.ranking.map((plant) => {
          const gain = (originalRanks.get(plant.plantId) ?? plant.rankQ) - plant.rankQ;
          const compromise = entry.compromise.includes(plant.plantId);
          return <tr key={plant.plantId}>
            <td>{entry.name}<small>v = {strategyText(entry.v)}</small></td>
            <th scope="row">{plant.plantLabel}</th>
            <td>{plant.rankQ}</td>
            <td>{entry.key === "baseline" ? "—" : gain > 0 ? `↑ ${gain}` : gain < 0 ? `↓ ${-gain}` : "0"}</td>
            <td>{numberText(plant.s)}</td><td>{numberText(plant.r)}</td><td>{numberText(plant.q)}</td>
            <td>{compromise ? <span className="result-compromise">Да</span> : "Нет"}</td>
          </tr>;
        })}
      </tbody>)}
    </table>
  </div>;
}

export function Sensitivity({result, trace}: {result: Recommendation; trace: Trace}) {
  const [inputs, setInputs] = useState<ScenarioInput[]>(() => ["0", "0.5", "1"].map((v, index) => ({id: index + 1, v, weights: {}})));
  const [evaluated, setEvaluated] = useState<ScenarioResult[]>([]);
  const [pending, setPending] = useState(false);
  const [requestError, setRequestError] = useState("");
  const nextId = useRef(4);
  const request = useRef<AbortController | null>(null);
  useEffect(() => () => request.current?.abort(), []);

  const series: Series[] = [{key: "baseline", name: "Исходный", v: trace.v, ranking: result.ranking, compromise: result.compromise}];
  for (const scenario of evaluated) {
    const input = inputs[scenario.index];
    if (input && "ranking" in scenario) series.push({...scenario, key: String(input.id), name: `Сценарий ${input.id}`});
  }

  function changeInputs(next: ScenarioInput[]) {
    setInputs(next);
    setEvaluated([]);
    setRequestError("");
  }

  async function compare(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setPending(true);
    setEvaluated([]);
    setRequestError("");
    try {
      const {scenarios} = await api<{scenarios: ScenarioResult[]}>(`/recommendations/${result.id}/sensitivity`, {
        method: "POST", signal: controller.signal,
        body: {scenarios: inputs.map(({v, weights}) => ({v: v.trim().replace(",", "."), weights}))},
      });
      if (!controller.signal.aborted) setEvaluated(scenarios);
    } catch (error) {
      if (!controller.signal.aborted) setRequestError(errorText(error));
    } finally {
      request.current = null;
      if (!controller.signal.aborted) setPending(false);
    }
  }

  return <section className="panel analysis-panel" aria-labelledby="sensitivity-title">
    <h2 id="sensitivity-title" tabIndex={-1}>Анализ чувствительности</h2>
    <p>Меняйте приоритеты на данных исходного расчёта. При v = 0 важнее наибольшая потеря R, при v = 1 — сумма потерь S.</p>
    <form className="analysis-sensitivity-form" onSubmit={compare} noValidate aria-busy={pending}>
      <div className="analysis-scenarios">{inputs.map((input, index) => {
        const update = (next: ScenarioInput) => changeInputs(inputs.map((item) => item.id === next.id ? next : item));
        const evaluation = evaluated.find((entry) => entry.index === index);
        const error = evaluation && "error" in evaluation ? evaluation.error : undefined;
        const errorId = `scenario-error-${input.id}`;
        function fieldError(field: string) {
          return error?.fieldErrors.some((issue) => issue.field === field) || undefined;
        }
        return <fieldset key={input.id} className="analysis-scenario stack" disabled={pending}>
          <legend>Сценарий {input.id}</legend>
          <label>Стратегия v<input inputMode="decimal" value={input.v}
            aria-invalid={fieldError("v")} aria-describedby={fieldError("v") ? errorId : undefined}
            onChange={(event) => update({...input, v: event.target.value})} /></label>
          {trace.criteria.map((criterion) => {
            const invalid = fieldError(`weights.${criterion.code}`) || fieldError("weights");
            return <label key={criterion.code}>{criterion.name}
              <select value={input.weights[criterion.code] ?? criterion.weightTerm}
                aria-invalid={invalid} aria-describedby={invalid ? errorId : undefined}
                onChange={(event) => update({...input, weights: {...input.weights,
                  [criterion.code]: event.target.value === "0" ? 0 : event.target.value,
                }})}>
                <option value="0">Нулевой вес</option>
                {(trace.weightTerms ?? [criterion.weightTerm]).map((term) =>
                  <option value={term} key={term}>{weightTermNames[term] ?? term}</option>)}
              </select>
            </label>;
          })}
          {error && <p id={errorId} className="inline-error" role="alert">{scenarioErrorText(error)}</p>}
          {inputs.length > 1 && <button className="analysis-remove" type="button"
            aria-label={`Удалить сценарий ${input.id}`}
            onClick={() => changeInputs(inputs.filter((item) => item.id !== input.id))}>Удалить</button>}
        </fieldset>;
      })}</div>
      <div className="analysis-form-actions">
        <button type="button" className="button button-outline" disabled={pending || inputs.length >= MAX_SCENARIOS}
          onClick={() => changeInputs([...inputs, {id: nextId.current++, v: trace.v, weights: {}}])}>Добавить сценарий</button>
        <button type="submit" className="button button-forest" disabled={pending}>
          {pending ? "Рассчитываем…" : "Сравнить сценарии"}
        </button>
      </div>
    </form>
    {requestError && <p className="inline-error" role="alert">{requestError}</p>}
    {evaluated.length > 0 && <p className="visually-hidden" role="status">Сценариев рассчитано · {series.length - 1} из {evaluated.length}</p>}
    {series.length > 1 && <RankChart baseline={result} series={series} />}
    <RankingComparison baseline={result} series={series} />
  </section>;
}
