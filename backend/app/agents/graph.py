"""LangGraph Multi-Agent (O/P -> I/P) Engine with Privacy Gateway, Groq, HF RAG, and Gated Verdict."""

import json
import logging
import math
import re
import time
from typing import Any, Optional

from langgraph.graph import END, START, StateGraph

from app.agents.state import AssociateState
from app.core.config import get_settings
from app.core.privacy_gateway import sanitize_for_llm
from app.sandbox.runner import run_in_sandbox

logger = logging.getLogger("skillora.agents")

_hf_embedder: Any = None
_hf_attempted: bool = False


def _cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    dot = sum(a * b for a, b in zip(vec_a, vec_b))
    norm_a = math.sqrt(sum(a * a for a in vec_a)) or 1.0
    norm_b = math.sqrt(sum(b * b for b in vec_b)) or 1.0
    return dot / (norm_a * norm_b)


def _get_hf_embedder() -> Any:
    """Lazy-load local HuggingFaceEmbeddings(sentence-transformers/all-MiniLM-L6-v2) on-prem."""
    global _hf_embedder, _hf_attempted
    if _hf_attempted:
        return _hf_embedder
    _hf_attempted = True
    try:
        from langchain_huggingface import HuggingFaceEmbeddings  # type: ignore

        _hf_embedder = HuggingFaceEmbeddings(
            model_name="sentence-transformers/all-MiniLM-L6-v2",
            model_kwargs={"device": "cpu"},
            encode_kwargs={"normalize_embeddings": True},
        )
        logger.info("Loaded on-prem HuggingFaceEmbeddings (sentence-transformers/all-MiniLM-L6-v2).")
    except Exception as exc:
        logger.warning("HuggingFaceEmbeddings unavailable (%s); using lexical cosine fallback.", exc)
        _hf_embedder = None
    return _hf_embedder


def _split_guideline_chunks(guidelines_text: str) -> list[str]:
    """Split on-premise client guidelines into concise semantic chunks."""
    raw_chunks = re.split(r"(?<=[.;])\s+|\n+", guidelines_text.strip())
    chunks = [c.strip() for c in raw_chunks if len(c.strip()) > 12]
    return chunks or [guidelines_text.strip() or "Enforce defensive validation and boundary checks."]


def _rank_guideline_chunks(query: str, chunks: list[str], top_k: int = 2) -> tuple[list[str], str]:
    """Rank guideline chunks locally using HF embeddings or lexical cosine similarity."""
    embedder = _get_hf_embedder()
    if embedder is not None:
        try:
            q_vec = embedder.embed_query(query)
            c_vecs = embedder.embed_documents(chunks)
            scored = [(_cosine_similarity(q_vec, c_vec), chunk) for c_vec, chunk in zip(c_vecs, chunks)]
            scored.sort(key=lambda pair: pair[0], reverse=True)
            return [chunk for _, chunk in scored[:top_k]], "huggingface:sentence-transformers/all-MiniLM-L6-v2"
        except Exception as exc:
            logger.warning("HF embedding similarity failed (%s); using lexical cosine fallback.", exc)

    q_tokens = set(re.findall(r"[a-z0-9_]+", query.lower()))

    def _lex_sim(text: str) -> float:
        t_tokens = set(re.findall(r"[a-z0-9_]+", text.lower()))
        if not q_tokens or not t_tokens:
            return 0.0
        return len(q_tokens & t_tokens) / math.sqrt(len(q_tokens) * len(t_tokens))

    scored = [(_lex_sim(chunk), chunk) for chunk in chunks]
    scored.sort(key=lambda pair: pair[0], reverse=True)
    return [chunk for _, chunk in scored[:top_k]], "local-lexical-cosine-fallback"


def _extract_diff_hunks(git_diff: str) -> list[tuple[int, str]]:
    """Extract added/modified code lines and line numbers from a unified diff."""
    lines_out: list[tuple[int, str]] = []
    cur_line = 1
    for line in git_diff.splitlines():
        if line.startswith("@@"):
            m = re.search(r"\+(\d+)", line)
            if m:
                cur_line = int(m.group(1))
            continue
        if line.startswith("+++") or line.startswith("---"):
            continue
        if line.startswith("+"):
            stripped = line[1:].strip()
            if stripped and not stripped.startswith("#"):
                lines_out.append((cur_line, stripped))
            cur_line += 1
        elif not line.startswith("-"):
            cur_line += 1
    return lines_out


def _deterministic_interrogation(
    git_diff: str,
    filename: str,
    ticket_key: str,
    answers: Optional[list[str]],
    tests_passed: bool,
) -> tuple[list[str], float, str, str]:
    """Deterministic diff interrogation + grading fallback when GROQ_API_KEY is absent or rate-limited."""
    hunks = _extract_diff_hunks(git_diff)
    if len(hunks) >= 2:
        l1, c1 = hunks[0]
        l2, c2 = hunks[min(len(hunks) - 1, max(1, len(hunks) // 2))]
        questions = [
            (
                f"In `{filename}` line {l1} (`{c1[:72]}`), why is this check placed here and how does it prevent "
                f"the production regression in {ticket_key}?"
            ),
            (
                f"At `{filename}` line {l2} (`{c2[:72]}`), what failure mode or conflict exception occurs if "
                "a caller replays or mutates an edge-case payload?"
            ),
        ]
    elif len(hunks) == 1:
        l1, c1 = hunks[0]
        questions = [
            f"Explain how your edit at `{filename}` line {l1} (`{c1[:72]}`) resolves {ticket_key}.",
            f"What boundary condition in `{filename}` remains critical to guard against malformed caller input?",
        ]
    else:
        questions = [
            f"No changes were detected in `{filename}`. Which lines in the starter code cause {ticket_key}?",
            "Describe the exact state guard or validation check required before mutating persistent state.",
        ]

    if not answers or not any(a.strip() for a in answers):
        return questions, 0.0, "No interrogation answers submitted yet.", "deterministic-diff-analyzer"

    combined = " ".join(a.strip() for a in answers if a.strip()).lower()
    if len(combined) < 20:
        return questions, 25.0, "Responses were too brief to confirm line-level authorship.", "deterministic-diff-analyzer"

    domain_terms = {
        "idempot", "fingerprint", "hash", "cache", "cached", "receipt", "conflict", "retry", "duplicate",
        "ledger", "exp", "expiry", "leeway", "scope", "scopes", "alg", "algorithm", "window", "cutoff",
        "evict", "boundary", "raise", "exception", "valueerror", "paymentconflicterror", "authorizationerror",
        "store", "timestamp", "seconds", "milliseconds", "limit", "state",
    }
    matched = sum(1 for term in domain_terms if term in combined)
    length_pts = min(35.0, len(combined) / 4.0)
    domain_pts = min(50.0, matched * 10.0)
    diff_pts = 15.0 if hunks else 5.0
    score = round(min(100.0, max(35.0, length_pts + domain_pts + diff_pts)), 1)
    if not tests_passed and score > 75.0:
        score = 75.0

    rationale = f"Matched {matched} domain/diff concepts across {len(answers)} response(s)."
    return questions, score, rationale, "deterministic-diff-analyzer"


def _invoke_groq_json(prompt: str) -> Optional[dict[str, Any]]:
    """Invoke Groq llama-3.3-70b-versatile if GROQ_API_KEY is configured, returning parsed JSON or None."""
    settings = get_settings()
    if not settings.GROQ_API_KEY.strip():
        return None
    try:
        from langchain_groq import ChatGroq  # type: ignore

        llm = ChatGroq(
            api_key=settings.GROQ_API_KEY,
            model="llama-3.3-70b-versatile",
            temperature=0.1,
        )
        response = llm.invoke(prompt)
        raw = str(response.content).strip()
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        return json.loads(match.group(0) if match else raw)
    except Exception as exc:
        logger.warning("Groq invocation failed or rate-limited (%s); using deterministic fallback.", exc)
        return None


# ---------------------------------------------------------------------------
# LangGraph Nodes (Explicit O/P -> I/P Chaining)
# ---------------------------------------------------------------------------
def sandbox_eval_node(state: AssociateState) -> AssociateState:
    """Node 1: SandboxEvalAgent — executes submitted_code in sandbox and produces git_diff + test_logs."""
    t0 = time.perf_counter()
    settings = get_settings()

    res = run_in_sandbox(
        filename=state["filename"],
        starter_code=state["starter_code"],
        submitted_code=state["submitted_code"],
        hidden_tests=state["hidden_tests"],
        docker_image=state.get("docker_image", "python:3.11-slim"),
        timeout_sec=settings.SANDBOX_TIMEOUT_SECONDS,
    )
    elapsed_ms = max(1, int((time.perf_counter() - t0) * 1000))

    trace = list(state.get("agent_trace") or [])
    trace.append(
        {
            "step": 1,
            "agent": "SandboxEvalAgent",
            "input_from_prev": {
                "ticket_key": state.get("ticket_key"),
                "filename": state["filename"],
                "submitted_code_chars": len(state["submitted_code"]),
            },
            "output_passed_to_next": {
                "tests_passed": res["tests_passed"],
                "exit_code": res["exit_code"],
                "sandbox_mode": res["sandbox_mode"],
                "git_diff_lines": len(res["git_diff"].splitlines()),
                "test_logs_preview": res["test_logs"][:220],
            },
            "duration_ms": elapsed_ms,
        }
    )

    return {
        "tests_passed": res["tests_passed"],
        "test_logs": res["test_logs"],
        "git_diff": res["git_diff"],
        "agent_trace": trace,
    }


def groq_diff_interrogator_node(state: AssociateState) -> AssociateState:
    """Node 2: GroqDiffInterrogatorAgent — sanitizes git_diff, generates 2 line-specific Qs, grades answers."""
    t0 = time.perf_counter()
    raw_diff = state.get("git_diff", "")
    sanitized_diff, diff_redactions = sanitize_for_llm(raw_diff)

    answers = state.get("associate_answers")
    sanitized_answers: Optional[list[str]] = None
    ans_redactions: list[str] = []
    if answers:
        sanitized_answers = []
        for ans in answers:
            clean_ans, r_types = sanitize_for_llm(ans)
            sanitized_answers.append(clean_ans)
            for rt in r_types:
                if rt not in ans_redactions:
                    ans_redactions.append(rt)

    all_redactions = list(state.get("redactions_applied") or [])
    for rt in diff_redactions + ans_redactions:
        if rt not in all_redactions:
            all_redactions.append(rt)

    prompt = (
        "You are a Principal Engineer auditing an engineer's patch for AI copy-pasting.\n"
        f"Ticket: {state.get('ticket_key')} | File: {state['filename']}\n"
        f"Sanitized Git Diff:\n{sanitized_diff[:3500]}\n\n"
        f"Associate Answers: {json.dumps(sanitized_answers or [])}\n\n"
        "Return STRICT JSON with keys:\n"
        '  "questions": ["<line-specific question 1>", "<line-specific question 2>"],\n'
        '  "comprehension_score": <float 0-100; 0 if Associate Answers is empty>,\n'
        '  "rationale": "<concise 1-sentence grading rationale>"\n'
    )
    groq_data = _invoke_groq_json(prompt)

    if groq_data and isinstance(groq_data.get("questions"), list) and len(groq_data["questions"]) >= 2:
        questions = [str(groq_data["questions"][0]), str(groq_data["questions"][1])]
        if sanitized_answers and any(a.strip() for a in sanitized_answers):
            comp_score = float(max(0.0, min(100.0, float(groq_data.get("comprehension_score", 65.0)))))
            rationale = str(groq_data.get("rationale") or "Graded via Groq llama-3.3-70b-versatile.")
        else:
            comp_score = 0.0
            rationale = "Questions generated; awaiting associate answers."
        engine_used = "groq:llama-3.3-70b-versatile"
    else:
        questions, comp_score, rationale, engine_used = _deterministic_interrogation(
            git_diff=sanitized_diff,
            filename=state["filename"],
            ticket_key=state.get("ticket_key", ""),
            answers=sanitized_answers,
            tests_passed=bool(state.get("tests_passed", False)),
        )

    elapsed_ms = max(1, int((time.perf_counter() - t0) * 1000))
    trace = list(state.get("agent_trace") or [])
    trace.append(
        {
            "step": 2,
            "agent": "GroqDiffInterrogatorAgent",
            "input_from_prev": {
                "source": "SandboxEvalAgent.git_diff",
                "git_diff_preview": sanitized_diff[:240],
                "privacy_gateway_redactions": diff_redactions + ans_redactions,
                "answers_provided": len(sanitized_answers or []),
            },
            "output_passed_to_next": {
                "engine": engine_used,
                "questions": questions,
                "comprehension_score": comp_score,
                "rationale": rationale,
            },
            "duration_ms": elapsed_ms,
        }
    )

    return {
        "interrogator_questions": questions,
        "comprehension_score": comp_score,
        "comprehension_rationale": rationale,
        "redactions_applied": all_redactions,
        "agent_trace": trace,
    }


def quick_learn_node(state: AssociateState) -> AssociateState:
    """Node 3: QuickLearnAgent — On-prem HF RAG over guidelines + 3-bullet micro-lesson when needed."""
    t0 = time.perf_counter()
    tests_passed = bool(state.get("tests_passed", False))
    comp_score = float(state.get("comprehension_score", 0.0))
    triggered = (not tests_passed) or (comp_score < 60.0)

    micro_lesson_md: Optional[str] = None
    rag_backend = "skipped"
    matched_chunks: list[str] = []

    all_redactions = list(state.get("redactions_applied") or [])

    if triggered:
        raw_logs = state.get("test_logs", "")
        sanitized_logs, log_redactions = sanitize_for_llm(raw_logs)
        for rt in log_redactions:
            if rt not in all_redactions:
                all_redactions.append(rt)

        skills = state.get("target_skills") or []
        chunks = _split_guideline_chunks(state.get("guidelines_text", ""))
        rag_query = f"{' '.join(skills)} {sanitized_logs[:400]}"
        matched_chunks, rag_backend = _rank_guideline_chunks(rag_query, chunks, top_k=2)

        prompt = (
            "Generate a concise 3-bullet engineering micro-lesson (Root Cause, Mental Model, Pattern to Remember) "
            "without revealing the exact test solution.\n"
            f"Target Skills: {skills}\n"
            f"On-Prem Guideline Context: {matched_chunks}\n"
            f"Sanitized Failure Logs: {sanitized_logs[:1200]}\n"
            'Return STRICT JSON: {"root_cause": "...", "mental_model": "...", "pattern": "..."}'
        )
        groq_lesson = _invoke_groq_json(prompt)
        if groq_lesson and all(k in groq_lesson for k in ("root_cause", "mental_model", "pattern")):
            micro_lesson_md = (
                f"- **Root Cause:** {groq_lesson['root_cause']}\n"
                f"- **Mental Model:** {groq_lesson['mental_model']}\n"
                f"- **Pattern to Remember:** {groq_lesson['pattern']}"
            )
        else:
            failure_hint = next(
                (
                    ln.strip()
                    for ln in sanitized_logs.splitlines()
                    if any(tok in ln for tok in ("AssertionError", "FAILED", "Error", "assert"))
                ),
                "Sandbox assertion or edge-case check failed.",
            )
            guideline_hint = matched_chunks[0] if matched_chunks else "Validate boundaries before state changes."
            skill_label = skills[0] if skills else "Defensive Engineering"
            micro_lesson_md = (
                f"- **Root Cause:** Evaluation detected a failure around `{failure_hint[:110]}` "
                f"or insufficient explanation of the patch rationale.\n"
                f"- **Mental Model:** For `{skill_label}`, verify preconditions, key/token/window invariants, "
                "and conflict paths before mutating domain state.\n"
                f"- **Pattern to Remember:** {guideline_hint}"
            )

    elapsed_ms = max(1, int((time.perf_counter() - t0) * 1000))
    trace = list(state.get("agent_trace") or [])
    trace.append(
        {
            "step": 3,
            "agent": "QuickLearnAgent",
            "input_from_prev": {
                "tests_passed": tests_passed,
                "comprehension_score": comp_score,
                "target_skills": state.get("target_skills") or [],
                "rag_backend": rag_backend,
                "on_prem_guideline_chunks_matched": len(matched_chunks),
            },
            "output_passed_to_next": {
                "triggered": triggered,
                "micro_lesson_generated": micro_lesson_md is not None,
                "micro_lesson_preview": (micro_lesson_md or "")[:180],
            },
            "duration_ms": elapsed_ms,
        }
    )

    return {
        "micro_lesson_md": micro_lesson_md,
        "redactions_applied": all_redactions,
        "agent_trace": trace,
    }


def gated_verdict_node(state: AssociateState) -> AssociateState:
    """Node 4: GatedVerdictAgent — Deterministic scoring minus negative_marks & gated verdict."""
    t0 = time.perf_counter()
    tests_passed = bool(state.get("tests_passed", False))
    comp_score = float(state.get("comprehension_score", 0.0))
    negative_marks = float(state.get("negative_marks", 0.0))
    target_skills = list(state.get("target_skills") or [])

    code_points = 60.0 if tests_passed else 0.0
    interview_points = round(comp_score * 0.4, 1)
    raw_score = round(code_points + interview_points, 1)
    final_score = max(0.0, round(raw_score - negative_marks, 1))

    if (not tests_passed) or final_score < 60.0:
        verdict = "DEPLOY_WITH_TRAINING"
        blocking_gaps = target_skills
    elif negative_marks >= 15.0:
        verdict = "ESCALATE_TO_TRAINER"
        blocking_gaps = ["Assessment Integrity Review"]
    else:
        verdict = "DEPLOY"
        blocking_gaps = []

    elapsed_ms = max(1, int((time.perf_counter() - t0) * 1000))
    trace = list(state.get("agent_trace") or [])
    trace.append(
        {
            "step": 4,
            "agent": "GatedVerdictAgent",
            "input_from_prev": {
                "tests_passed": tests_passed,
                "comprehension_score": comp_score,
                "negative_marks": negative_marks,
                "code_points": code_points,
                "interview_points": interview_points,
            },
            "output_passed_to_next": {
                "raw_score": raw_score,
                "final_score": final_score,
                "verdict": verdict,
                "blocking_gaps": blocking_gaps,
            },
            "duration_ms": elapsed_ms,
        }
    )

    return {
        "raw_score": raw_score,
        "final_score": final_score,
        "verdict": verdict,
        "blocking_gaps": blocking_gaps,
        "agent_trace": trace,
    }


def _build_question_graph():
    graph = StateGraph(AssociateState)
    graph.add_node("SandboxEvalAgent", sandbox_eval_node)
    graph.add_node("GroqDiffInterrogatorAgent", groq_diff_interrogator_node)
    graph.add_edge(START, "SandboxEvalAgent")
    graph.add_edge("SandboxEvalAgent", "GroqDiffInterrogatorAgent")
    graph.add_edge("GroqDiffInterrogatorAgent", END)
    return graph.compile()


def _build_full_eval_graph():
    graph = StateGraph(AssociateState)
    graph.add_node("SandboxEvalAgent", sandbox_eval_node)
    graph.add_node("GroqDiffInterrogatorAgent", groq_diff_interrogator_node)
    graph.add_node("QuickLearnAgent", quick_learn_node)
    graph.add_node("GatedVerdictAgent", gated_verdict_node)
    graph.add_edge(START, "SandboxEvalAgent")
    graph.add_edge("SandboxEvalAgent", "GroqDiffInterrogatorAgent")
    graph.add_edge("GroqDiffInterrogatorAgent", "QuickLearnAgent")
    graph.add_edge("QuickLearnAgent", "GatedVerdictAgent")
    graph.add_edge("GatedVerdictAgent", END)
    return graph.compile()


QUESTION_GEN_GRAPH = _build_question_graph()
EVALUATION_GRAPH = _build_full_eval_graph()


def run_question_generation_graph(initial_state: AssociateState) -> AssociateState:
    """Execute Node 1 -> Node 2 for diff-anchored interrogation question generation."""
    return QUESTION_GEN_GRAPH.invoke(initial_state)


def run_full_evaluation_graph(initial_state: AssociateState) -> AssociateState:
    """Execute the complete 4-node LangGraph evaluation pipeline."""
    return EVALUATION_GRAPH.invoke(initial_state)
