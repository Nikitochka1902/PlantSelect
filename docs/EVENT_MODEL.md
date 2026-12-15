# Внутренняя шина и события

**Оглавление**

- [Контракт и доставка](#контракт-и-доставка)
- [Каталог сообщений](#каталог-сообщений)
- [Диаграммы последовательности](#диаграммы-последовательности)

[Архитектура](ARCHITECTURE.md) · [Таблицы](DATABASE_DESIGN.md)

## Контракт и доставка

Команда содержит commandId, correlationId, actor, payload и, для изменения существующего агрегата, expectedVersion. Событие содержит eventId, eventType, schemaVersion, aggregateId, aggregateVersion, occurredAt, correlationId, causationId и payload. DTO неизменяемы. Пароли, токены и полные клиентские данные в события не попадают.

Bootstrap регистрирует ровно один обработчик на тип команды и 0..N на тип и версию события. Шина вызывает команду синхронно. Изменения корня и запись outbox фиксируются одним commit. При ошибке до commit уходит rollback и событие не доставляется. После commit шина синхронно пытается доставить событие подписчикам, каждому в отдельном Unit of Work. Неудавшаяся доставка повторяется внутренним таймером процесса с экспоненциальной задержкой. После пяти попыток запись доступна администратору для повтора. Ошибка подписчика не отменяет успешно исполненную команду. Уникальность пары handler/eventId обеспечивает идемпотентность, обработчик записывает отметку и своё изменение в одной транзакции. Проекции применяют только более новую версию записи. Порождаемые события добавляются в конец очереди после commit, причинность сохраняется. Самоповтор обработки одной и той же версии события считается ошибкой конфигурации. Хранение текущего состояния остаётся основой работы агрегатов.

## Каталог сообщений

| Команда | Инициатор → модуль | Вход и обработчик | Корень и проверки | Событие |
|---|---|---|---|---|
| RegisterUser | Гость → Identity | email, password → registerUser | User, валидный email и уникальность, 409 | UserRegistered |
| SetUserRoles | Админ → Identity | ID, версия, роли → setUserRoles | User, права, существование, 404/409 | UserRolesChanged |
| SaveCategory | Админ → Catalog | ID, код, имя, статус → saveCategory | PlantCategory, уникальность и версия, 409 | CategoryChanged |
| AddPlant | Админ → Catalog | вид, сорт, категория → addPlant | Plant, активная категория и уникальность, 404/409 | PlantAdded |
| UpdatePlant | Админ → Catalog | ID, поля/предложения, версия → updatePlant | Plant, источник, единицы, версия, 422/409 | PlantChanged |
| SubmitExpertEvaluation | Эксперт → Assessment | сорт, критерий, термин, источник, комментарий → submitExpertEvaluation | ExpertAssessment, авторизация, версия шкалы, уникальность, 403/409/422 | ExpertEvaluationSubmitted |
| ReviseExpertEvaluation | Автор → Assessment | ID, версия, новый терм, источник → reviseExpertEvaluation | ExpertAssessment, автор и версия, 404/409 | ExpertEvaluationRevised |
| SaveGardenProfile | Покупатель → Garden | ID?, параметры, версия? → saveGardenProfile | GardenProfile, владелец, диапазоны, 404/422/409 | GardenProfileChanged |
| UpdateUserPreferences | Покупатель → Garden | участок, набор, настройки, веса → updateUserPreferences | PreferenceProfile, владелец и версия, допустимость весов, 404/409/422 | UserPreferencesChanged |
| PublishScale | Админ → Decision | код, тип, термы → publishScale | LinguisticScale, уникальная версия, порядковые термы, 409/422 | LinguisticScalePublished |
| PublishCriterionSet | Админ → Decision | категория, шкалы, панель, критерии → publishCriterionSet | CriterionSet, применимость, ссылки и текущее состояние, 409/422 | CriterionSetPublished |
| CalculateRecommendation | Гость/покупатель → Decision | профиль или inline, версия набора, режим, v → calculateRecommendation | DecisionSession, согласованный снимок, права и версия, 404/409/422 | RecommendationCalculated |

| События | Источник, смысл и полезная нагрузка | Подписчики и эффект |
|---|---|---|
| UserRegistered, UserRolesChanged | Identity, пользователь и статус или роли изменились | Аудит, управление доступностью панели при чтении |
| CategoryChanged, PlantAdded, PlantChanged | Catalog, ID категории/сорта и изменённые поля, новая версия | Инвалидация проекции каталога и отчёта полноты |
| ExpertEvaluationSubmitted, ExpertEvaluationRevised | Assessment, ID сорта, критерия и ревизии | Отчёт полноты обновляет охват панели |
| GardenProfileChanged, UserPreferencesChanged | Garden, ID профиля и версия | Инвалидация соответствующего кеша чтения |
| LinguisticScalePublished, CriterionSetPublished | Decision, ID версии и DTO метаданных или ссылка на неизменяемые метаданные | Assessment и Garden обновляют локальные справочники |
| RecommendationCalculated | Decision, ID, исход, версия ядра и число альтернатив | Analytics обновляет статистику, без повторного расчёта |

Расчёт читает профиль, пресет и справочники в REPEATABLE READ, материализует DTO и завершает чтение. Ядро работает с DTO. В отдельной транзакции сохраняются снимок, результат и outbox. Повторный запуск покупателя с тем же Idempotency-Key и телом возвращает сохранённый результат. Уникальный индекс закрывает гонку запросов, при другом теле возвращается 409.

## Диаграммы последовательности

```mermaid
sequenceDiagram
actor A as Администратор
participant H as AddPlant handler
participant P as Plant
participant U as UoW
participant B as Шина
A->>H: AddPlant
H->>P: Создать сорт
P-->>H: PlantAdded
H->>U: Сорт и outbox
U-->>H: Commit
H->>B: Доставка PlantAdded
```

```mermaid
sequenceDiagram
actor E as Эксперт
participant H as SubmitExpertEvaluation handler
participant A as ExpertAssessment
participant U as UoW
participant B as Шина
E->>H: Оценка и версия шкалы
H->>A: Создать ревизию
A-->>H: ExpertEvaluationSubmitted
H->>U: Ревизия и outbox
U-->>H: Commit
H->>B: Обновить отчёт полноты
```

```mermaid
sequenceDiagram
actor U as Пользователь
participant D as Decision Support
participant R as Порты чтения
participant F as Fuzzy VIKOR
participant P as UoW
participant B as Шина
U->>D: CalculateRecommendation
D->>R: Участок, пресет, каталог и оценки
R-->>D: Согласованный снимок
D->>D: Фильтры и сборка матрицы
opt Есть альтернативы
  D->>F: Матрица, направления, веса, v
  F-->>D: Рейтинг и компромисс
end
D->>P: Снимок, результат и outbox
P-->>D: Commit
D->>B: RecommendationCalculated
D-->>U: Результат
```

```mermaid
sequenceDiagram
actor U as Покупатель
participant H as UpdateUserPreferences handler
participant P as PreferenceProfile
participant W as UoW
participant B as Шина
U->>H: Настройки и ожидаемая версия
H->>P: Проверить и обновить
P-->>H: UserPreferencesChanged
H->>W: Профиль и outbox
W-->>H: Commit
H->>B: Обновить проекцию
```
