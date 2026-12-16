# Демонстрационные данные PlantSelect

Восемь сортов гортензии получили вымышленные предложения класса C3-Y2. В примере это двухлетние саженцы в контейнерах 3 л. Цены, наличие, условия выращивания и оценки входят в вымышленный учебный набор. Названия сортов взяты из каталога, введённого на этапе 4. Два вымышленных эксперта оценили декоративность, сложность ухода и устойчивость к заболеваниям. [Источники каталога](STAGE_04_REPORT.md)

| Сорт | Цена, ₽ | Декоративность C3 | Сложность ухода C5 | Устойчивость C6 |
|---|---:|---|---|---|
| Bobo | 1 290 | G / MG | P / MP | G / MG |
| Little Lime | 1 390 | G / G | MP / F | G / MG |
| Limelight | 1 490 | VG / VG | MG / F | G / G |
| Vanille Fraise | 1 590 | VG / G | MG / G | MG / G |
| Polar Bear | 1 690 | VG / G | F / MG | VG / G |
| Phantom | 1 790 | VG / VG | G / MG | G / VG |
| Pinky-Winky | 1 990 | G / VG | MG / F | G / MG |
| Skyfall | 2 190 | VG / G | MG / F | G / MG |

В ячейках сначала указана оценка вымышленного агронома, затем оценка вымышленного дизайнера. Обозначения соответствуют лингвистической шкале от VP до VG. [Модель критериев и шкал](CRITERIA_MODEL.md)

## Загрузка в локальный PostgreSQL

Запускайте команды из папки PlantSelect после установки зависимостей. Используйте локальную базу и роль с правом создавать схемы. Загрузчик берёт подключение из отдельной переменной PLANTSELECT_DEMO_DATABASE_URL. Он создаёт схему `plantselect_demo` и применяет к ней миграции. Пользователи, предложения и их оценки загружаются одной транзакцией. Для дополнительной схемы можно выбрать имя через `--schema plantselect_demo_preview`. Существующие схемы допустимы только при наличии метки загрузчика. Повторный запуск в той же демонстрационной схеме печатает пример без дублирования записей. [Установка зависимостей](STAGE_03_REPORT.md)

```powershell
$env:PYTHONPATH = "backend/src"
$env:PYTHONIOENCODING = "utf-8"
$env:PLANTSELECT_DEMO_DATABASE_URL = "postgresql+psycopg://user:password@localhost/plantselect"
$demo = .venv/Scripts/python -m plantselect.demo_data | ConvertFrom-Json
$demo.ranking | Select-Object rankQ, plantLabel, q
$demo.request | ConvertTo-Json -Depth 10 | Set-Content -Encoding utf8 .venv/demo-request.json
```

Для просмотра примера через API направьте локальный сервер в демонстрационную схему. В строке подключения ниже укажите те же параметры базы.

```powershell
$env:PLANTSELECT_DATABASE_URL = "postgresql+psycopg://user:password@localhost/plantselect?options=-csearch_path%3Dplantselect_demo"
.venv/Scripts/python -m uvicorn plantselect.bootstrap:create_app --factory
```

В новом терминале отправьте сохранённый запрос. Пример использует режим RESEARCH, полутень, суглинок с pH 6, зимний минимум −20 °C и бюджет 2 000 ₽.

```powershell
Invoke-RestMethod -Uri "http://127.0.0.1:8000/api/v1/recommendations" -Method Post `
  -ContentType "application/json" -Body (Get-Content -Raw .venv/demo-request.json)
```

Компромиссный набор включает Polar Bear, Little Lime и Limelight. Skyfall превышает бюджет. JSON загрузчика также содержит матрицу, активные веса и заранее рассчитанные варианты чувствительности для настольного прототипа. [Контракт REST](API_SPEC.md)
