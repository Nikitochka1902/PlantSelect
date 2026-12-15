# Логическая модель PostgreSQL

**Оглавление**

- [Таблицы](#таблицы)
- [Хранение свойств и снимков](#хранение-свойств-и-снимков)
- [ER-диаграмма](#er-диаграмма)

[Доменные объекты](DOMAIN_MODEL.md) · [Транзакции](EVENT_MODEL.md)

## Таблицы

Обозначения: id — UUID PK с генерацией приложением, FK — внешний ключ, ? — NULL разрешён, UQ — уникальный ключ. Остальные поля NOT NULL, значения по умолчанию отсутствуют, если не оговорены. created_at, updated_at имеют тип timestamptz, created_at по умолчанию now(), updated_at устанавливает приложение. version — integer DEFAULT 1 CHECK >0 и используется для оптимистической блокировки. FK по умолчанию ON DELETE RESTRICT, индексы ставятся на ведущие в FK поля при отсутствии подходящего PK/UQ. Исторические результаты ссылаются только на неизменяемые собственные значения или версии.

| Таблица | Поля, ключи, ограничения | Дополнительные индексы |
|---|---|---|
| users | id, email text UQ в нижнем регистре, password_hash text, active boolean DEFAULT true, version, created_at | — |
| roles | code text PK с ограничением BUYER/EXPERT/ADMIN | — |
| user_roles | user_id FK, role_code FK, PK пары | role_code |
| auth_sessions | id, user_id FK, token_hash text UQ, expires_at timestamptz, revoked_at timestamptz? | expires_at |
| plant_categories | id, code text UQ, name text, active boolean DEFAULT true, version | — |
| plants | id, category_id FK, species text, cultivar text, status text CHECK DRAFT/ACTIVE/ARCHIVED, version, UQ нормализованных species и cultivar | category_id,status |
| plant_offers | id, plant_id FK, class_code text, sku text UQ, container_l numeric CHECK >0, age_group text, price numeric(12,2) CHECK ≥0, available boolean, observed_at timestamptz | plant_id,class_code,available,price |
| plant_images | id, plant_id FK, url text, alt text, position integer CHECK ≥0, UQ plant_id,position | — |
| plant_characteristics | plant_id UUID PK/FK, winter_low/winter_high numeric?, bloom_days_low/bloom_days_high integer?, effect_years_low/effect_years_high numeric?, height_min/height_max/width_min/width_max numeric?, source text, observed_at timestamptz, site_constraints jsonb | — |
| linguistic_scales | id, code text, version, purpose text CHECK WEIGHT/RATING, status text CHECK DRAFT/PUBLISHED/RETIRED, UQ code,version | — |
| linguistic_terms | scale_id FK, code text, ordinal integer CHECK ≥0, value trapezoid, PK scale_id,code, UQ scale_id,ordinal, компоненты в [0,1] | — |
| criteria | id, code text, version, direction text CHECK MIN/MAX, source_kind text CHECK EXACT/INTERVAL/EXPERT/MATCH, name text, unit text?, assessment_scale_id UUID? FK, UQ code,version | — |
| expert_panels | id, code text, version, provenance text CHECK REAL/DEMO, UQ code,version | — |
| expert_panel_members | panel_id FK, user_id FK, PK пары | user_id |
| criterion_sets | id, category_id FK, version, status text CHECK DRAFT/PUBLISHED/RETIRED, panel_id FK, weight_scale_id FK, UQ category_id,version | уникальный частичный индекс category_id WHERE status=PUBLISHED |
| criterion_set_items | set_id FK, criterion_id FK, position integer CHECK ≥0, default_term_code text, PK set_id,criterion_id, UQ set_id,position | criterion_id |
| expert_assessments | id, expert_id FK users, plant_id FK, criterion_id FK, version, created_at, UQ expert_id,plant_id,criterion_id | plant_id,criterion_id |
| assessment_revisions | assessment_id FK, revision integer CHECK >0, scale_id, term_code с составным FK linguistic_terms, comment text, source text, provenance text CHECK REAL/DEMO, created_at, PK assessment_id,revision | scale_id,term_code |
| garden_profiles | id, user_id FK, name text, region_code text?, climate_zone text?, winter_min numeric?, light_code text?, soil_code text?, ph numeric? CHECK 0–14, moisture_code text?, area/height_limit/width_limit numeric? CHECK >0, archived boolean DEFAULT false, version | user_id,archived |
| preference_profiles | id, garden_id FK, set_id FK, name text, version, settings jsonb, UQ garden_id,name | set_id |
| criterion_preferences | profile_id FK, criterion_id FK, term_code text?, zero_weight boolean DEFAULT false, CHECK ровно один из term_code и zero_weight, PK profile_id,criterion_id | criterion_id |
| decision_sessions | id, owner_id UUID? FK, guest_token_hash text?, started_at timestamptz, expires_at timestamptz?, outcome text CHECK EMPTY/SINGLE/RANKED, engine_version text, snapshot_version integer, snapshot jsonb, snapshot_hash text, client_request_key text?, request_hash text?, CHECK ровно один из owner_id и guest_token_hash | owner_id,started_at DESC, уникальный частичный owner_id,client_request_key при наличии, expires_at |
| decision_alternatives | session_id FK, alternative_key UUID, included boolean, reason_codes text[], plant_label text, offer_snapshot jsonb?, PK session_id,alternative_key | — |
| decision_matrix_values | session_id,alternative_key FK, criterion_code text, aggregated trapezoid, crisp numeric, loss numeric CHECK ≥0, PK session_id,alternative_key,criterion_code | — |
| decision_results | session_id,alternative_key FK и PK, s/r/q numeric CHECK ≥0, q ≤1, position_s/position_r/position_q integer CHECK >0, каждый position UQ в сессии | — |
| compromise_solutions | session_id,alternative_key FK decision_results и PK | — |
| outbox_messages | id, event_type text, event_version integer, aggregate_id UUID, payload jsonb, correlation_id UUID, created_at, attempts integer DEFAULT 0, next_attempt_at timestamptz, processed_at timestamptz?, last_error text? | next_attempt_at WHERE processed_at IS NULL |
| handled_messages | handler text, message_id FK, handled_at timestamptz, PK handler,message_id | message_id |

Тип trapezoid — домен над numeric[] с одной размерностью, длиной четыре, конечными NOT NULL компонентами и проверкой порядка. Все числовые поля конечны. Для пар минимум/максимум допустимы только обе пустые или обе заполненные, минимум ≤ максимум. Диапазоны величин заданы в [модели критериев](CRITERIA_MODEL.md). Инварианты справочников settings и site_constraints проверяются схемой входа и агрегатом. При публикации набора проверяются принадлежность терминов нужным шкалам, единственность кода критерия, состав панели и совместимость единиц. Активная ревизия оценки — максимальный revision, назначаемый с блокировкой версии корня.

## Хранение свойств и снимков

Фиксированные столбцы дают типизацию и индексы, EAV облегчает добавление атрибута, но усложняет числовую валидацию и запросы. JSONB удобен для неоднородных вложенных данных и снимков, но плохо подходит для ключей и связей. Выбран гибрид — фильтруемые диапазоны хранятся типизированно, JSONB хранит версионированные рубрики совместимости, пользовательские настройки и исторический вход. Происхождение характеристик в v1 фиксируется на комплект наблюдений, при независимых источниках требуется расширить метаданные до уровня отдельных свойств.

Снимок хранит точные значения и единицы, исходный состав группы и ревизии, соответствия шкал, порядок, значения и направления критериев, версии правил, v, ограничения, причины исключений, параметры предложений, экстремумы, порог и флаги компромисса. Хеш считается от канонического JSON с упорядоченными ключами и точными десятичными строками. Повтор из снимка требует того же engine_version, повтор с актуальными данными создаёт новую сессию. Гостевой результат доступен по случайному токену в пределах 24 часов, затем удаляется с дочерними строками по явно заданной операции очистки.

## Физическая реализация этапа 5

Миграция 0004 хранит неизменяемый вход и рассчитанные представления как два JSONB-документа в decision_sessions. Логические значения из decision_alternatives, decision_matrix_values, decision_results и compromise_solutions хранятся вложенными массивами этих документов. Ссылку на исходный запуск при повторе хранит replayed_from, режим повтора — replay_source. Это позволяет сохранить ранги и причины исключения атомарно вместе с версией ядра, хешем и исходными данными. Индексы по истории, гостевому сроку хранения и идемпотентности используют колонки decision_sessions.

## ER-диаграмма

```mermaid
erDiagram
  users ||--o{ user_roles : has
  roles ||--o{ user_roles : grants
  users ||--o{ auth_sessions : starts
  plant_categories ||--o{ plants : groups
  plants ||--o{ plant_offers : offers
  plants ||--o{ plant_images : depicts
  plants ||--o| plant_characteristics : describes
  plant_categories ||--o{ criterion_sets : configures
  criterion_sets ||--o{ criterion_set_items : lists
  criteria ||--o{ criterion_set_items : defines
  linguistic_scales ||--o{ linguistic_terms : defines
  linguistic_scales ||--o{ criterion_sets : weights
  expert_panels ||--o{ expert_panel_members : includes
  users ||--o{ expert_panel_members : participates
  expert_panels ||--o{ criterion_sets : assesses
  plants ||--o{ expert_assessments : receives
  users ||--o{ expert_assessments : authors
  criteria ||--o{ expert_assessments : measures
  expert_assessments ||--o{ assessment_revisions : versions
  linguistic_terms ||--o{ assessment_revisions : labels
  users ||--o{ garden_profiles : owns
  garden_profiles ||--o{ preference_profiles : contains
  criterion_sets ||--o{ preference_profiles : configures
  preference_profiles ||--o{ criterion_preferences : weights
  criteria ||--o{ criterion_preferences : weighted
  users o|--o{ decision_sessions : owns
  decision_sessions ||--o{ decision_alternatives : considers
  decision_alternatives ||--o{ decision_matrix_values : evaluates
  decision_alternatives ||--o| decision_results : ranks
  decision_results ||--o| compromise_solutions : includes
  outbox_messages ||--o{ handled_messages : delivers
```
