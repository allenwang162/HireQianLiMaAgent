"""Typed contracts for the local owner interface."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

ShortText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=160)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
OptionalText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Profile(Input):
    target_roles: list[ShortText] = Field(default_factory=list, max_length=20)
    industries: list[ShortText] = Field(default_factory=list, max_length=20)
    companies: list[ShortText] = Field(default_factory=list, max_length=20)
    locations: list[ShortText] = Field(default_factory=list, max_length=20)
    work_arrangements: list[Literal["remote", "hybrid", "on-site"]] = Field(default_factory=list, max_length=3)
    compensation: OptionalText = ""
    seniority: OptionalText = ""
    exclusions: list[ShortText] = Field(default_factory=list, max_length=20)


class FactInput(Input):
    category: Literal["experience", "skill", "certification", "accomplishment", "education", "other"] = "other"
    text: Text


class AnswerInput(Input):
    question: ShortText
    answer: Text
    applicability: OptionalText = ""


class ReviewInput(Input):
    expected_revision: int = Field(ge=1)
    decision: Literal["approved", "rejected"]
    correction: Text | None = None


class ChatInput(Input):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class ChatResult(BaseModel):
    reply: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=6000)]
    mode: Literal["offline", "openai"]
