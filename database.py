"""SQLite persistence layer with strict project-level scoping."""

from __future__ import annotations

import json
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Iterator

from .auth import (
    generate_session_token,
    hash_password,
    hash_session_token,
    normalize_email,
    validate_email,
    verify_password,
)
from .models import (
    ALLOWED_FLAG_STATUSES,
    Project,
    RawReviewInput,
    ReviewRecord,
    SuspicionFlag,
    User,
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Database:
    """Thread-safe SQLite repository enforcing project-scoped queries."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = Path(db_path)
        if str(self.db_path) != ":memory:":
            self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        try:
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS users (
                    id TEXT PRIMARY KEY,
                    full_name TEXT NOT NULL,
                    email TEXT UNIQUE NOT NULL,
                    company TEXT NOT NULL DEFAULT '',
                    role TEXT NOT NULL DEFAULT 'Analyst',
                    password_hash TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS sessions (
                    token_hash TEXT PRIMARY KEY,
                    user_id TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_sessions_user
                    ON sessions(user_id);

                CREATE TABLE IF NOT EXISTS projects (
                    id TEXT PRIMARY KEY,
                    user_id TEXT,
                    name TEXT NOT NULL,
                    brand_name TEXT NOT NULL,
                    category TEXT NOT NULL,
                    competitors_json TEXT NOT NULL,
                    share_token TEXT UNIQUE NOT NULL,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL,
                    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
                );

                CREATE TABLE IF NOT EXISTS reviews (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    review_text TEXT NOT NULL,
                    rating REAL NOT NULL,
                    review_date TEXT NOT NULL,
                    source TEXT NOT NULL,
                    product_brand TEXT NOT NULL,
                    reviewer_id TEXT,
                    sentiment TEXT NOT NULL,
                    sentiment_score REAL NOT NULL,
                    topics_json TEXT NOT NULL,
                    feedback_type TEXT NOT NULL,
                    is_sample INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_reviews_project_date
                    ON reviews(project_id, review_date);

                CREATE INDEX IF NOT EXISTS idx_reviews_project_brand
                    ON reviews(project_id, product_brand);

                CREATE TABLE IF NOT EXISTS suspicion_flags (
                    id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    review_id TEXT NOT NULL,
                    confidence TEXT NOT NULL,
                    risk_score INTEGER NOT NULL,
                    signals_json TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'open',
                    triage_note TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    UNIQUE(project_id, review_id),
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE,
                    FOREIGN KEY (review_id) REFERENCES reviews(id) ON DELETE CASCADE
                );

                CREATE INDEX IF NOT EXISTS idx_flags_project_status
                    ON suspicion_flags(project_id, status);

                CREATE TABLE IF NOT EXISTS project_analyses (
                    project_id TEXT PRIMARY KEY,
                    mode TEXT NOT NULL,
                    provider_name TEXT NOT NULL,
                    summary_json TEXT NOT NULL,
                    analyzed_at TEXT NOT NULL,
                    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
                );
                """
            )
            # Safe migration for pre-auth SQLite databases missing projects.user_id
            cols = {
                row["name"]
                for row in conn.execute("PRAGMA table_info(projects)").fetchall()
            }
            if "user_id" not in cols:
                conn.execute("ALTER TABLE projects ADD COLUMN user_id TEXT")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_projects_user ON projects(user_id)"
            )

    @staticmethod
    def _row_to_user(row: sqlite3.Row) -> User:
        return User(
            id=row["id"],
            full_name=row["full_name"],
            email=row["email"],
            company=row["company"],
            role=row["role"],
            created_at=row["created_at"],
        )

    @staticmethod
    def _row_to_project(row: sqlite3.Row) -> Project:
        return Project(
            id=row["id"],
            user_id=row["user_id"],
            name=row["name"],
            brand_name=row["brand_name"],
            category=row["category"],
            competitors=json.loads(row["competitors_json"]),
            share_token=row["share_token"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    @staticmethod
    def _row_to_review(row: sqlite3.Row) -> ReviewRecord:
        return ReviewRecord(
            id=row["id"],
            project_id=row["project_id"],
            review_text=row["review_text"],
            rating=float(row["rating"]),
            review_date=row["review_date"],
            source=row["source"],
            product_brand=row["product_brand"],
            reviewer_id=row["reviewer_id"],
            sentiment=row["sentiment"],
            sentiment_score=float(row["sentiment_score"]),
            topics=json.loads(row["topics_json"]),
            feedback_type=row["feedback_type"],
            is_sample=bool(row["is_sample"]),
            created_at=row["created_at"],
        )

    @staticmethod
    def _row_to_flag(row: sqlite3.Row) -> SuspicionFlag:
        return SuspicionFlag(
            id=row["id"],
            project_id=row["project_id"],
            review_id=row["review_id"],
            confidence=row["confidence"],
            risk_score=int(row["risk_score"]),
            signals=json.loads(row["signals_json"]),
            status=row["status"],
            triage_note=row["triage_note"],
            updated_at=row["updated_at"],
        )

    # --- User & Session Authentication ---

    def create_user(
        self,
        *,
        full_name: str,
        email: str,
        password: str,
        company: str = "",
        role: str = "Analyst",
    ) -> User:
        clean_name = (full_name or "").strip()
        clean_email = normalize_email(email)
        if not clean_name:
            raise ValueError("Full name is required.")
        if not validate_email(clean_email):
            raise ValueError("Please enter a valid email address.")
        pw_hash = hash_password(password)
        now = utc_now_iso()
        user = User(
            id=f"usr_{uuid.uuid4().hex[:10]}",
            full_name=clean_name,
            email=clean_email,
            company=(company or "").strip(),
            role=(role or "Analyst").strip(),
            created_at=now,
        )
        with self.connect() as conn:
            existing = conn.execute(
                "SELECT id FROM users WHERE email = ?", (clean_email,)
            ).fetchone()
            if existing:
                raise ValueError("An account with this email already exists.")
            conn.execute(
                """
                INSERT INTO users (id, full_name, email, company, role, password_hash, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    user.id,
                    user.full_name,
                    user.email,
                    user.company,
                    user.role,
                    pw_hash,
                    user.created_at,
                ),
            )
        return user

    def get_user_by_email(self, email: str) -> User | None:
        clean_email = normalize_email(email)
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE email = ?", (clean_email,)
            ).fetchone()
            return self._row_to_user(row) if row else None

    def get_user_by_id(self, user_id: str) -> User | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE id = ?", (user_id,)
            ).fetchone()
            return self._row_to_user(row) if row else None

    def authenticate_user(self, email: str, password: str) -> User | None:
        clean_email = normalize_email(email)
        if not clean_email or not password:
            return None
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM users WHERE email = ?", (clean_email,)
            ).fetchone()
            if not row or not verify_password(password, row["password_hash"]):
                return None
            return self._row_to_user(row)

    def ensure_demo_user(self) -> User:
        demo_email = "demo@reviewguard.ai"
        existing = self.get_user_by_email(demo_email)
        if not existing:
            existing = self.create_user(
                full_name="Alex Mercer (Demo)",
                email=demo_email,
                password="DemoPassword123!",
                company="PulseDesk Workspace",
                role="Product Insights Lead",
            )
        # Claim any legacy pre-auth projects (user_id IS NULL) into demo workspace
        with self.connect() as conn:
            conn.execute(
                "UPDATE projects SET user_id = ? WHERE user_id IS NULL",
                (existing.id,),
            )
        return existing

    def create_session(self, user_id: str, ttl_hours: int = 72) -> str:
        raw_token = generate_session_token()
        token_hash = hash_session_token(raw_token)
        now_dt = datetime.now(timezone.utc).replace(microsecond=0)
        expires_at = (now_dt + timedelta(hours=ttl_hours)).isoformat()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO sessions (token_hash, user_id, expires_at, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (token_hash, user_id, expires_at, now_dt.isoformat()),
            )
        return raw_token

    def get_user_by_session_token(self, raw_token: str) -> User | None:
        if not raw_token:
            return None
        token_hash = hash_session_token(raw_token)
        now_iso = utc_now_iso()
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT u.*, s.expires_at
                FROM sessions s
                JOIN users u ON u.id = s.user_id
                WHERE s.token_hash = ?
                """,
                (token_hash,),
            ).fetchone()
            if not row:
                return None
            if row["expires_at"] <= now_iso:
                conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))
                return None
            return self._row_to_user(row)

    def delete_session(self, raw_token: str) -> None:
        if not raw_token:
            return
        token_hash = hash_session_token(raw_token)
        with self.connect() as conn:
            conn.execute("DELETE FROM sessions WHERE token_hash = ?", (token_hash,))

    # --- Project Queries ---

    def list_projects(self, user_id: str | None = None) -> list[Project]:
        with self.connect() as conn:
            if user_id is not None:
                rows = conn.execute(
                    "SELECT * FROM projects WHERE user_id = ? ORDER BY updated_at DESC, created_at DESC",
                    (user_id,),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM projects ORDER BY updated_at DESC, created_at DESC"
                ).fetchall()
            return [self._row_to_project(r) for r in rows]

    def get_project(self, project_id: str, user_id: str | None = None) -> Project | None:
        with self.connect() as conn:
            if user_id is not None:
                row = conn.execute(
                    "SELECT * FROM projects WHERE id = ? AND user_id = ?",
                    (project_id, user_id),
                ).fetchone()
            else:
                row = conn.execute(
                    "SELECT * FROM projects WHERE id = ?", (project_id,)
                ).fetchone()
            return self._row_to_project(row) if row else None

    def get_project_by_share_token(self, token: str) -> Project | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM projects WHERE share_token = ?", (token,)
            ).fetchone()
            return self._row_to_project(row) if row else None

    def create_project(
        self,
        name: str,
        brand_name: str,
        category: str,
        competitors: list[str],
        *,
        user_id: str | None = None,
    ) -> Project:
        now = utc_now_iso()
        project = Project(
            id=f"proj_{uuid.uuid4().hex[:10]}",
            user_id=user_id,
            name=name.strip(),
            brand_name=brand_name.strip(),
            category=category.strip() or "General",
            competitors=[c.strip() for c in competitors if c.strip()],
            share_token=secrets.token_urlsafe(16),
            created_at=now,
            updated_at=now,
        )
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO projects (
                    id, user_id, name, brand_name, category, competitors_json,
                    share_token, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project.id,
                    project.user_id,
                    project.name,
                    project.brand_name,
                    project.category,
                    json.dumps(project.competitors),
                    project.share_token,
                    project.created_at,
                    project.updated_at,
                ),
            )
        return project

    def update_project(
        self,
        project_id: str,
        *,
        user_id: str | None = None,
        name: str | None = None,
        brand_name: str | None = None,
        category: str | None = None,
        competitors: list[str] | None = None,
    ) -> Project | None:
        existing = self.get_project(project_id, user_id=user_id)
        if not existing:
            return None
        updated_name = name.strip() if name is not None and name.strip() else existing.name
        updated_brand = (
            brand_name.strip()
            if brand_name is not None and brand_name.strip()
            else existing.brand_name
        )
        updated_cat = (
            category.strip() if category is not None and category.strip() else existing.category
        )
        updated_comp = (
            [c.strip() for c in competitors if c.strip()]
            if competitors is not None
            else existing.competitors
        )
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                UPDATE projects
                SET name = ?, brand_name = ?, category = ?, competitors_json = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    updated_name,
                    updated_brand,
                    updated_cat,
                    json.dumps(updated_comp),
                    now,
                    project_id,
                ),
            )
        return self.get_project(project_id, user_id=user_id)

    def delete_project(self, project_id: str, *, user_id: str | None = None) -> bool:
        with self.connect() as conn:
            if user_id is not None:
                cur = conn.execute(
                    "DELETE FROM projects WHERE id = ? AND user_id = ?",
                    (project_id, user_id),
                )
            else:
                cur = conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            return cur.rowcount > 0

    def insert_reviews(
        self,
        project_id: str,
        items: list[RawReviewInput],
        *,
        default_brand: str,
        is_sample: bool = False,
    ) -> list[ReviewRecord]:
        now = utc_now_iso()
        records: list[ReviewRecord] = []
        with self.connect() as conn:
            for item in items:
                rec = ReviewRecord(
                    id=f"rev_{uuid.uuid4().hex[:12]}",
                    project_id=project_id,
                    review_text=item.review_text.strip(),
                    rating=float(item.rating),
                    review_date=item.review_date,
                    source=(item.source or "Direct Import").strip(),
                    product_brand=(item.product_brand or default_brand).strip(),
                    reviewer_id=item.reviewer_id.strip() if item.reviewer_id else None,
                    is_sample=is_sample,
                    created_at=now,
                )
                conn.execute(
                    """
                    INSERT INTO reviews (
                        id, project_id, review_text, rating, review_date, source,
                        product_brand, reviewer_id, sentiment, sentiment_score,
                        topics_json, feedback_type, is_sample, created_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        rec.id,
                        rec.project_id,
                        rec.review_text,
                        rec.rating,
                        rec.review_date,
                        rec.source,
                        rec.product_brand,
                        rec.reviewer_id,
                        rec.sentiment,
                        rec.sentiment_score,
                        json.dumps(rec.topics),
                        rec.feedback_type,
                        1 if rec.is_sample else 0,
                        rec.created_at,
                    ),
                )
                records.append(rec)
            conn.execute(
                "UPDATE projects SET updated_at = ? WHERE id = ?",
                (now, project_id),
            )
        return records

    def clear_project_reviews(self, project_id: str, *, sample_only: bool = False) -> int:
        with self.connect() as conn:
            if sample_only:
                cur = conn.execute(
                    "DELETE FROM reviews WHERE project_id = ? AND is_sample = 1",
                    (project_id,),
                )
            else:
                cur = conn.execute(
                    "DELETE FROM reviews WHERE project_id = ?", (project_id,)
                )
            return cur.rowcount

    def list_reviews(
        self,
        project_id: str,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
        brand: str | None = None,
        rating: int | None = None,
        topic: str | None = None,
        sentiment: str | None = None,
        search: str | None = None,
    ) -> list[ReviewRecord]:
        query = "SELECT * FROM reviews WHERE project_id = ?"
        params: list[Any] = [project_id]

        if date_from:
            query += " AND review_date >= ?"
            params.append(date_from)
        if date_to:
            query += " AND review_date <= ?"
            params.append(date_to)
        if brand:
            query += " AND LOWER(product_brand) = LOWER(?)"
            params.append(brand)
        if rating is not None:
            query += " AND CAST(ROUND(rating) AS INTEGER) = ?"
            params.append(int(rating))
        if sentiment:
            query += " AND sentiment = ?"
            params.append(sentiment.lower())
        if search:
            query += " AND (LOWER(review_text) LIKE ? OR LOWER(COALESCE(reviewer_id, '')) LIKE ? OR LOWER(source) LIKE ?)"
            like_val = f"%{search.strip().lower()}%"
            params.extend([like_val, like_val, like_val])

        query += " ORDER BY review_date DESC, created_at DESC"

        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
            records = [self._row_to_review(r) for r in rows]

        if topic:
            t_lower = topic.strip().lower()
            records = [
                r for r in records if any(t.lower() == t_lower for t in r.topics)
            ]
        return records

    def update_review_classifications(
        self, project_id: str, classifications: list[dict[str, Any]]
    ) -> None:
        with self.connect() as conn:
            for item in classifications:
                conn.execute(
                    """
                    UPDATE reviews
                    SET sentiment = ?, sentiment_score = ?, topics_json = ?, feedback_type = ?
                    WHERE id = ? AND project_id = ?
                    """,
                    (
                        item["sentiment"],
                        float(item["sentiment_score"]),
                        json.dumps(item["topics"]),
                        item["feedback_type"],
                        item["review_id"],
                        project_id,
                    ),
                )

    def replace_suspicion_flags(
        self, project_id: str, flags: list[SuspicionFlag]
    ) -> list[SuspicionFlag]:
        now = utc_now_iso()
        with self.connect() as conn:
            existing_rows = conn.execute(
                "SELECT review_id, status, triage_note FROM suspicion_flags WHERE project_id = ?",
                (project_id,),
            ).fetchall()
            preserved = {
                row["review_id"]: (row["status"], row["triage_note"])
                for row in existing_rows
            }

            conn.execute(
                "DELETE FROM suspicion_flags WHERE project_id = ?", (project_id,)
            )
            for flag in flags:
                status, note = preserved.get(flag.review_id, (flag.status, flag.triage_note))
                flag.status = status
                flag.triage_note = note
                flag.updated_at = now
                conn.execute(
                    """
                    INSERT INTO suspicion_flags (
                        id, project_id, review_id, confidence, risk_score,
                        signals_json, status, triage_note, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        flag.id,
                        project_id,
                        flag.review_id,
                        flag.confidence,
                        flag.risk_score,
                        json.dumps(flag.signals),
                        flag.status,
                        flag.triage_note,
                        flag.updated_at,
                    ),
                )
        return self.list_suspicion_flags(project_id)

    def list_suspicion_flags(
        self, project_id: str, *, status: str | None = None
    ) -> list[SuspicionFlag]:
        query = "SELECT * FROM suspicion_flags WHERE project_id = ?"
        params: list[Any] = [project_id]
        if status:
            query += " AND status = ?"
            params.append(status.lower())
        query += " ORDER BY risk_score DESC, updated_at DESC"
        with self.connect() as conn:
            rows = conn.execute(query, params).fetchall()
            return [self._row_to_flag(r) for r in rows]

    def update_flag_status(
        self,
        project_id: str,
        flag_id: str,
        status: str,
        triage_note: str | None = None,
    ) -> SuspicionFlag | None:
        normalized = status.strip().lower()
        if normalized not in ALLOWED_FLAG_STATUSES:
            raise ValueError(
                f"Unsupported status '{status}'. Must be one of: {', '.join(sorted(ALLOWED_FLAG_STATUSES))}"
            )
        now = utc_now_iso()
        with self.connect() as conn:
            if triage_note is not None:
                cur = conn.execute(
                    """
                    UPDATE suspicion_flags
                    SET status = ?, triage_note = ?, updated_at = ?
                    WHERE id = ? AND project_id = ?
                    """,
                    (normalized, triage_note.strip(), now, flag_id, project_id),
                )
            else:
                cur = conn.execute(
                    """
                    UPDATE suspicion_flags
                    SET status = ?, updated_at = ?
                    WHERE id = ? AND project_id = ?
                    """,
                    (normalized, now, flag_id, project_id),
                )
            if cur.rowcount == 0:
                return None
            row = conn.execute(
                "SELECT * FROM suspicion_flags WHERE id = ? AND project_id = ?",
                (flag_id, project_id),
            ).fetchone()
            return self._row_to_flag(row) if row else None

    def save_project_analysis(
        self,
        project_id: str,
        mode: str,
        provider_name: str,
        summary: dict[str, Any],
    ) -> None:
        now = utc_now_iso()
        with self.connect() as conn:
            conn.execute(
                """
                INSERT INTO project_analyses (project_id, mode, provider_name, summary_json, analyzed_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(project_id) DO UPDATE SET
                    mode = excluded.mode,
                    provider_name = excluded.provider_name,
                    summary_json = excluded.summary_json,
                    analyzed_at = excluded.analyzed_at
                """,
                (project_id, mode, provider_name, json.dumps(summary), now),
            )

    def get_project_analysis(self, project_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM project_analyses WHERE project_id = ?", (project_id,)
            ).fetchone()
            if not row:
                return None
            return {
                "project_id": row["project_id"],
                "mode": row["mode"],
                "provider_name": row["provider_name"],
                "summary": json.loads(row["summary_json"]),
                "analyzed_at": row["analyzed_at"],
            }
