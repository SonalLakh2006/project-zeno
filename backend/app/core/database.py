from __future__ import annotations

from collections.abc import Generator

from sqlalchemy import create_engine, event, inspect, text
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

from app.core.config import get_settings

settings = get_settings()


def _create_engine(url: str):
    is_sqlite = url.startswith("sqlite")
    connect_args = {"check_same_thread": False} if is_sqlite else {}
    eng = create_engine(url, connect_args=connect_args, future=True, pool_pre_ping=True)
    if is_sqlite:

        @event.listens_for(eng, "connect")
        def _set_sqlite_pragma(dbapi_conn, _conn_record):
            cursor = dbapi_conn.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.execute("PRAGMA journal_mode=WAL")
            cursor.close()

    return eng


engine = _create_engine(settings.database_url)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine, future=True)


class Base(DeclarativeBase):
    pass


def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_schema_migrations(target_engine=None) -> None:
    """Apply safe, non-destructive additive column migrations for existing databases.

    Preserves all existing records without dropping or recreating tables.
    """
    eng = target_engine or engine
    inspector = inspect(eng)
    table_names = set(inspector.get_table_names())
    is_sqlite = str(eng.url).startswith("sqlite")

    json_default = "TEXT DEFAULT '[]'" if is_sqlite else "JSONB DEFAULT '[]'::jsonb"
    obj_default = "TEXT DEFAULT '{}'" if is_sqlite else "JSONB DEFAULT '{}'::jsonb"
    bool_false = "BOOLEAN DEFAULT 0" if is_sqlite else "BOOLEAN DEFAULT FALSE"
    bool_true = "BOOLEAN DEFAULT 1" if is_sqlite else "BOOLEAN DEFAULT TRUE"

    table_additions: dict[str, list[tuple[str, str]]] = {
        "users": [
            ("zeno_id", "VARCHAR(60)"),
            ("username", "VARCHAR(60)"),
            ("city", "VARCHAR(80) DEFAULT ''"),
            ("mfa_enabled", bool_false),
            ("mfa_secret", "VARCHAR(128)"),
            ("mfa_pending_secret", "VARCHAR(128)"),
            ("mfa_last_step", "INTEGER"),
            ("mfa_recovery_hashes", json_default),
        ],
        "refresh_tokens": [
            ("family_id", "VARCHAR(36)"),
            ("revoked_reason", "VARCHAR(40)"),
        ],
        "conversations": [
            ("attached_document_ids", json_default),
        ],
        "opportunities": [
            ("education_levels", json_default),
            ("description", "TEXT DEFAULT ''"),
            ("fee_or_stipend", "VARCHAR(120) DEFAULT ''"),
            ("location_or_mode", "VARCHAR(120) DEFAULT 'Online / Verify on official portal'"),
            ("application_deadline", "DATE"),
            ("event_date", "DATE"),
            ("is_recurring", bool_false),
            ("source_type", "VARCHAR(30) DEFAULT 'official_portal'"),
            ("verification_status", "VARCHAR(30) DEFAULT 'verified_portal'"),
            ("status", "VARCHAR(30) DEFAULT 'active'"),
            ("published_by_id", "VARCHAR(36)"),
            ("institution_id", "VARCHAR(36)"),
        ],
        "opportunity_applications": [
            ("application_ref", "VARCHAR(120) DEFAULT ''"),
            ("interview_date", "DATE"),
            ("result_note", "VARCHAR(250) DEFAULT ''"),
            ("reminder_schedule", "TEXT DEFAULT '[14, 7, 3, 1, 0]'" if is_sqlite else "JSONB DEFAULT '[14, 7, 3, 1, 0]'::jsonb"),
        ],
        "examinations": [
            ("topic", "VARCHAR(150) DEFAULT ''"),
            ("instructions", "TEXT DEFAULT ''"),
            ("available_from", "DATETIME" if is_sqlite else "TIMESTAMPTZ"),
            ("available_until", "DATETIME" if is_sqlite else "TIMESTAMPTZ"),
            ("passing_marks", "FLOAT DEFAULT 40.0"),
            ("negative_marking", "FLOAT DEFAULT 0.0"),
            ("status", "VARCHAR(30) DEFAULT 'published'"),
            ("domain_code", "VARCHAR(60) DEFAULT 'general'"),
            ("difficulty_level", "VARCHAR(30) DEFAULT 'mixed'"),
            ("results_published", bool_true),
            ("show_explanations", bool_true),
            ("proctoring_config", obj_default),
        ],
        "exam_attempts": [
            ("visited_ids", json_default),
            ("marked_for_review_ids", json_default),
            ("question_times", obj_default),
            ("current_question_index", "INTEGER DEFAULT 0"),
            ("refresh_count", "INTEGER DEFAULT 0"),
            ("camera_consented", bool_false),
            ("manual_scores", obj_default),
            ("teacher_feedback", "TEXT DEFAULT ''"),
            ("ai_analysis", obj_default),
        ],
        "exam_integrity_events": [
            ("attempt_id", "VARCHAR(36)"),
            ("severity", "VARCHAR(20) DEFAULT 'warning'"),
        ],
        "direct_messages": [
            ("document_id", "VARCHAR(36)"),
            ("attachment_name", "VARCHAR(255) DEFAULT ''"),
        ],
        "communities": [
            ("rules", "TEXT DEFAULT ''"),
            ("tags", json_default),
            ("is_private", bool_false),
        ],
        "community_members": [
            ("role", "VARCHAR(20) DEFAULT 'member'"),
        ],
        "community_posts": [
            ("poll_options", json_default),
        ],
    }

    with eng.begin() as conn:
        for table_name, additions in table_additions.items():
            if table_name not in table_names:
                continue
            existing_cols = {col["name"] for col in inspector.get_columns(table_name)}
            for col_name, col_def in additions:
                if col_name not in existing_cols:
                    conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}"))
        if "users" in table_names:
            # SQLite cannot add UNIQUE constraint inline via ALTER TABLE; add unique indexes safely
            conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_zeno_id ON users (zeno_id)"))
            conn.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_username ON users (username)"))
        if "refresh_tokens" in table_names:
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_refresh_tokens_family_id ON refresh_tokens (family_id)"))
    _ = (obj_default, bool_true)
