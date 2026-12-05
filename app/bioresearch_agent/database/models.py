from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, create_engine, inspect, select, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from bioresearch_agent.settings import DATABASE_URL


class Base(DeclarativeBase):
    pass


class ResearchRun(Base):
    __tablename__ = "research_runs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    request: Mapped[str] = mapped_column(Text, nullable=False)
    request_json: Mapped[str] = mapped_column(Text, nullable=False, default="{}")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending")
    plan_json: Mapped[str | None] = mapped_column(Text, nullable=True)
    trace_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class LiteratureSearch(Base):
    __tablename__ = "literature_searches"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    query: Mapped[str] = mapped_column(Text, nullable=False)
    source: Mapped[str] = mapped_column(String(32), nullable=False, default="PubMed E-utilities")
    max_results: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    sort_order: Mapped[str] = mapped_column(String(32), nullable=False, default="relevance")
    total_results: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    returned_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="succeeded")
    error_category: Mapped[str | None] = mapped_column(String(64), nullable=True)
    error_message: Mapped[str | None] = mapped_column(Text, nullable=True)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(timezone.utc))


class LiteratureEvidence(Base):
    __tablename__ = "literature_evidence"
    __table_args__ = (UniqueConstraint("search_id", "pmid", name="uq_literature_search_pmid"),)

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    search_id: Mapped[str] = mapped_column(ForeignKey("literature_searches.id", ondelete="CASCADE"), nullable=False, index=True)
    pmid: Mapped[str] = mapped_column(String(16), nullable=False)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    abstract: Mapped[str | None] = mapped_column(Text, nullable=True)
    authors_json: Mapped[str] = mapped_column(Text, nullable=False, default="[]")
    publication_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    journal: Mapped[str | None] = mapped_column(Text, nullable=True)
    doi: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_url: Mapped[str] = mapped_column(Text, nullable=False)
    citation: Mapped[str] = mapped_column(Text, nullable=False)
    search_rank: Mapped[int] = mapped_column(Integer, nullable=False)
    retrieved_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


engine = create_engine(DATABASE_URL, connect_args={"check_same_thread": False} if DATABASE_URL.startswith("sqlite") else {})
SessionLocal = sessionmaker(bind=engine, autoflush=False, expire_on_commit=False)


def init_db() -> None:
    Base.metadata.create_all(bind=engine)
    ensure_sqlite_columns(engine, {
        "research_runs": {"request_json": "TEXT NOT NULL DEFAULT '{}'"},
        "literature_searches": {
            "max_results": "INTEGER NOT NULL DEFAULT 20",
            "sort_order": "VARCHAR(32) NOT NULL DEFAULT 'relevance'",
        },
    })


def ensure_sqlite_columns(target_engine, required_columns: dict[str, dict[str, str]]) -> None:
    """Apply small additive SQLite migrations for local development databases."""
    if target_engine.dialect.name != "sqlite":
        return
    inspector = inspect(target_engine)
    tables = set(inspector.get_table_names())
    with target_engine.begin() as connection:
        for table_name, columns in required_columns.items():
            if table_name not in tables:
                continue
            existing = {column["name"] for column in inspect(connection).get_columns(table_name)}
            for column_name, definition in columns.items():
                if column_name not in existing:
                    connection.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {definition}"))


def get_db():
    with SessionLocal() as session:
        yield session


def create_run(session, request: str) -> ResearchRun:
    run = ResearchRun(request=request)
    session.add(run)
    session.commit()
    session.refresh(run)
    return run


def get_run(session, run_id: str) -> ResearchRun | None:
    return session.scalar(select(ResearchRun).where(ResearchRun.id == run_id))
