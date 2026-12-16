import { useEffect, useMemo, useState } from "react";
import { api, displaySource } from "./api";
import {
  allPages, artIndex, errorMessage, numberText, plantLabel, priceFormat,
  type Category, type Plant, type PlantDetail,
} from "./selectionData";
import "./catalog-selection.css";

export function PlantPhoto({label, image, className = ""}: {
  label: string;
  image?: {url: string; alt: string};
  className?: string;
}) {
  const art = artIndex(label);
  if (image) return <img className={`cultivar-photo ${className}`} src={image.url} alt={image.alt} loading="lazy" />;
  return <div className={`cultivar-photo ${art == null ? "cultivar-photo-fallback" : `cultivar-photo-${art}`} ${className}`} aria-hidden="true" />;
}

export function Catalog({plantId}: {plantId?: string}) {
  const [plants, setPlants] = useState<Plant[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [status, setStatus] = useState<"loading" | "loaded" | "error">("loading");
  const [retry, setRetry] = useState(0);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("");
  const [filter, setFilter] = useState("all");
  const [limit, setLimit] = useState(12);

  useEffect(() => {
    const controller = new AbortController();
    setStatus("loading");
    Promise.all([
      allPages<Plant>("/plants", controller.signal),
      allPages<Category>("/categories", controller.signal),
    ]).then(([plants, categories]) => {
      if (controller.signal.aborted) return;
      setPlants(plants);
      setCategories(categories);
      setStatus("loaded");
    }, () => {
      if (!controller.signal.aborted) setStatus("error");
    });
    return () => controller.abort();
  }, [retry]);

  const shown = useMemo(() => {
    const search = query.trim().toLocaleLowerCase("ru");
    return plants
      .filter((plant) => !category || plant.categoryId === category)
      .filter((plant) => filter !== "available" || plant.offer?.available)
      .filter((plant) => filter !== "budget" || (plant.offer && Number(plant.offer.price) <= 1500))
      .filter((plant) => [plant.tradeName, plant.cultivar, plant.species].some(
        (name) => name?.toLocaleLowerCase("ru").includes(search),
      ))
      .sort((a, b) => Number(Boolean(b.offer?.available)) - Number(Boolean(a.offer?.available))
        || plantLabel(a).localeCompare(plantLabel(b), "ru"));
  }, [plants, category, filter, query]);

  if (plantId) return <PlantPage key={plantId} plantId={plantId} />;

  function clearCatalog() {
    setQuery("");
    setCategory("");
    setFilter("all");
    setLimit(12);
  }

  return <div className="catalog-page">
    <section className="catalog-hero" aria-labelledby="catalog-hero-title">
      <div>
        <h1 id="catalog-hero-title">Гортензии<br />для вашего сада</h1>
        <p>Подберите сорт по условиям участка, бюджету и тому, что важно именно вам.</p>
        <a className="selection-button selection-lime" href="#wizard">Начать подбор <span aria-hidden="true">→</span></a>
      </div>
    </section>
    <section className="catalog-body" aria-labelledby="catalog-title">
      <div className="selection-heading catalog-heading">
        <h2 id="catalog-title">Каталог сортов</h2>
        <label className="catalog-search">
          <span className="selection-sr">Поиск по названию сорта</span>
          <input type="search" value={query} placeholder="Поиск по названию"
            onChange={(event) => { setQuery(event.target.value); setLimit(12); }} />
        </label>
      </div>
      <div className="catalog-tools">
        <div className="catalog-filters" aria-label="Фильтры каталога">
          {categories.length > 1 && <label>
            <span className="selection-sr">Категория</span>
            <select value={category} onChange={(event) => {setCategory(event.target.value); setLimit(12);}}>
              <option value="">Все категории</option>
              {categories.map((item) => <option value={item.id} key={item.id}>{item.name}</option>)}
            </select>
          </label>}
          {[
            ["all", "Все сорта"], ["budget", "До 1 500 ₽"], ["available", "В наличии"],
          ].map(([value, label]) => <button key={value} type="button" className="catalog-chip"
            aria-pressed={value === filter} onClick={() => {setFilter(value); setLimit(12);}}>{label}</button>)}
        </div>
        {status === "loaded" && <span className="selection-muted" role="status">Найдено: {shown.length}</span>}
      </div>
      {status === "loading" && <div className="selection-notice" role="status">Загружаем каталог…</div>}
      {status === "error" && <div className="selection-notice" role="alert">
        <p>Не удалось загрузить каталог.</p>
        <button className="selection-button" onClick={() => setRetry(retry + 1)}>Повторить</button>
      </div>}
      {status === "loaded" && !shown.length && <div className="selection-notice">
        <p>Нет сортов для этого запроса.</p>
        <button className="selection-button" type="button" onClick={clearCatalog}>Сбросить фильтры</button>
      </div>}
      {status === "loaded" && <div className="catalog-grid">
        {shown.slice(0, limit).map((plant) => <article className="catalog-card" key={plant.id}>
          <PlantPhoto label={plantLabel(plant)} />
          <div className="catalog-card-body">
            <h3>{plantLabel(plant)}</h3>
            <p>{plant.species}</p>
            <div className="catalog-card-actions">
              <strong>{plant.offer ? priceFormat.format(Number(plant.offer.price)) : "Нет предложений"}</strong>
              <a className="selection-button selection-small" href={`#plant/${plant.id}`}
                aria-label={`Подробнее о ${plantLabel(plant)}`}>Подробнее <span aria-hidden="true">↗</span></a>
            </div>
          </div>
        </article>)}
      </div>}
      {status === "loaded" && shown.length > limit && <button className="selection-button catalog-more"
        type="button" onClick={() => setLimit(limit + 12)}>Показать ещё</button>}
    </section>
  </div>;
}

function PlantPage({plantId}: {plantId: string}) {
  const [plant, setPlant] = useState<PlantDetail | null>(null);
  const [error, setError] = useState("");
  const [retry, setRetry] = useState(0);
  useEffect(() => {
    const controller = new AbortController();
    setError("");
    api<PlantDetail>(`/plants/${encodeURIComponent(plantId)}`, {signal: controller.signal}).then(
      (plant) => { if (!controller.signal.aborted) setPlant(plant); },
      (error: unknown) => {
        if (!controller.signal.aborted) setError(errorMessage(error, "Не удалось загрузить сорт."));
      },
    );
    return () => controller.abort();
  }, [plantId, retry]);

  return <div className="catalog-page selection-detail">
    <a className="selection-back" href="#catalog">← Каталог</a>
    {error && <div className="selection-notice" role="alert">
      <p>{error}</p><button type="button" className="selection-button" onClick={() => setRetry(retry + 1)}>Повторить</button>
    </div>}
    {!plant && !error && <p role="status">Загружаем сведения о сорте…</p>}
    {plant && <>
      <div className="selection-heading">
        <div><h1>{plantLabel(plant)}</h1><p>{plant.species} · {plant.cultivar}</p></div>
        <a className="selection-button selection-primary" href="#wizard">Подобрать для участка →</a>
      </div>
      <article className="selection-panel cultivar-detail">
        <PlantPhoto label={plantLabel(plant)} image={plant.images[0]} />
        <div className="cultivar-information">
          <h2>Характеристики</h2>
          {plant.characteristics ? <dl>
            <div><dt>Высота</dt><dd>{range(plant.characteristics.heightMin, plant.characteristics.heightMax, "м")}</dd></div>
            <div><dt>Ширина</dt><dd>{range(plant.characteristics.widthMin, plant.characteristics.widthMax, "м")}</dd></div>
            <div><dt>Зимостойкость</dt><dd>{range(plant.characteristics.winterLow, plant.characteristics.winterHigh, "°C")}</dd></div>
            <div><dt>Цветение</dt><dd>{range(plant.characteristics.bloomDaysLow, plant.characteristics.bloomDaysHigh, "дн.")}</dd></div>
          </dl> : <p>Характеристики пока не заполнены.</p>}
          <p className="selection-muted">Источник: {displaySource(plant.characteristics?.source ?? plant.source)}</p>
        </div>
      </article>
      <section className="selection-panel cultivar-offers">
        <h2>Предложения</h2>
        {plant.offers.length ? <table className="selection-table">
          <thead><tr><th scope="col">Класс</th><th scope="col">Контейнер</th><th scope="col">Цена</th><th scope="col">Наличие</th></tr></thead>
          <tbody>{plant.offers.map((offer) => <tr key={offer.id}>
            <th scope="row">{offer.classCode}</th><td>{numberText(offer.containerL)} л</td>
            <td>{priceFormat.format(Number(offer.price))}</td><td>{offer.available ? "В наличии" : "Нет в наличии"}</td>
          </tr>)}</tbody>
        </table> : <p>Для этого сорта пока нет предложений.</p>}
      </section>
    </>}
  </div>;
}

function range(low: string | number | null, high: string | number | null, unit: string) {
  return low == null || high == null ? "—" : `${numberText(low)}–${numberText(high)} ${unit}`;
}
