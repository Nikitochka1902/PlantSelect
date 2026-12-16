"""Teaching scenarios for the published nursery demonstration configuration."""


CATEGORY = "HYDRANGEA_PANICULATA"
OFFER_CLASS = "C3-Y2"
EXPERT_EMAILS = ("demo-agronomist@example.org", "demo-designer@example.org")


_EXAMPLES = (
    {
        "id": "example-1",
        "title": "Пример 1",
        "description": (
            "Представим обычный сад, где часть дня куст будет в тени. "
            "Почва здесь суглинистая, то есть в ней есть и песок, и глина, а кислотность задана на уровне pH 6. "
            "На один саженец отводим 2 000 рублей и ищем сорт, который будет красиво цвести без сложного ухода. "
            "Расчёт поможет увидеть компромисс между ценой, внешним видом и уходом."
        ),
        "conditions": {
            "winter_min": "-20", "light_code": "PARTIAL_SHADE", "soil_code": "LOAM", "ph": "6.0",
            "moisture_code": "NORMAL", "area": "9", "height_limit": "2.8", "width_limit": "3.0",
        },
        "settings": {"max_budget": "2000", "desired_height": ("0.9", "2.2"), "desired_width": ("0.8", "2.0")},
        "weights": {"C1": "H", "C3": "H", "C5": "MH"},
        "v": "0.5",
    },
    {
        "id": "example-2",
        "title": "Пример 2",
        "description": (
            "Подбираем куст для небольшого солнечного уголка с песчаной почвой. "
            "Когда куст вырастет, его высота должна уложиться в 1,5 метра, а ширина — в 1,65 метра. "
            "Бюджет составляет 1 800 рублей, и хочется тратить как можно меньше времени на уход. "
            "Поэтому в этом примере размер и простота ухода важнее декоративности."
        ),
        "conditions": {
            "winter_min": "-21", "light_code": "SUN", "soil_code": "SAND", "ph": "6.4",
            "moisture_code": "NORMAL", "area": "3", "height_limit": "1.5", "width_limit": "1.65",
        },
        "settings": {"max_budget": "1800", "desired_height": ("0.6", "1.3"), "desired_width": ("0.8", "1.4")},
        "weights": {"C1": "H", "C3": "ML", "C5": "VH", "C10": "VH"},
        "v": "0.35",
    },
    {
        "id": "example-3",
        "title": "Пример 3",
        "description": (
            "Представим просторное солнечное место с влажной глинистой почвой. "
            "Здесь куст может свободно расти, а бюджет в 3 500 рублей позволяет рассмотреть все 20 сортов учебного набора. "
            "На первом месте внешний вид и продолжительность цветения, а цена влияет на рейтинг слабее. "
            "Так можно посмотреть, какие сорта выходят в лидеры, когда места и денег достаточно."
        ),
        "conditions": {
            "winter_min": "-18", "light_code": "SUN", "soil_code": "CLAY", "ph": "6.7",
            "moisture_code": "WET", "area": "16", "height_limit": "4.5", "width_limit": "4.5",
        },
        "settings": {"max_budget": "3500", "desired_height": ("1.2", "3.2"), "desired_width": ("1.0", "3.0")},
        "weights": {"C1": "L", "C3": "VH", "C4": "VH", "C5": "L", "C6": "H"},
        "v": "0.65",
    },
)


def published_examples(uow):
    """Attach the three scenarios to the active set created by the demo loader."""
    experts = [uow.identity.by_email(email) for email in EXPERT_EMAILS]
    if not all(experts):
        return []
    category_id = uow.catalog.active_category_id(CATEGORY)
    if category_id is None:
        return []
    sets = uow.assessments.sets(category_id, "DEMO", None, 1)
    expected_members = {expert.id for expert in experts}
    if not sets or uow.assessments.active_experts(panel_id=sets[0]["panel_id"]) != expected_members:
        return []

    return [dict(example, set_id=sets[0]["id"], offer_class=OFFER_CLASS, settings={
        **example["settings"], "require_available": True, "require_winter": True,
        "require_light": True, "require_soil": True,
    }) for example in _EXAMPLES]
