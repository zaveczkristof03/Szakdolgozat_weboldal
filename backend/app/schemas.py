"""Bejövő és kimenő adatok ellenőrzése (Pydantic).

Mit csinál? Mielőtt bármi az adatbázisba kerülne, itt ellenőrizzük:
- a kötelező szövegek nem üresek,
- a számok nem negatívak, a hiányzó szám ``null`` (nem 0!),
- a DOI ``10.xxxx/...`` formátumú,
- a ``last_verified`` valódi dátum (ÉÉÉÉ-HH-NN),
- a linkek csak http(s) címek lehetnek (``javascript:`` stb. tiltva),
- az EKG-elvezetések száma nem lehet több, mint a jelcsatornáké,
- a felvételi hossz alsó határa nem nagyobb a felsőnél,
- az annotációtípusok csak a rögzített szótár elemei lehetnek, ismétlés nélkül.
Amit a séma NEM tud ellenőrizni: hogy egy formailag helyes érték (pl. 360 Hz)
egyezik-e a forrással. Erre a fejléc-ellenőrzés (``scripts/audit_headers.py``)
és a ``tests/test_header_audit.py`` szolgál.
Ha valami nem stimmel, az API 422-es hibát ad, érthető üzenettel.
"""

from __future__ import annotations

import re
from datetime import date
from typing import Literal

from pydantic import AnyHttpUrl, BaseModel, Field, TypeAdapter, ValidationError, field_validator, model_validator

from .fields import ANNOTATION_TYPES

URL_ADAPTER = TypeAdapter(AnyHttpUrl)
AnnotationType = Literal["beat", "rhythm", "st", "waveform", "diagnostic", "signal-quality"]
assert set(AnnotationType.__args__) == set(ANNOTATION_TYPES)  # a két lista nem csúszhat el
DOI_PATTERN = re.compile(r"^10\.\d{4,9}/\S+$")

OPTIONAL_TEXT_FIELDS = (
    "short_name", "records_label", "duration", "annotations", "file_format", "version", "doi",
    "source_database_id", "provenance_url", "license", "access_conditions",
    "lightwave_database_id", "last_verified",
)


def _http_url(value: str, label: str) -> str:
    try:
        return str(URL_ADAPTER.validate_python(value))
    except ValidationError as error:
        raise ValueError(f"{label} must be a valid HTTP or HTTPS URL.") from error


class DatasetInput(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    short_name: str | None = Field(default=None, max_length=100)
    # A hiányzó szám None marad: nem találunk ki 0-t, 250 Hz-et vagy 2 elvezetést.
    records: int | None = Field(default=None, ge=0)
    records_label: str | None = Field(default=None, max_length=100)
    subject_count: int | None = Field(default=None, ge=0)
    frequency: int | None = Field(default=None, gt=0)
    leads: int | None = Field(default=None, gt=0)
    signal_channels: int | None = Field(default=None, gt=0)
    category: str = Field(min_length=1, max_length=150)
    duration: str | None = Field(default=None, max_length=300)
    duration_min_s: float | None = Field(default=None, gt=0)
    duration_max_s: float | None = Field(default=None, gt=0)
    annotations: str | None = Field(default=None, max_length=2000)
    file_format: str | None = Field(default=None, max_length=300)
    version: str | None = Field(default=None, max_length=100)
    doi: str | None = Field(default=None, max_length=300)
    source_database_id: str | None = Field(default=None, max_length=200)
    source_url: str = Field(default="", max_length=1000)
    provenance_url: str | None = Field(default=None, max_length=1000)
    license: str | None = Field(default=None, max_length=300)
    access_conditions: str | None = Field(default=None, max_length=1000)
    lightwave_database_id: str | None = Field(default=None, max_length=200)
    last_verified: str | None = Field(default=None, max_length=30)
    description: str = Field(default="", max_length=5000)
    annotation_types: list[AnnotationType] = Field(default_factory=list)

    @field_validator("name", "category")
    @classmethod
    def strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("This field cannot be empty.")
        return value

    @field_validator("description")
    @classmethod
    def strip_description(cls, value: str) -> str:
        return value.strip()

    @field_validator(*OPTIONAL_TEXT_FIELDS, mode="before")
    @classmethod
    def empty_text_is_missing(cls, value: object) -> object:
        if isinstance(value, str):
            value = value.strip()
            return value or None
        return value

    @field_validator("source_url")
    @classmethod
    def validate_source_url(cls, value: str) -> str:
        value = value.strip()
        return _http_url(value, "Source URL") if value else ""

    @field_validator("provenance_url")
    @classmethod
    def validate_provenance_url(cls, value: str | None) -> str | None:
        return None if value is None else _http_url(value, "Provenance URL")

    @field_validator("doi")
    @classmethod
    def validate_doi(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = re.sub(r"^(https?://(dx\.)?doi\.org/|doi:)", "", value, flags=re.IGNORECASE)
        if not DOI_PATTERN.match(value):
            raise ValueError("DOI must look like 10.xxxx/identifier.")
        return value

    @field_validator("last_verified")
    @classmethod
    def validate_last_verified(cls, value: str | None) -> str | None:
        if value is None:
            return None
        try:
            return date.fromisoformat(value).isoformat()
        except ValueError as error:
            raise ValueError("Last verified must be a date in YYYY-MM-DD format.") from error


    @field_validator("annotation_types")
    @classmethod
    def unique_annotation_types(cls, value: list[str]) -> list[str]:
        if len(set(value)) != len(value):
            raise ValueError("Annotation types must not repeat.")
        return value

    @model_validator(mode="after")
    def consistent_counts(self) -> "DatasetInput":
        if self.leads is not None and self.signal_channels is not None and self.leads > self.signal_channels:
            raise ValueError("The number of ECG leads cannot exceed the number of signal channels.")
        if self.duration_min_s is not None and self.duration_max_s is not None and self.duration_min_s > self.duration_max_s:
            raise ValueError("Minimum recording duration cannot exceed the maximum.")
        return self


class DatasetRecord(DatasetInput):
    id: int


class DatasetPage(BaseModel):
    items: list[DatasetRecord]
    total: int
    page: int
    page_size: int
