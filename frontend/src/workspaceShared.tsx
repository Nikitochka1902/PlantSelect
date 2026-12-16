import { useCallback, useEffect, useState } from "react";
import type { FormEvent, ReactNode } from "react";
import { api, ApiError } from "./api";

export type Role = "BUYER" | "EXPERT" | "ADMIN";
export type WorkspaceUser = { id: string; email: string; roles: readonly string[] };
export type Provenance = "REAL" | "DEMO";
export type Weight = string | 0;
export type Rating = { code: string; value: [string, string, string, string] };
export type Scale = { id: string; code: string; version: number; terms: Rating[] };
export type Criterion = {
  id: string; code: string; name: string; assessmentScaleId: string | null; defaultTermCode: string;
};
export type CriteriaSet = {
  id: string; categoryId: string; version: number; provenance: Provenance;
  criteria: Criterion[]; weightScaleId: string;
};
export type Category = { id: string; code: string; name: string; active: boolean; version: number };
export type PlantRow = {
  id: string; species: string; cultivar: string; tradeName: string | null;
  categoryId: string; status: "DRAFT" | "ACTIVE" | "ARCHIVED"; source: string; version: number;
};
export type Paged<T> = { items: T[]; nextCursor: string | null };
export const roleNames: Record<Role, string> = { BUYER: "Покупатель", EXPERT: "Эксперт", ADMIN: "Администратор" };
export const outcomeNames: Record<string, string> = {
  EMPTY: "Нет подходящих сортов", SINGLE: "Один подходящий сорт", RANKED: "Рейтинг сортов",
};
export const scoreNames: Record<string, string> = {
  VP: "Очень низкая", P: "Низкая", MP: "Ниже средней", F: "Средняя", MG: "Выше средней", G: "Высокая", VG: "Очень высокая",
  VL: "Очень низкая", L: "Низкая", ML: "Ниже средней", M: "Средняя", MH: "Выше средней", H: "Высокая", VH: "Очень высокая",
};
export const LIGHT = [["SUN", "Солнце"], ["PARTIAL_SHADE", "Полутень"], ["SHADE", "Тень"]] as const;
export const SOIL = [["LOAM", "Суглинок"], ["CLAY", "Глина"], ["SAND", "Песок"]] as const;
export const MOISTURE = [["NORMAL", "Умеренная"], ["WET", "Влажная"], ["DRY", "Сухая"]] as const;

export function plantLabel(plant: PlantRow) {
  return plant.tradeName || plant.cultivar;
}

export function formattedDate(iso: string) {
  return new Intl.DateTimeFormat("ru-RU", { dateStyle: "medium", timeStyle: "short" }).format(new Date(iso));
}

export function formatMoney(value: string) {
  return new Intl.NumberFormat("ru-RU", {
    style: "currency", currency: "RUB", maximumFractionDigits: 2,
  }).format(Number(value));
}

export async function allRows<T>(path: string, signal?: AbortSignal): Promise<T[]> {
  const rows: T[] = [];
  let cursor: string | null = null;
  do {
    const suffix: string = path.includes("?") ? "&" : "?";
    const page: Paged<T> = await api<Paged<T>>(
      path + suffix + "limit=100" + (cursor ? "&cursor=" + encodeURIComponent(cursor) : ""), { signal },
    );
    rows.push(...page.items);
    cursor = page.nextCursor;
  } while (cursor && !signal?.aborted);
  return rows;
}

export function useRows<T>(path: string) {
  return useResource(useCallback((signal) => allRows<T>(path, signal), [path]));
}

export function useSets() {
  return useResource(useCallback(async (signal) => {
    const lists = await Promise.all([
      allRows<CriteriaSet>("/criteria/sets?provenance=REAL", signal),
      allRows<CriteriaSet>("/criteria/sets?provenance=DEMO", signal),
    ]);
    return lists.flat();
  }, []));
}

export function useResource<T>(load: (signal: AbortSignal) => Promise<T>) {
  const [value, setValue] = useState<T | null>(null);
  const [error, setError] = useState<unknown>(null);
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  const refresh = useCallback(() => setRevision((n) => n + 1), []);

  useEffect(() => {
    const controller = new AbortController();
    setLoading(true);
    setError(null);
    void load(controller.signal).then(
      (result) => { if (!controller.signal.aborted) setValue(result); },
      (failure: unknown) => { if (!controller.signal.aborted) setError(failure); },
    ).finally(() => { if (!controller.signal.aborted) setLoading(false); });
    return () => controller.abort();
  }, [load, revision]);
  return { value, loading, error, refresh };
}

export function useAction() {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [message, setMessage] = useState("");
  async function run(task: () => Promise<void>, success = "") {
    if (busy) return;
    setBusy(true);
    setError(null);
    setMessage("");
    try {
      await task();
      setMessage(success);
    } catch (failure) {
      setError(failure);
    } finally {
      setBusy(false);
    }
  }
  return { busy, error, message, run };
}

function errorMessage(error: unknown) {
  if (!(error instanceof ApiError)) return "Не удалось связаться с сервером. Повторите попытку.";
  if (error.code === "SNAPSHOT_UNAVAILABLE") return "Повтор по снимку недоступен. Исходный расчёт можно открыть из истории.";
  if (error.status === 401) return "Войдите снова, чтобы продолжить.";
  if (error.status === 403) return "Операция недоступна с вашей ролью. Для оценок проверьте участие в экспертной панели.";
  if (error.status === 404) return "Запись недоступна. Обновите список и выберите другую запись.";
  if (error.status === 409) return "Запись уже существует или была изменена. Проверьте поля и при необходимости обновите данные.";
  if (error.status === 422) return "Проверьте обязательные поля, допустимые диапазоны и выбранные параметры.";
  return "Запрос не выполнен. Повторите попытку.";
}

export function ErrorNotice({ error, retry }: { error: unknown; retry?: () => void }) {
  if (!error) return null;
  return <div className="inline-error workspace-feedback" role="alert">
    <p>{errorMessage(error)}</p>
    {retry && <button className="button button-outline" type="button" onClick={retry}>Повторить</button>}
  </div>;
}

export function ResourceStatus({ state }: {
  state: { loading: boolean; error: unknown; refresh: () => void };
}) {
  return <>{state.loading && <p className="field-help" role="status">Загружаем данные…</p>}
    <ErrorNotice error={state.error} retry={state.refresh} /></>;
}

export function Feedback({ action }: { action: ReturnType<typeof useAction> }) {
  return <><ErrorNotice error={action.error} />
    {action.message && <p className="notice workspace-feedback" role="status">{action.message}</p>}</>;
}

export function ArchiveButton({ onArchive, disabled, subject }: {
  onArchive: () => void; disabled?: boolean; subject: string;
}) {
  const [confirm, setConfirm] = useState(false);
  if (!confirm) return <button className="button button-outline" type="button" disabled={disabled}
    onClick={() => setConfirm(true)}>В архив</button>;
  return <div className="workspace-confirm" role="group" aria-label="Подтверждение архивации">
    <span>{subject}</span>
    <button className="button button-forest" type="button" disabled={disabled}
      onClick={() => { setConfirm(false); onArchive(); }}>Подтвердить</button>
    <button className="button button-outline" type="button" onClick={() => setConfirm(false)}>Отмена</button>
  </div>;
}

export function OptionField({ label, name, options, initial, blank = "Не указано" }: {
  label: string; name: string; options: readonly (readonly [string, string])[];
  initial?: string | null; blank?: string | null;
}) {
  return <label>{label}<select name={name} defaultValue={initial ?? ""} required={blank === null}>
    {blank !== null && <option value="">{blank}</option>}
    {options.map(([value, name]) => <option value={value} key={value}>{name}</option>)}
    {initial && !options.some(([value]) => value === initial) && <option value={initial}>{initial}</option>}
  </select></label>;
}

export function FormShell({ title, children, onSubmit, cancel, busy, submit }: {
  title: string; children: ReactNode; onSubmit: (data: FormData) => void; cancel?: () => void;
  busy: boolean; submit: string;
}) {
  return <form className="panel workspace-form" onSubmit={(event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    onSubmit(new FormData(event.currentTarget));
  }}>
    <h2>{title}</h2>
    <fieldset disabled={busy}>
      {children}
      <div className="workspace-actions">
        <button className="button button-forest" type="submit">{busy ? "Сохраняем…" : submit}</button>
        {cancel && <button className="button button-outline" type="button" onClick={cancel}>Отмена</button>}
      </div>
    </fieldset>
  </form>;
}

export function formText(data: FormData, key: string) {
  return String(data.get(key) ?? "").trim();
}

export function optionalText(data: FormData, key: string) {
  return formText(data, key) || null;
}
