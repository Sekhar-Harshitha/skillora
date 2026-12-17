"""Shared LangGraph state contract for Skillora 2.0 multi-agent evaluation."""

from typing import Any, Optional, TypedDict


class AssociateState(TypedDict, total=False):
    # Inputs
    attempt_id: int
    account_name: str
    ticket_key: str
    target_skills: list[str]
    guidelines_text: str
    filename: str
    starter_code: str
    submitted_code: str
    hidden_tests: str
    docker_image: str
    associate_answers: Optional[list[str]]
    negative_marks: float

    # Chained Outputs
    tests_passed: bool
    test_logs: str
    git_diff: str
    interrogator_questions: list[str]
    comprehension_score: float
    comprehension_rationale: str
    micro_lesson_md: Optional[str]
    raw_score: float
    final_score: float
    verdict: str
    blocking_gaps: list[str]
    redactions_applied: list[str]
    agent_trace: list[dict[str, Any]]
