# Архитектура модульного монолита

**Оглавление**

- [Контекст и контейнеры](#контекст-и-контейнеры)
- [Компоненты и Context Map](#компоненты-и-context-map)
- [Слои и компоновка](#слои-и-компоновка)

[Границы агрегатов](DOMAIN_MODEL.md) · [Обмен сообщениями](EVENT_MODEL.md) · [ADR](adr/README.md)

Python/FastAPI обслуживает REST, SQLAlchemy изолирован в адаптерах, Alembic управляет схемой PostgreSQL. React/TypeScript получает версионированный контракт. Для графиков предполагается Recharts. Локальное окружение последующих этапов — Docker Compose. Одно серверное приложение обеспечивает общую транзакцию фиксации агрегата и сообщения.

## Контекст и контейнеры

```mermaid
flowchart LR
  G["Гость / покупатель"] --> P["PlantSelect"]
  E["Эксперт"] --> P
  A["Администратор"] --> P
  N["Питомник Земляника"] -->|Подготовленные вручную данные| A
```

```mermaid
flowchart LR
  B["Браузер / React SPA"] -->|HTTPS REST JSON| API["Backend / FastAPI"]
  API -->|SQL| PG[("PostgreSQL")]
```

## Компоненты и Context Map

| Модуль | Владеет | Публичный порт | Разрешённые исходящие зависимости |
|---|---|---|---|
| Identity | Пользователи, роли, сессии входа | PrincipalReader, IdentityCommands | — |
| Plant Catalog | Категории, сорта, предложения, характеристики | CatalogReader, CatalogCommands | Identity для авторизации через состав приложения |
| Decision Support | Наборы критериев, шкалы, сессии подбора | RecommendationReader, RecommendationCommands, CriterionReader | CatalogReader, AssessmentReader, GardenReader, ядро |
| Expert Assessment | Панели и ревизии оценок по опубликованным критериям | AssessmentReader, AssessmentCommands | CatalogReader. Метаданные критериев поступают из событий в локальную проекцию |
| Garden Profile | Участки и пресеты предпочтений | GardenReader, GardenCommands | Identity, опубликованные метаданные через локальную проекцию |
| Analytics | Исследовательские представления и сценарии сравнения | TraceReader, SensitivityQuery | RecommendationReader, чистое ядро |

Владение панелью означает состав и доступность экспертов в Expert Assessment. Набор критериев ссылается на ID её версии. Проверка при публикации использует AssessmentReader. Проекции критериев получают версии через события, и перед записью оценки проверяют наличие версии. Отношения между модулями направлены к поставщику читаемого контракта, события адресуются шиной через регистрацию в bootstrap.

```mermaid
flowchart LR
  API[REST] --> DS[Decision Support]
  API --> ID[Identity]
  API --> CAT[Plant Catalog]
  API --> EXP[Expert Assessment]
  API --> G[Garden Profile]
  API --> ANA[Analytics]
  ANA --> DS
  ANA --> CORE[Fuzzy VIKOR]
  DS --> CORE
  DS --> CAT
  DS --> EXP
  DS --> G
  CAT --> ID
  EXP --> CAT
  G --> ID
  DS -.->|Публикация метаданных через шину| BUS[Message Bus]
  BUS -.-> EXP
  BUS -.-> G
```

## Слои и компоновка

```mermaid
flowchart TD
  Boot["bootstrap / композиция"] --> Web[Presentation]
  Boot --> Infra[Infrastructure]
  Web --> App[Application]
  App --> Domain[Domain]
  Infra --> App
  Infra --> Domain
  App --> Core[Decision Engine]
```

Предполагаемая структура `backend/src/plantselect/modules/<context>/{domain,application,infrastructure}`, `decision_engine/fuzzy_vikor`, `api`, `bootstrap.py`. Внутри модуля домен содержит агрегаты и порты репозиториев. Application координирует команды и транзакции. Infrastructure реализует SQL-адаптеры. В Presentation схемы HTTP преобразуются в команды, ошибки предметной области — в API-ответы. Разделение по контексту сохраняет бизнес-правила рядом с их адаптерами.

Bootstrap создаёт фабрику Unit of Work, связывает порты с адаптерами и регистрирует обработчики. Application получает зависимости через конструктор. Репозитории предоставляют get, add и сохранение с контролем версии. Unit of Work выдаёт репозитории на одну сессию SQLAlchemy и владеет commit/rollback. Межмодульные запросы передают DTO и пользуются общей транзакцией снимка через read-only порт. Запись в чужие таблицы и ввоз чужих ORM-моделей запрещены. Публичные проекции могут догонять изменения после доставки событий, а подбор читает авторитетные источники по портам.
