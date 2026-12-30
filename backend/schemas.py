"""Pydantic v2 API schemas."""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class EditorBlockIn(BaseModel):
    id: str
    page_index: int
    bbox: list[float]
    text: str = ""
    translation: str = ""
    font_size: float = 11
    color: list[float] = Field(default_factory=lambda: [0.0, 0.0, 0.0])
    bold: bool = False
    align: int = 0
    single_line: bool = True
    background: list[float] | None = None
    in_table: bool = False


class PreviewOut(BaseModel):
    page: int
    url: str


class PageMetricOut(BaseModel):
    page: int
    width: float
    height: float


class PublicConfigOut(BaseModel):
    telegram_bot_username: str = ""
    telegram_bonus_pages: int = 2
    guest_free_pages: int = 2
    payments_enabled: bool = False


class PaymentCreateIn(BaseModel):
    pack_id: str
    pack_count: int = 1
    return_path: str | None = None


class PaymentCreateOut(BaseModel):
    confirmation_url: str


class PaymentSyncOut(BaseModel):
    pages_balance: int


class UserMeOut(BaseModel):
    id: int
    pages_balance: int
    telegram_linked: bool
    pro_editor_until: datetime | None
    session_token: str


class UploadOut(BaseModel):
    document_id: int
    filename: str
    total_pages: int
    translated_pages: int
    pages_charged: int
    pages_balance: int
    truncated: bool
    profile: str
    status: str = "ready"
    charged_pages: int = 0
    pages_due: int = 0
    error_message: str = ""
    blocks: list[EditorBlockIn]
    previews: list[PreviewOut]
    original_previews: list[PreviewOut] = Field(default_factory=list)
    layout_previews: list[PreviewOut] = Field(default_factory=list)
    pages: list[PageMetricOut] = Field(default_factory=list)


class RebuildIn(BaseModel):
    blocks: list[EditorBlockIn]


class RebuildOut(BaseModel):
    document_id: int
    translated_pages: int
    blocks: list[EditorBlockIn]
    previews: list[PreviewOut]
    original_previews: list[PreviewOut] = Field(default_factory=list)
    layout_previews: list[PreviewOut] = Field(default_factory=list)
    pages: list[PageMetricOut] = Field(default_factory=list)
    download_url: str


class DocumentOut(BaseModel):
    document_id: int
    filename: str
    total_pages: int
    translated_pages: int
    pages_balance: int
    status: str = "ready"
    charged_pages: int = 0
    pages_due: int = 0
    error_message: str = ""
    blocks: list[EditorBlockIn]
    previews: list[PreviewOut]
    original_previews: list[PreviewOut]
    layout_previews: list[PreviewOut] = Field(default_factory=list)
    pages: list[PageMetricOut]
    download_url: str


class ErrorOut(BaseModel):
    detail: str
