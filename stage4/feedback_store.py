"""Local, privacy-conscious feedback storage for Stage 4 recommendations.

Only explicit user ratings are stored. No process names, system measurements,
free-form text, or telemetry are collected by this module.
"""

import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pc_assistant.app_paths import get_database_path


HELPFULNESS_VALUES = frozenset({"helpful", "not_helpful", "unsure"})
OUTCOME_VALUES = frozenset({"improved", "unchanged", "worsened", "not_checked"})
MAX_FEEDBACK_RECORDS = 2000
IDENTIFIER_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9:_-]{0,159}$")
FEEDBACK_ID_PATTERN = re.compile(r"^[A-Fa-f0-9-]{16,64}$")


def _validate_identifier(value, field_name):
    if not isinstance(value, str):
        raise ValueError(f"{field_name} должен быть текстовым идентификатором.")
    normalized = value.strip()
    if not IDENTIFIER_PATTERN.fullmatch(normalized):
        raise ValueError(f"Некорректный {field_name}.")
    return normalized


def _validate_feedback_id(value):
    if not isinstance(value, str):
        raise ValueError("feedback_id должен быть строкой.")
    normalized = value.strip()
    if not FEEDBACK_ID_PATTERN.fullmatch(normalized):
        raise ValueError("Некорректный feedback_id.")
    try:
        uuid.UUID(normalized)
    except (AttributeError, TypeError, ValueError):
        raise ValueError("feedback_id должен быть корректным UUID.") from None
    return normalized


def _utc_timestamp(value=None):
    if value is None:
        moment = datetime.now(timezone.utc)
    elif isinstance(value, datetime):
        moment = value
    else:
        raise ValueError("Время должно быть объектом datetime.")

    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(timezone.utc).isoformat(timespec="microseconds")


def _validate_choice(value, allowed, field_name):
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{field_name} должен быть строкой.")
    normalized = value.strip().lower()
    if normalized not in allowed:
        raise ValueError(f"Недопустимое значение {field_name}.")
    return normalized


class RecommendationFeedbackStore:
    """Save explicit recommendation feedback in the app's local SQLite DB."""

    def __init__(self, database_path=None, max_records=MAX_FEEDBACK_RECORDS):
        self.database_path = Path(database_path or get_database_path())
        try:
            requested_limit = int(max_records)
        except (TypeError, ValueError, OverflowError):
            requested_limit = MAX_FEEDBACK_RECORDS
        self.max_records = min(50000, max(10, requested_limit))

    def _connect(self):
        self.database_path.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(self.database_path, timeout=3.0)
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA busy_timeout = 3000")
        return connection

    @contextmanager
    def _managed_connection(self):
        """Commit/rollback the transaction and always release the file handle."""
        connection = self._connect()
        try:
            with connection:
                yield connection
        finally:
            connection.close()

    @staticmethod
    def _ensure_schema(connection):
        connection.execute("""
            CREATE TABLE IF NOT EXISTS stage4_recommendation_feedback (
                feedback_id TEXT PRIMARY KEY,
                recommendation_id TEXT NOT NULL,
                issue_id TEXT NOT NULL,
                helpfulness TEXT CHECK (
                    helpfulness IS NULL
                    OR helpfulness IN ('helpful', 'not_helpful', 'unsure')
                ),
                outcome TEXT CHECK (
                    outcome IS NULL
                    OR outcome IN ('improved', 'unchanged', 'worsened', 'not_checked')
                ),
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_stage4_feedback_issue_created
            ON stage4_recommendation_feedback (issue_id, created_at)
        """)
        connection.execute("""
            CREATE INDEX IF NOT EXISTS idx_stage4_feedback_recommendation_created
            ON stage4_recommendation_feedback (recommendation_id, created_at)
        """)

    def initialize(self):
        """Create the feedback table without changing existing history tables."""
        with self._managed_connection() as connection:
            self._ensure_schema(connection)

    def record_feedback(
        self,
        recommendation_id,
        issue_id,
        feedback_id=None,
        helpfulness=None,
        outcome=None,
        now=None,
    ):
        """Create or update one feedback record for a displayed recommendation.

        The caller supplies one stable feedback_id for one recommendation
        appearance. Helpfulness and outcome may be submitted separately.
        """
        recommendation_id = _validate_identifier(
            recommendation_id, "recommendation_id"
        )
        issue_id = _validate_identifier(issue_id, "issue_id")
        if feedback_id is None:
            feedback_id = str(uuid.uuid4())
        else:
            feedback_id = _validate_feedback_id(feedback_id)

        helpfulness = _validate_choice(
            helpfulness, HELPFULNESS_VALUES, "helpfulness"
        )
        outcome = _validate_choice(outcome, OUTCOME_VALUES, "outcome")
        if helpfulness is None and outcome is None:
            raise ValueError("Нужно указать оценку полезности или результат.")

        timestamp = _utc_timestamp(now)
        with self._managed_connection() as connection:
            self._ensure_schema(connection)
            existing = connection.execute(
                """
                SELECT recommendation_id, issue_id, created_at
                FROM stage4_recommendation_feedback
                WHERE feedback_id = ?
                """,
                (feedback_id,),
            ).fetchone()

            if existing is not None:
                if (
                    existing["recommendation_id"] != recommendation_id
                    or existing["issue_id"] != issue_id
                ):
                    raise ValueError(
                        "feedback_id уже связан с другой рекомендацией."
                    )
                connection.execute(
                    """
                    UPDATE stage4_recommendation_feedback
                    SET helpfulness = COALESCE(?, helpfulness),
                        outcome = COALESCE(?, outcome),
                        updated_at = ?
                    WHERE feedback_id = ?
                    """,
                    (helpfulness, outcome, timestamp, feedback_id),
                )
            else:
                connection.execute(
                    """
                    INSERT INTO stage4_recommendation_feedback (
                        feedback_id, recommendation_id, issue_id,
                        helpfulness, outcome, created_at, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        feedback_id,
                        recommendation_id,
                        issue_id,
                        helpfulness,
                        outcome,
                        timestamp,
                        timestamp,
                    ),
                )

            connection.execute(
                """
                DELETE FROM stage4_recommendation_feedback
                WHERE feedback_id NOT IN (
                    SELECT feedback_id
                    FROM stage4_recommendation_feedback
                    ORDER BY created_at DESC, feedback_id DESC
                    LIMIT ?
                )
                """,
                (self.max_records,),
            )
            row = connection.execute(
                """
                SELECT *
                FROM stage4_recommendation_feedback
                WHERE feedback_id = ?
                """,
                (feedback_id,),
            ).fetchone()

        return dict(row)

    def get_feedback(self, feedback_id):
        """Return one saved record, or None when it does not exist."""
        feedback_id = _validate_feedback_id(feedback_id)
        with self._managed_connection() as connection:
            self._ensure_schema(connection)
            row = connection.execute(
                """
                SELECT *
                FROM stage4_recommendation_feedback
                WHERE feedback_id = ?
                """,
                (feedback_id,),
            ).fetchone()
        return dict(row) if row is not None else None

    def get_feedback_summary(self, days=90, issue_id=None, now=None):
        """Return local aggregate counts; this summary never changes ranking."""
        if isinstance(days, bool):
            raise ValueError("Период должен быть целым числом дней.")
        try:
            period_days = int(days)
        except (TypeError, ValueError, OverflowError):
            raise ValueError("Период должен быть целым числом дней.")
        if period_days != days:
            raise ValueError("Период должен быть целым числом дней.")
        if period_days < 1 or period_days > 3650:
            raise ValueError("Период должен быть от 1 до 3650 дней.")

        normalized_issue = (
            _validate_identifier(issue_id, "issue_id")
            if issue_id is not None
            else None
        )
        current = datetime.fromisoformat(_utc_timestamp(now))
        since = (current - timedelta(days=period_days)).isoformat(
            timespec="microseconds"
        )

        query = """
            SELECT recommendation_id, issue_id, helpfulness, outcome
            FROM stage4_recommendation_feedback
            WHERE created_at >= ? AND created_at <= ?
        """
        parameters = [since, current.isoformat(timespec="microseconds")]
        if normalized_issue is not None:
            query += " AND issue_id = ?"
            parameters.append(normalized_issue)

        with self._managed_connection() as connection:
            self._ensure_schema(connection)
            rows = connection.execute(query, parameters).fetchall()

        helpfulness_counts = {
            "helpful": 0,
            "not_helpful": 0,
            "unsure": 0,
            "unanswered": 0,
        }
        outcome_counts = {
            "improved": 0,
            "unchanged": 0,
            "worsened": 0,
            "not_checked": 0,
            "unanswered": 0,
        }
        breakdown = {}

        for row in rows:
            helpfulness = row["helpfulness"]
            outcome = row["outcome"]
            helpfulness_counts[helpfulness or "unanswered"] += 1
            outcome_counts[outcome or "unanswered"] += 1

            key = (row["issue_id"], row["recommendation_id"])
            item = breakdown.setdefault(
                key,
                {
                    "issue_id": row["issue_id"],
                    "recommendation_id": row["recommendation_id"],
                    "responses": 0,
                    "helpfulness": {name: 0 for name in helpfulness_counts},
                    "outcomes": {name: 0 for name in outcome_counts},
                },
            )
            item["responses"] += 1
            item["helpfulness"][helpfulness or "unanswered"] += 1
            item["outcomes"][outcome or "unanswered"] += 1

        ordered_breakdown = sorted(
            breakdown.values(),
            key=lambda item: (
                item["issue_id"],
                item["recommendation_id"],
            ),
        )
        return {
            "period_days": period_days,
            "total_responses": len(rows),
            "helpfulness": helpfulness_counts,
            "outcomes": outcome_counts,
            "by_recommendation": ordered_breakdown,
            "ranking_changed": False,
        }
