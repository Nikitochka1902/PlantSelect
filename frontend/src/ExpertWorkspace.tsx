import { useCallback, useState } from "react";
import { api, displaySource } from "./api";
import {
  Feedback, FormShell, ResourceStatus, allRows, formText, formattedDate, plantLabel,
  scoreNames, useAction, useResource, useRows, useSets,
} from "./workspaceShared";
import type { Category, CriteriaSet, PlantRow, Scale, WorkspaceUser } from "./workspaceShared";

type Assessment = {
  id: string; setId: string; criterionId: string; plantId: string; expertId: string;
  version: number; revision: number; scaleId: string; termCode: string;
  source: string; comment: string; revisedAt: string;
};
type Coverage = {
  id: string; cultivar: string; complete: boolean;
  criteria: { criterionId: string; code: string; expected: number; received: number; complete: boolean; disagreement: boolean }[];
};

export default function ExpertWorkspace({ user }: { user: WorkspaceUser }) {
  const availableSets = useSets();
  const categories = useRows<Category>("/categories");
  const [selectedId, setSelectedId] = useState("");
  const set = availableSets.value?.find((item) => item.id === selectedId) ?? availableSets.value?.[0];
  return <>
    <div className="workspace-section-heading">
      <h2>Оценки сортов</h2>
      <label className="workspace-filter">Набор критериев
        <select value={set?.id ?? ""} onChange={(event) => setSelectedId(event.target.value)} disabled={!set}>
          {!set && <option value="">Нет опубликованных наборов</option>}
          {availableSets.value?.map((item) => <option value={item.id} key={item.id}>
            {categories.value?.find((category) => category.id === item.categoryId)?.name ?? "Набор критериев"}
            {" · Версия " + item.version + (item.provenance === "REAL" ? " · Рабочий" : " · Учебный")}
          </option>)}
        </select>
      </label>
    </div>
    <ResourceStatus state={availableSets} />
    <ResourceStatus state={categories} />
    {availableSets.value?.length === 0 && <p className="notice">После публикации набора здесь появятся критерии и список сортов.</p>}
    {set && <ExpertPanel key={set.id} set={set} user={user} />}
  </>;
}

function ExpertPanel({ set, user }: { set: CriteriaSet; user: WorkspaceUser }) {
  const queries = useResource(useCallback(async (signal) => {
    const [plants, scales, assessments, coverage] = await Promise.all([
      allRows<PlantRow>("/plants?categoryId=" + set.categoryId, signal),
      allRows<Scale>("/linguistic-scales?purpose=RATING", signal),
      allRows<Assessment>("/expert-assessments?setId=" + set.id, signal),
      allRows<Coverage>("/expert-assessments/coverage?setId=" + set.id, signal),
    ]);
    return { plants, scales, assessments, coverage };
  }, [set.categoryId, set.id]));
  const [editing, setEditing] = useState<"new" | Assessment | null>(null);
  const [showHistory, setShowHistory] = useState<string | null>(null);
  const action = useAction();
  const canWrite = user.roles.includes("EXPERT");
  const data = queries.value;
  const criteria = set.criteria.filter((criterion) => criterion.assessmentScaleId);
  return <>
    <Feedback action={action} />
    <ResourceStatus state={queries} />
    {data && <>
      {canWrite && <div className="workspace-action-line"><button className="button button-forest" type="button"
        onClick={() => setEditing("new")} disabled={action.busy || !data.plants.length}>Новая оценка</button></div>}
      {editing && <AssessmentForm key={editing === "new" ? "new" : editing.id + editing.version}
        plants={data.plants} set={set} scales={data.scales} item={editing === "new" ? undefined : editing}
        cancel={() => setEditing(null)} busy={action.busy}
        save={(values) => void action.run(async () => {
          if (editing === "new") await api("/expert-assessments", { method: "POST", body: { ...values, setId: set.id } });
          else {
            const { term, source, comment } = values;
            await api("/expert-assessments/" + editing.id, {
              method: "PATCH", body: { expectedVersion: editing.version, term, source, comment },
            });
          }
          setEditing(null);
          queries.refresh();
        }, editing === "new" ? "Оценка сохранена." : "Новая ревизия сохранена.")} />}
      <details className="panel workspace-form workspace-coverage">
        <summary>Полнота экспертных оценок</summary>
        <p className="field-help">Получено оценок из ожидаемого количества.</p>
        <div className="scroll-table"><table>
          <thead><tr><th scope="col">Сорт</th>{criteria.map((criterion) => <th scope="col" key={criterion.id}>{criterion.name}</th>)}</tr></thead>
          <tbody>{data.coverage.map((row) => <tr key={row.id}><th scope="row">{row.cultivar}</th>
            {criteria.map((criterion) => {
              const entry = row.criteria.find((cell) => cell.criterionId === criterion.id);
              return <td key={criterion.id}>{entry ? entry.received + " из " + entry.expected : "—"}
                {entry?.disagreement && <small className="workspace-cell-note">Есть разногласия</small>}
              </td>;
            })}</tr>)}</tbody>
        </table></div>
        {data.coverage.length === 0 && <p className="field-help">Для этой категории пока нет опубликованных сортов.</p>}
      </details>
      <div className="workspace-list">
        {data.assessments.length === 0 && <p className="notice">Оценок по этому набору пока нет.</p>}
        {data.assessments.map((item) => {
          const plant = data.plants.find((row) => row.id === item.plantId);
          const criterion = set.criteria.find((row) => row.id === item.criterionId);
          return <article className="panel workspace-list-item workspace-assessment" key={item.id}>
            <div><h3>{plant ? plantLabel(plant) : "Сорт из каталога"}</h3>
              <p>{criterion?.name ?? "Критерий"} · {scoreNames[item.termCode] ?? item.termCode} · Ревизия {item.revision}</p></div>
            <div className="workspace-actions">
              {canWrite && item.expertId === user.id && <button className="button button-outline" type="button"
                disabled={action.busy} onClick={() => setEditing(item)}>Пересмотреть</button>}
              <button className="button button-outline" type="button" aria-expanded={showHistory === item.id}
                onClick={() => setShowHistory(showHistory === item.id ? null : item.id)}>История оценок</button>
            </div>
            {showHistory === item.id && <AssessmentHistory id={item.id} revision={item.revision} />}
          </article>;
        })}
      </div>
    </>}
  </>;
}

function AssessmentHistory({ id, revision }: { id: string; revision: number }) {
  const history = useResource(useCallback((signal) =>
    api<Assessment[]>("/expert-assessments/" + id + "/revisions", { signal }), [id, revision]));
  return <div className="workspace-assessment-history">
    <ResourceStatus state={history} />
    {history.value && <ol>{history.value.map((row) => <li key={row.revision}>
      <strong>Ревизия {row.revision} · {scoreNames[row.termCode] ?? row.termCode}</strong>
      <time dateTime={row.revisedAt}>{formattedDate(row.revisedAt)}</time>
      <p>{displaySource(row.comment)}</p>
      <p>{displaySource(row.source)}</p>
    </li>)}</ol>}
  </div>;
}

function AssessmentForm({ set, plants, scales, item, busy, save, cancel }: {
  set: CriteriaSet; plants: PlantRow[]; scales: Scale[]; item?: Assessment; busy: boolean;
  save: (values: { plantId: string; criterionVersionId: string; scaleVersionId: string; term: string; source: string; comment: string }) => void;
  cancel: () => void;
}) {
  const criteria = set.criteria.filter((criterion) => criterion.assessmentScaleId);
  const [criterionId, setCriterionId] = useState(item?.criterionId ?? criteria[0]?.id ?? "");
  const criterion = criteria.find((row) => row.id === criterionId);
  const scale = scales.find((row) => row.id === criterion?.assessmentScaleId);
  const visibleSource = item ? displaySource(item.source) : "";
  const visibleComment = item ? displaySource(item.comment) : "";
  return <FormShell title={item ? "Пересмотр оценки" : "Новая экспертная оценка"} cancel={cancel} busy={busy}
    submit="Сохранить оценку" onSubmit={(data) => {
      if (!criterion || !scale) return;
      const source = formText(data, "source");
      const comment = formText(data, "comment");
      save({
        plantId: item?.plantId ?? formText(data, "plantId"),
        criterionVersionId: criterion.id, scaleVersionId: scale.id,
        term: formText(data, "term"),
        source: item && source === visibleSource ? item.source : source,
        comment: item && comment === visibleComment ? item.comment : comment,
      });
    }}>
    <div className="fields workspace-fields">
      <label>Сорт<select name="plantId" required defaultValue={item?.plantId ?? ""} disabled={Boolean(item)}>
        <option value="">Выберите сорт</option>
        {plants.map((plant) => <option key={plant.id} value={plant.id}>{plantLabel(plant)}</option>)}
      </select></label>
      <label>Критерий<select value={criterionId} required disabled={Boolean(item)} onChange={(event) => setCriterionId(event.target.value)}>
        <option value="">Выберите критерий</option>
        {criteria.map((criterion) => <option key={criterion.id} value={criterion.id}>{criterion.name}</option>)}
      </select></label>
      <label>Оценка<select key={scale?.id} name="term" required defaultValue={item?.termCode ?? ""}>
        <option value="">Выберите оценку</option>
        {scale?.terms.map((term) => <option value={term.code} key={term.code}>{scoreNames[term.code] ?? term.code}</option>)}
      </select></label>
      <label>Источник<input name="source" required maxLength={1500} defaultValue={visibleSource} /></label>
      <label className="workspace-full-field">Обоснование<textarea name="comment" rows={3} required maxLength={4000} defaultValue={visibleComment} /></label>
    </div>
  </FormShell>;
}
