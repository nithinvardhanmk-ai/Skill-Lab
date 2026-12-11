"""Pydantic schema: every triage result is validated before it is stored or returned."""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

Category = Literal["Billing", "Bug report", "Account", "Order issue", "Feature request", "Other"]
Priority = Literal["P1", "P2", "P3", "P4"]
Sentiment = Literal["Angry", "Frustrated", "Neutral", "Positive"]
Team = Literal[
    "Payments team",
    "Engineering",
    "Account support",
    "Security team",
    "Fulfilment team",
    "Product team",
    "General support",
]

MAX_CHARS = 2000


class TicketIn(BaseModel):
    """One ticket pasted by an agent."""

    id: Optional[str] = Field(default=None, max_length=64)
    subject: str = Field(default="", max_length=200)
    text: str = Field(min_length=1, max_length=MAX_CHARS)

    @field_validator("text", "subject")
    @classmethod
    def _strip(cls, v: str) -> str:
        return v.strip()

    @field_validator("text")
    @classmethod
    def _not_blank(cls, v: str) -> str:
        if not v:
            raise ValueError("Ticket text is empty")
        return v


class CsvIn(BaseModel):
    csv: str = Field(min_length=1, max_length=5_000_000)


class TriageResult(BaseModel):
    category: Category
    priority: Priority
    sentiment: Sentiment
    team: Team
    reply: str = Field(min_length=10, max_length=1500)
    confidence: float = Field(ge=0.0, le=1.0)
    signals: list[str] = Field(default_factory=list, max_length=8)


class StoredTicket(TriageResult):
    row_id: int
    ticket_ref: str
    subject: str
    body: str
    created_at: str
