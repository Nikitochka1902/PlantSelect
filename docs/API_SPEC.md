# Предварительный REST API

**Оглавление**

- [Маршруты и ошибки](#маршруты-и-ошибки)
- [Анализ чувствительности](#анализ-чувствительности)
- [Концептуальные примеры](#концептуальные-примеры)

Базовый путь `/api/v1`. JSON использует camelCase, идентификаторы UUID, даты ISO 8601 UTC, десятичные значения с требуемой точностью передаются строками. Списки имеют items и nextCursor. Параметры limit (1–100) и cursor необязательны. Изменения используют expectedVersion. Аутентификация — серверная сессия через cookie HttpOnly, Secure, SameSite=Lax и защита CSRF для изменений. Гостевой токен подбора выдаётся в ответе и предъявляется заголовком X-Recommendation-Token.

## Маршруты и ошибки

Ошибки оформляются как application/problem+json с status, code, detail, fieldErrors и traceId. Общие ошибки 401 для отсутствующей сессии, 403 для недостаточной роли, 404 для чужого объекта или отсутствующей записи, 409 для конфликта версии и ключа идемпотентности, 422 для ошибок полей и несовместимых параметров, 429 для ограничения частоты.

| Метод и путь | Доступ | Вход | Успех и специальные ошибки |
|---|---|---|---|
| POST /auth/register | Все | email, password | 201 UserPublic, 409, 422 |
| POST /auth/login | Все | email, password | 200 UserPublic и cookie, 401, 429 |
| POST /auth/logout | Вошедший | CSRF | 204 |
| GET /users/me | Вошедший | — | 200 UserPublic |
| GET /users | Админ | status, role, cursor | 200 список UserPublic |
| PATCH /users/{id}/roles | Админ | roles, expectedVersion | 200 UserPublic, 404/409/422 |
| GET /plants | Все | categoryId, available, q, cursor | 200 список PlantCard с полем offer, 422 |
| GET /plants/offer-classes | Все | categoryId | 200 сопоставимые классы предложений, 404 |
| GET /admin/plants | Админ | categoryId, cursor | 200 список сортов, включая черновики |
| GET /admin/plants/{id} | Админ | id | 200 PlantDetail с любым статусом, 404 |
| GET /plants/{id} | Все | id | 200 PlantDetail, 404 |
| POST /plants | Админ | species, cultivar, categoryId, source, tradeName? | 201 PlantDetail, 409/422 |
| PATCH /plants/{id} | Админ | status, characteristics, offers, expectedVersion | 200 PlantDetail, 404/409/422 |
| GET, POST /categories | Все для GET, админ для POST | GET cursor, POST code/name | 200 список Category или 201 Category, 409/422 |
| PATCH /categories/{id} | Админ | name, active, expectedVersion | 200 Category, 404/409/422 |
| GET, POST /criteria/sets | Все для GET, админ для POST | GET categoryId, POST categoryId/provenance/expertIds/ratingScaleId?/weightScaleId? | 200 опубликованные версии, 201 CriterionSet, 409/422 |
| GET /criteria/examples | Все | — | 200 учебные примеры в `items` |
| GET, POST /linguistic-scales | Все для GET, админ для POST | GET purpose, POST code/purpose/terms | 200 опубликованные ScaleVersion, 201 ScaleVersion, 409/422 |
| GET /expert-assessments | Эксперт или админ | plantId, criterionId, cursor | 200 свои ревизии для эксперта, все для админа |
| GET /expert-assessments/{id}/revisions | Эксперт-автор или админ | id | 200 список ревизий, 404 |
| GET /expert-assessments/coverage | Эксперт или админ | setId, cursor | 200 сводка заполненности по сортам и критериям |
| POST /expert-assessments | Эксперт | setId, plantId, criterionVersionId, scaleVersionId, term, source, comment | 201 AssessmentRevision, 409/422 |
| PATCH /expert-assessments/{id} | Эксперт-автор | term, source, comment, expectedVersion | 200 AssessmentRevision, 404/409/422 |
| GET, POST /garden-profiles | Покупатель | GET cursor, POST name/conditions | 200 список или 201 GardenProfile, 422 |
| GET, PATCH, DELETE /garden-profiles/{id} | Владелец | PATCH поля и expectedVersion, DELETE If-Match | 200 GardenProfile или 204 архив, 404/409/422 |
| GET, POST /preference-profiles | Покупатель | GET gardenId, POST gardenId/setId/settings/weights | 200 список или 201 PreferenceProfile, 404/422 |
| GET, PATCH, DELETE /preference-profiles/{id} | Владелец | PATCH settings, weights, expectedVersion, DELETE If-Match | 200 PreferenceProfile или 204 архив, 404/409/422 |
| POST /recommendations | Гость или покупатель | mode, setId, offerClass или класс сохранённого пресета, gardenId либо inline либо preferenceId, overrides?, v? | 201 Recommendation, включая EMPTY; 200 повтор по ключу, 404/409/422 |
| GET /recommendations | Покупатель | cursor, outcome | 200 своя история |
| GET /admin/recommendations/statistics | Админ | — | 200 агрегированные количества по исходам |
| GET /recommendations/{id} | Владелец или токен | id | 200 Recommendation, 404 |
| GET /recommendations/{id}/trace | Владелец или токен | id | 200 Trace, 404 |
| POST /recommendations/{id}/sensitivity | Владелец или токен | 1–50 scenarios с v и/или weights | 200 сравнение, 404/409/422 |
| POST /recommendations/{id}/rerun | Владелец | source SNAPSHOT или LIVE | 201 Recommendation, 404/409/422 |
| GET, POST /plants/transfer | Админ | GET format/cursor/limit, POST records либо csv и dryRun | 200 экспорт или отчёт импорта, 409/422 |

UserPublic содержит id/email/roles/version, PlantCard — id/species/cultivar/categoryId, PlantDetail дополняет их characteristics/offers/images/version. Category и ScaleVersion содержат ID, код, версию или признак активности и версионируемое содержимое. PreferenceProfile и GardenProfile добавляют id/version к данным запроса. Для импорта сначала валидируется весь пакет и показываются ошибки по строкам, применение идёт командами по агрегатам с итогом по каждой записи. Маршрут transfer объявляется перед маршрутом по id.

Профили возвращают ETag с номером версии. Для архивирования передаётся If-Match. PATCH условий и настроек объединяет только переданные поля. Явный null очищает необязательное значение. Поле weights в PATCH пресета заменяет карту переопределений целиком.

При запуске inline содержит объект условий участка, такой же как conditions в профиле. Если переданы и gardenId, и preferenceId, пресет должен принадлежать этому участку. overrides содержит settings и weights; при запуске обе карты дополняют сохранённый пресет. Для выключения критерия передайте 0. Для DEMO используется явный режим RESEARCH.

Ключ Idempotency-Key действует для покупателя и одной операции. Повтор с тем же телом и ключом возвращает сохранённый результат со статусом 200. Использование ключа для другого запроса возвращает 409. Трасса включает snapshotHash, который сохраняется при повторе SNAPSHOT. LIVE создаёт новый снимок с актуальными данными.

`GET /criteria/examples` возвращает имя и описание каждого учебного примера (`id`, `title`, `description`), ссылку на опубликованный набор (`setId`) и стартовые параметры расчёта (`offerClass`, `conditions`, `settings`, `weights`, `v`). Мастер использует `conditions` для поля `inline` и передаёт `settings` и `weights` в `overrides`. При отсутствии встроенного учебного набора возвращается пустой `items`.

## Анализ чувствительности

`POST /recommendations/{id}/sensitivity` рассчитывает сценарии по сохранённому снимку ранжированной сессии. В запросе передаётся от 1 до 50 сценариев. Каждый задаёт `v` в диапазоне от 0 до 1 включительно, веса одного или нескольких активных критериев либо оба параметра. Остальные параметры берутся из исходного расчёта. Чтобы воспроизвести его, передайте исходное `v` из трассы.

Веса задаются кодами терминов из `weightTerms` исходной трассы. Число `0` обнуляет вклад критерия. Матрица и состав сортов берутся из снимка для всех сценариев. Допустим хотя бы один положительный вес. Гостевой доступ требует заголовок `X-Recommendation-Token`.

```json
{"scenarios":[{"v":"0.5"},{"v":"0"},{"v":"1"},{"weights":{"C1":"VH","C5":0}}]}
```

Ответ `200` содержит `id`, `snapshotHash` и массив `scenarios` в порядке запроса. Для успешного сценария возвращаются `index`, `v`, действующие `weights`, `ranking` с местами и значениями S/R/Q и `compromise` с идентификаторами сортов. Индекс начинается с нуля. Ошибка отдельного сценария возвращается по его индексу в объекте `error` с полями `code`, `detail` и `fieldErrors`. Результаты остальных сценариев остаются доступны.

Коды ошибки сценария включают `INVALID_SCENARIO` для некорректных полей, `INACTIVE_CRITERION` для отсутствующего в матрице критерия, `UNKNOWN_WEIGHT_TERM` для неизвестного термина и `ALL_ZERO_WEIGHTS` для полностью нулевых весов. Статус `422` для всего запроса означает неверную структуру запроса или отсутствие ранжирования исходной сессии (`SENSITIVITY_REQUIRES_RANKING`). Для недоступной сессии возвращается `404`, для повреждённого или неподдерживаемого снимка — `409`.

API выполняет сравнение по запросу. Сохранённая сессия предоставляет исходный рейтинг, состав компромисса и `snapshotHash` для каждого сравнения.

## Концептуальные примеры

ID в примерах сокращены для читаемости. Профиль участка, POST /garden-profiles:

```json
{"name":"Северный сад","conditions":{"regionCode":"RU-SPE","winterMin":"-26","lightCode":"PARTIAL_SHADE","soilCode":"LOAM","ph":"5.6","moistureCode":"NORMAL","area":"12","widthLimit":"2"}}
```

Пресет, POST /preference-profiles:

```json
{"gardenId":"garden-1","setId":"set-v1","name":"Вдоль дорожки","settings":{"offerClass":"C3-Y2","maxBudget":"3000.00","requireAvailable":true,"desiredWidth":["0.8","1.5"]},"weights":{"C1":"H","C3":"VH","C5":"M","C10":"H"}}
```

Ответ каталога, GET /plants:

```json
{"items":[{"id":"plant-1","species":"Hydrangea paniculata","cultivar":"Limelight","categoryId":"category-1"}],"nextCursor":null}
```

Оценка, POST /expert-assessments:

```json
{"setId":"set-v1","plantId":"plant-1","criterionVersionId":"c3-v1","scaleVersionId":"rating-v1","term":"G","source":"Наблюдения в питомнике, сезон 2025","comment":"Сохраняет выразительную форму куста к концу сезона."}
```

Запуск, POST /recommendations:

```json
{"mode":"ADVANCED","setId":"set-v1","offerClass":"C3-Y2","gardenId":"garden-1","preferenceId":"preset-1","v":"0.65"}
```

Результат GET /recommendations/{id}, синтетический фрагмент:

```json
{"id":"run-1","outcome":"RANKED","ranking":[{"plantId":"plant-1","rankQ":1,"rankS":1,"rankR":1,"s":"0.120","r":"0.120","q":"0"}],"compromise":["plant-1"],"excluded":[],"traceAvailable":true}
```

Трасса GET /recommendations/{id}/trace, синтетический фрагмент:

```json
{"engineVersion":"1","v":"0.65","weights":{"C3":"0.8"},"weightTerms":["L","M","H"],"matrix":[{"plantId":"plant-1","criterion":"C3","aggregated":["0.7","0.8","0.8","0.9"],"crisp":"0.8","loss":"0"}],"extrema":{"C3":{"best":"0.8","worst":"0.5"}},"checks":{"acceptableAdvantage":true,"acceptableStability":true,"dq":"0.5"}}
```

Трасса возвращает также версии конфигурации, исходные термины веса в `criteria`, три рейтинга, исключённые варианты и диагностические флаги. Поле `loss` — взвешенная потеря по критерию. Публичный DTO обезличивает экспертов.
