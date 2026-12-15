from enum import StrEnum


class PlantStatus(StrEnum):
    DRAFT = "DRAFT"
    ACTIVE = "ACTIVE"
    ARCHIVED = "ARCHIVED"


class CatalogError(Exception):
    status = 400
    code = "CATALOG_ERROR"


class RecordNotFound(CatalogError):
    status = 404
    code = "RECORD_NOT_FOUND"


class Conflict(CatalogError):
    status = 409
    code = "CONFLICT"


class InvalidCatalogData(CatalogError):
    status = 422
    code = "INVALID_CATALOG_DATA"
