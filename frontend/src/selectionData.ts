import { api } from "./api";

export interface Page<T> {
  items: T[];
  nextCursor: string | null;
}

export interface Category {
  id: string;
  name: string;
  code: string;
}

export interface OfferClass {
  code: string;
  containerL: string;
  ageGroup: string;
}

export interface Offer {
  id: string;
  sku: string;
  classCode: string;
  containerL: string;
  ageGroup: string;
  price: string;
  available: boolean;
  observedAt: string;
  source: string;
}

export interface Characteristic {
  source: string;
  observedAt: string;
  heightMin: string | null;
  heightMax: string | null;
  widthMin: string | null;
  widthMax: string | null;
  winterLow: string | null;
  winterHigh: string | null;
  bloomDaysLow: number | null;
  bloomDaysHigh: number | null;
  effectYearsLow: string | null;
  effectYearsHigh: string | null;
}

export interface Plant {
  id: string;
  cultivar: string;
  tradeName: string | null;
  species: string;
  categoryId: string;
  source: string;
  offer?: Offer | null;
}

export interface PlantDetail extends Plant {
  characteristics: Characteristic | null;
  offers: Offer[];
  images: {id: string; url: string; alt: string; position: number}[];
}

export interface Criterion {
  id: string;
  code: string;
  name: string;
  unit: string | null;
  direction: "MIN" | "MAX";
  sourceKind: string;
  defaultTermCode: string;
}

export interface CriterionSet {
  id: string;
  categoryId: string;
  provenance: "REAL" | "DEMO";
  version: number;
  weightScaleId: string;
  criteria: Criterion[];
}

export interface Scale {
  id: string;
  terms: {code: string; ordinal: number; value: [string, string, string, string]}[];
}

export interface Conditions {
  winterMin: string | null;
  lightCode: string | null;
  soilCode: string | null;
  ph: string | null;
  moistureCode: string | null;
  area: string | null;
  heightLimit: string | null;
  widthLimit: string | null;
}

export interface Garden {
  id: string;
  name: string;
  conditions: Conditions;
}

export interface Settings {
  maxBudget: string | null;
  requireAvailable: boolean;
  requireWinter: boolean;
  requireLight: boolean;
  requireSoil: boolean;
  desiredWidth: [string, string] | null;
  desiredHeight?: [string, string] | null;
}

export interface Preset {
  id: string;
  name: string;
  gardenId: string;
  setId: string;
  settings: Settings & {offerClass: string};
  weights: Record<string, string | 0>;
}

export interface SelectionExample {
  id: string;
  title: string;
  description: string;
  setId: string;
  offerClass: string;
  v: string;
  conditions: Conditions;
  settings: Settings;
  weights: Preset["weights"];
}

export interface RankedPlant {
  plantId: string;
  plantLabel: string;
  offer: Offer;
  rankS: number;
  rankR: number;
  rankQ: number;
  s: string;
  r: string;
  q: string;
}

export interface Recommendation {
  id: string;
  outcome: "EMPTY" | "SINGLE" | "RANKED";
  ranking: RankedPlant[];
  compromise: string[];
  expiresAt: string | null;
  traceAvailable: boolean;
  excluded: {
    plantId: string; plantLabel: string; reasons: {code: string; criterion?: string}[];
  }[];
}

export interface Trace {
  v: string;
  weights: Record<string, string>;
  weightTerms?: string[];
  snapshotHash: string;
  criteria: {code: string; name: string; unit: string | null; direction: Criterion["direction"]; weightTerm: string}[];
  matrix: {plantId: string; criterion: string; aggregated: [string, string, string, string]; crisp: string; loss: string}[];
  checks: {acceptableAdvantage: boolean | null; acceptableStability: boolean | null; dq: string | null};
  extrema: Record<string, {best: string | null; worst: string | null}>;
  disabledCriteria: {code: string; reason: string}[];
}

export const weightTermNames: Record<string, string> = {
  VL: "Очень низкая", L: "Низкая", ML: "Ниже средней", M: "Средняя",
  MH: "Выше средней", H: "Высокая", VH: "Очень высокая",
};

export async function allPages<T>(path: string, signal?: AbortSignal): Promise<T[]> {
  const items: T[] = [];
  let cursor: string | null = null;
  do {
    const joiner = path.includes("?") ? "&" : "?";
    const query: string = path + joiner + new URLSearchParams(cursor ? {limit: "100", cursor} : {limit: "100"});
    const page: Page<T> = await api<Page<T>>(query, {signal});
    items.push(...page.items);
    cursor = page.nextCursor;
  } while (cursor);
  return items;
}

export const priceFormat = new Intl.NumberFormat("ru-RU", {
  style: "currency", currency: "RUB", maximumFractionDigits: 2,
});
export const metricFormat = new Intl.NumberFormat("ru-RU", {maximumFractionDigits: 3});

export function numberText(value: string | number | null | undefined) {
  return value == null ? "—" : metricFormat.format(Number(value));
}

export function strategyText(value: string) {
  return value.replace(".", ",");
}

export function plantLabel(plant: Plant) {
  return plant.tradeName || plant.cultivar;
}

export function artIndex(label: string) {
  const arts: Record<string, number> = {
    Limelight: 0, "Little Lime": 0, Bobo: 1, Skyfall: 1,
    "Vanille Fraise": 2, "Pinky-Winky": 2, Phantom: 3, "Polar Bear": 3,
  };
  return arts[label];
}

export function errorMessage(error: unknown, fallback: string) {
  if (typeof error === "object" && error !== null && "status" in error) {
    if (error.status === 401) return "Войдите в аккаунт и повторите действие.";
    if (error.status === 403) return "У вашей учётной записи нет доступа к этому действию.";
    if (error.status === 404) return "Запись не найдена или больше недоступна.";
    if (error.status === 409) return "Данные изменились. Обновите страницу и повторите действие.";
    if (error.status === 422) return "Проверьте заполненные значения и повторите действие.";
    if (error.status === 429) return "Слишком много запросов. Повторите действие через минуту.";
  }
  return fallback;
}
