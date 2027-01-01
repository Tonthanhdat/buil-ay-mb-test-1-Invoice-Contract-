from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field


class Product(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)
    sku: str | None = None
    description: str = Field(min_length=1)
    unit_price: Decimal = Field(ge=0)


class Item(Product):
    qty: Decimal = Field(gt=0)


class CappedItem(Product):
    max_quantity: Decimal | None = Field(ge=0)


class Contract(BaseModel):
    schema_version: Literal["1.0"]
    contract_id: str
    currency: str = Field(pattern="^[A-Z]{3}$")
    net_terms: str
    allowed_variance_pct: Decimal = Field(ge=0, le=100)
    default_tax_rate: Decimal = Field(ge=0, le=1)
    line_items: list[Item | CappedItem] = Field(min_length=1)


class Review(BaseModel):
    schema_version: Literal["1.0"]
    decision: Literal["APPROVE", "REVIEW", "REJECT"]
    note: str = ""


class Versioned(BaseModel):
    schema_version: Literal["1.0"]


class Evidence(BaseModel):
    page_number: int = Field(ge=1)
    bbox: list[Annotated[float, Field(ge=0, le=1)]] = Field(min_length=4, max_length=4)
    raw_text: str
    source: Literal["text_layer", "ocr"]


class FieldValue(BaseModel):
    value: str
    evidence: Evidence


class Row(BaseModel):
    sku: str | None
    description: str
    qty: str
    unit_price: str
    line_total: str
    gross_total: str | None = Field(default=None, exclude_if=lambda v: v is None)
    gross_unit_price: str | None = Field(default=None, exclude_if=lambda v: v is None)
    vat_rate: str | None = Field(default=None, exclude_if=lambda v: v is None)
    evidence: Evidence


class Extraction(Versioned):
    header: dict[str, FieldValue]
    line_items: list[Row]
    page_count: int = Field(ge=1)
    uncertain: list[Evidence]


class Config(BaseModel):
    dpi: int = Field(ge=100, le=300)
    match_review_min: float = Field(ge=0, le=1)
    match_accept_min: float = Field(ge=0, le=1)


class Session(Versioned):
    session_id: str = Field(pattern=r"^ses_[0-9]{8}_[0-9a-f]{12}$")


class Job(Session):
    file_uri: str = Field(pattern="^file:///")
    contract_json: Contract
    config: Config


class Issue(BaseModel):
    code: str
    severity: Literal["Critical", "Warning", "Info"]
    expected: str
    actual: str
    evidence: Evidence | None
    line: int | None


class Latency(BaseModel):
    ocr_ms: float
    match_ms: float
    total_ms: float


class Artifacts(BaseModel):
    pdf_pages_url: str


class Receipt(Session):
    status: Literal["QUEUED", "OCR_RUNNING", "MATCHING_RUNNING", "COMPLETED", "FAILED"]
    poll_after_ms: int


class Completed(Receipt):
    status: Literal["COMPLETED"]
    contract_id: str
    price_basis: Literal["net", "gross"] = "net"
    invoice_sha256: str
    contract_sha256: str
    pipeline_version: str
    decision: Literal["PASS", "REVIEW", "REJECT"]
    latency_ms: Latency
    discrepancies: list[Issue]
    artifacts: Artifacts
    extraction: Extraction
    draft_email: str
    reviews: list[dict]


class Failed(Receipt):
    status: Literal["FAILED"]
    error_code: str
    error: str


class Pending(Receipt):
    status: Literal["QUEUED", "OCR_RUNNING", "MATCHING_RUNNING"]


SessionResponse = Completed | Failed | Pending
