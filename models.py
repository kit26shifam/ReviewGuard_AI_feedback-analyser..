"""Domain models and validation constants for ReviewGuard AI."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


ALLOWED_SENTIMENTS = {"positive", "neutral", "negative"}
ALLOWED_FLAG_STATUSES = {"open", "reviewed", "dismissed", "escalated"}
ALLOWED_CONFIDENCE = {"low", "medium", "high"}

REQUIRED_IMPORT_COLUMNS = ("review_text", "rating", "date")
OPTIONAL_IMPORT_COLUMNS = ("source", "product_brand", "reviewer_id")
SUPPORTED_IMPORT_COLUMNS = REQUIRED_IMPORT_COLUMNS + OPTIONAL_IMPORT_COLUMNS


@dataclass
class User:
    id: str
    full_name: str
    email: str
    company: str
    role: str
    created_at: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "full_name": self.full_name,
            "email": self.email,
            "company": self.company,
            "role": self.role,
            "created_at": self.created_at,
        }


@dataclass
class Project:
    id: str
    name: str
    brand_name: str
    category: str
    competitors: list[str]
    share_token: str
    created_at: str
    updated_at: str
    user_id: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "user_id": self.user_id,
            "name": self.name,
            "brand_name": self.brand_name,
            "category": self.category,
            "competitors": list(self.competitors),
            "share_token": self.share_token,
            "created_at": self.created_at,
            "updated_at": self.updated_at,
        }


@dataclass
class RawReviewInput:
    review_text: str
    rating: float
    review_date: str
    source: str = "Direct Import"
    product_brand: str = ""
    reviewer_id: str | None = None


@dataclass
class ReviewRecord:
    id: str
    project_id: str
    review_text: str
    rating: float
    review_date: str
    source: str
    product_brand: str
    reviewer_id: str | None
    sentiment: str = "neutral"
    sentiment_score: float = 0.0
    topics: list[str] = field(default_factory=list)
    feedback_type: str = "mixed"
    is_sample: bool = False
    created_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "review_text": self.review_text,
            "rating": self.rating,
            "date": self.review_date,
            "source": self.source,
            "product_brand": self.product_brand,
            "reviewer_id": self.reviewer_id,
            "sentiment": self.sentiment,
            "sentiment_score": self.sentiment_score,
            "topics": list(self.topics),
            "feedback_type": self.feedback_type,
            "is_sample": self.is_sample,
            "created_at": self.created_at,
        }


@dataclass
class SuspicionFlag:
    id: str
    project_id: str
    review_id: str
    confidence: str
    risk_score: int
    signals: list[dict[str, Any]]
    status: str = "open"
    triage_note: str = ""
    updated_at: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "project_id": self.project_id,
            "review_id": self.review_id,
            "confidence": self.confidence,
            "risk_score": self.risk_score,
            "signals": list(self.signals),
            "status": self.status,
            "triage_note": self.triage_note,
            "updated_at": self.updated_at,
        }
