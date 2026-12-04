"""Column Intelligence data model, shared by every later pipeline step."""

from __future__ import annotations

from enum import StrEnum

from pydantic import BaseModel, Field


class SemanticType(StrEnum):
    money = "money"
    percent = "percent"
    count = "count"
    quantity = "quantity"
    number = "number"
    score = "score"
    date = "date"
    category = "category"
    boolean = "boolean"
    location = "location"
    identifier = "identifier"
    text = "text"
    email = "email"
    phone = "phone"
    person_name = "person_name"
    address = "address"
    government_id = "government_id"


NUMERIC_TYPES = {
    SemanticType.money,
    SemanticType.percent,
    SemanticType.count,
    SemanticType.quantity,
    SemanticType.number,
    SemanticType.score,
}
PERSONAL_TYPES = {
    SemanticType.email,
    SemanticType.phone,
    SemanticType.person_name,
    SemanticType.address,
    SemanticType.government_id,
}


class Role(StrEnum):
    metric = "metric"
    dimension = "dimension"  # shown to users as "Grouping"
    time = "time"
    identifier = "identifier"
    ignore = "ignore"


class Sensitivity(StrEnum):
    public = "public"
    internal = "internal"
    personal = "personal"
    highly_sensitive = "highly_sensitive"

    @property
    def rank(self) -> int:
        return list(Sensitivity).index(self)

    @property
    def is_private(self) -> bool:
        return self in (Sensitivity.personal, Sensitivity.highly_sensitive)


class Aggregation(StrEnum):
    sum = "sum"
    average = "average"
    rate = "rate"  # share of rows with the positive value (yes/no columns)
    count_distinct = "count_distinct"
    none = "none"


class Domain(StrEnum):
    retail = "retail"
    ecommerce = "ecommerce"
    saas = "saas"
    marketing = "marketing"
    sales = "sales"
    finance = "finance"
    hr = "hr"
    operations = "operations"
    logistics = "logistics"
    healthcare = "healthcare"
    education = "education"
    generic = "generic"


class ColumnStats(BaseModel):
    missing_pct: float
    unique_count: int
    examples: list[str] = Field(default_factory=list)  # already masked when private


class ColumnProfile(BaseModel):
    name: str
    label: str
    description: str
    semantic_type: SemanticType
    role: Role
    sensitivity: Sensitivity
    sensitivity_reason: str = ""
    aggregation: Aggregation
    unit: str | None = None
    positive_value: str | None = None
    synonyms: list[str] = Field(default_factory=list)
    is_main_metric: bool = False
    user_edited: list[str] = Field(default_factory=list)
    stats: ColumnStats


class DatasetProfile(BaseModel):
    domain: Domain
    title: str
    summary: str
    row_meaning: str
    main_metric: str | None
    generated_by: str  # "ai" or "rules"
    columns: list[ColumnProfile]

    def column(self, name: str) -> ColumnProfile | None:
        return next((c for c in self.columns if c.name == name), None)


# ── What Claude returns (structured output) ─────────────────────────────────


class AIColumnLabel(BaseModel):
    name: str = Field(description="Exact column name as given")
    label: str = Field(description="Short business-friendly name, max 5 words")
    description: str = Field(description="One plain sentence: what this column records")
    semantic_type: SemanticType
    role: Role
    sensitivity: Sensitivity
    aggregation: Aggregation
    unit: str | None = Field(description="Currency symbol or unit such as %, km, days; null if none")
    synonyms: list[str] = Field(description="2-4 words a business user might say for this column")


class AIDatasetUnderstanding(BaseModel):
    domain: Domain
    title: str = Field(description="What this dataset is, max 5 words, e.g. 'Online store orders'")
    summary: str = Field(description="One sentence a business owner would understand")
    row_meaning: str = Field(description="What one row represents, e.g. 'Each row is one order'")
    main_metric: str | None = Field(
        description="Exact name of the column the business most wants to improve, or null"
    )
    columns: list[AIColumnLabel]
