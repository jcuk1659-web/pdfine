"""SQLAlchemy models for users, documents and payments."""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    telegram_id: Mapped[int | None] = mapped_column(Integer, unique=True, nullable=True)
    session_token: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    pages_balance: Mapped[int] = mapped_column(Integer, nullable=False, default=3)
    pro_editor_until: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)

    documents: Mapped[list[Document]] = relationship(back_populates="user")
    payments: Mapped[list[Payment]] = relationship(back_populates="user")


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    filename: Mapped[str] = mapped_column(String(512), nullable=False)
    total_pages: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    translated_pages: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    blocks_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    original_pdf_path: Mapped[str] = mapped_column(String(1024), nullable=False)
    result_pdf_path: Mapped[str | None] = mapped_column(String(1024), nullable=True)
    profile: Mapped[str] = mapped_column(String(32), nullable=False, default="general")
    source_lang: Mapped[str] = mapped_column(String(16), nullable=False, default="auto")
    target_lang: Mapped[str] = mapped_column(String(16), nullable=False, default="ru")
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="ready")
    charged_pages: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    job_pages_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    error_message: Mapped[str] = mapped_column(String(512), nullable=False, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)

    user: Mapped[User] = relationship(back_populates="documents")


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("users.id"), nullable=False)
    amount: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    pages_added: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    pack_id: Mapped[str] = mapped_column(String(32), nullable=False, default="")
    provider_payment_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, nullable=False, default=datetime.utcnow)

    user: Mapped[User] = relationship(back_populates="payments")
