import React, { useCallback, useEffect, useRef, useState } from "react";
import Editor, { type OnMount } from "@monaco-editor/react";
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  FileCode2,
  Lock,
  MessageSquareCode,
  Play,
  RotateCcw,
  Send,
  ShieldAlert,
  Sparkles,
  Wrench,
} from "lucide-react";
import { apiV1 } from "../lib/api";
import type {
  AccountOut,
  AssociateOut,
  BlueprintOut,
  EvaluateAttemptResponse,
  GenerateQuestionsResponse,
  UserRole,
} from "../types";
import { AgentTracePanel } from "./AgentTracePanel";

interface AssociateViewProps {
  role: UserRole;
  isActive: boolean;
  account: AccountOut | null;
  activeAssociate: AssociateOut | null;
  onWebhookActivity: () => void;
  onOpenEncryptionProof: () => void;
}

export const AssociateView: React.FC<AssociateViewProps> = ({
  role,
  isActive,
  account,
  activeAssociate,
  onWebhookActivity,
  onOpenEncryptionProof,
}) => {
  const [selectedBlueprint, setSelectedBlueprint] = useState<BlueprintOut | null>(null);
  const [attemptId, setAttemptId] = useState<number | null>(null);
  const [code, setCode] = useState<string>("");
  const [guidelines, setGuidelines] = useState<string>("");

  const [negativeMarks, setNegativeMarks] = useState<number>(0);
  const [cheatEvents, setCheatEvents] = useState<
    { event_type: string; penalty: number; timestamp: string }[]
  >([]);

  const [questionsData, setQuestionsData] = useState<GenerateQuestionsResponse | null>(null);
  const [answers, setAnswers] = useState<string[]>(["", ""]);
  const [evalData, setEvalData] = useState<EvaluateAttemptResponse | null>(null);

  const [busyAction, setBusyAction] = useState<"questions" | "evaluate" | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const suppressPasteRef = useRef<boolean>(false);
  const lastFocusAlertRef = useRef<number>(0);
  const lastPasteAlertRef = useRef<number>(0);

  // Initialize first blueprint when account loads
  useEffect(() => {
    if (!account || account.blueprints.length === 0) return;
    if (!selectedBlueprint) {
      const first = account.blueprints[0];
      setSelectedBlueprint(first);
      setCode(first.cartridges[0]?.starter_code || "");
      setGuidelines(account.guidelines || "");
    }
  }, [account, selectedBlueprint]);

  const startAttemptForBlueprint = useCallback(
    async (bp: BlueprintOut): Promise<number> => {
      const cartridge = bp.cartridges[0];
      if (!cartridge || !activeAssociate) {
        throw new Error("Active associate or stack cartridge unavailable.");
      }
      const res = await apiV1.startAttempt(role, {
        associate_id: activeAssociate.id,
        cartridge_id: cartridge.id,
      });
      setAttemptId(res.attempt_id);
      setGuidelines(res.guidelines);
      setNegativeMarks(0);
      setCheatEvents([]);
      return res.attempt_id;
    },
    [activeAssociate, role]
  );

  // Auto-start an attempt when blueprint + associate are ready
  useEffect(() => {
    if (!selectedBlueprint || !activeAssociate || attemptId !== null) return;
    startAttemptForBlueprint(selectedBlueprint).catch((err) =>
      setErrorMsg(err instanceof Error ? err.message : "Failed to initialize attempt")
    );
  }, [selectedBlueprint, activeAssociate, attemptId, startAttemptForBlueprint]);

  const handleSelectBlueprint = (bp: BlueprintOut) => {
    setSelectedBlueprint(bp);
    setCode(bp.cartridges[0]?.starter_code || "");
    setAttemptId(null);
    setNegativeMarks(0);
    setCheatEvents([]);
    setQuestionsData(null);
    setAnswers(["", ""]);
    setEvalData(null);
    setErrorMsg(null);
  };

  const dispatchCheat = useCallback(
    async (
      eventType: "TAB_SWITCH" | "WINDOW_BLUR" | "LARGE_PASTE",
      metadata: Record<string, unknown>
    ) => {
      if (attemptId === null) return;
      try {
        const res = await apiV1.logCheatEvent(role, attemptId, {
          event_type: eventType,
          metadata,
        });
        setNegativeMarks(res.total_negative_marks);
        setCheatEvents((prev) => [
          {
            event_type: res.event_type,
            penalty: res.penalty_applied,
            timestamp: new Date().toLocaleTimeString(),
          },
          ...prev,
        ]);
        onWebhookActivity();
      } catch {
        // ignore transient errors during focus transitions
      }
    },
    [attemptId, onWebhookActivity, role]
  );

  // Anti-cheating listeners: active ONLY while Associate workspace tab is active
  useEffect(() => {
    if (!isActive || attemptId === null) return;
    const onVisibilityChange = () => {
      if (document.hidden) {
        lastFocusAlertRef.current = Date.now();
        dispatchCheat("TAB_SWITCH", { visibility_state: "hidden" });
      }
    };
    const onWindowBlur = () => {
      const now = Date.now();
      if (!document.hidden && now - lastFocusAlertRef.current > 600) {
        lastFocusAlertRef.current = now;
        dispatchCheat("WINDOW_BLUR", { window_focus: "lost" });
      }
    };

    document.addEventListener("visibilitychange", onVisibilityChange);
    window.addEventListener("blur", onWindowBlur);
    return () => {
      document.removeEventListener("visibilitychange", onVisibilityChange);
      window.removeEventListener("blur", onWindowBlur);
    };
  }, [isActive, attemptId, dispatchCheat]);

  const handleEditorMount: OnMount = (editor) => {
    editor.onDidPaste((e) => {
      if (suppressPasteRef.current) return;
      const model = editor.getModel();
      if (!model) return;
      const pastedText = model.getValueInRange(e.range);
      const now = Date.now();
      if (pastedText.length > 50 && now - lastPasteAlertRef.current > 400) {
        lastPasteAlertRef.current = now;
        dispatchCheat("LARGE_PASTE", {
          pasted_chars: pastedText.length,
          source: "monaco_editor",
        });
      }
    });
  };

  const handleContainerPaste = (e: React.ClipboardEvent<HTMLDivElement>) => {
    if (suppressPasteRef.current) return;
    const text = e.clipboardData?.getData("text") || "";
    const now = Date.now();
    if (text.length > 50 && now - lastPasteAlertRef.current > 400) {
      lastPasteAlertRef.current = now;
      dispatchCheat("LARGE_PASTE", {
        pasted_chars: text.length,
        source: "clipboard_event",
      });
    }
  };

  const handleLoadReferenceFix = () => {
    const fix = selectedBlueprint?.cartridges[0]?.reference_fix;
    if (!fix) return;
    suppressPasteRef.current = true;
    setCode(fix);
    setTimeout(() => {
      suppressPasteRef.current = false;
    }, 300);
  };

  const handleResetStarter = () => {
    const starter = selectedBlueprint?.cartridges[0]?.starter_code;
    if (!starter) return;
    suppressPasteRef.current = true;
    setCode(starter);
    setQuestionsData(null);
    setAnswers(["", ""]);
    setEvalData(null);
    setTimeout(() => {
      suppressPasteRef.current = false;
    }, 300);
  };

  const handleGenerateQuestions = async () => {
    if (!selectedBlueprint) return;
    setBusyAction("questions");
    setErrorMsg(null);
    try {
      const id = attemptId ?? (await startAttemptForBlueprint(selectedBlueprint));
      const res = await apiV1.generateQuestions(role, id, code);
      setQuestionsData(res);
      setAnswers(res.interrogator_questions.map((_, i) => answers[i] || ""));
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Failed to run sandbox interrogation.");
    } finally {
      setBusyAction(null);
    }
  };

  const handleEvaluate = async () => {
    if (!selectedBlueprint) return;
    setBusyAction("evaluate");
    setErrorMsg(null);
    try {
      const id = attemptId ?? (await startAttemptForBlueprint(selectedBlueprint));
      const submittedAnswers = questionsData
        ? answers.slice(0, questionsData.interrogator_questions.length)
        : answers.filter((a) => a.trim().length > 0);
      const res = await apiV1.evaluateAttempt(role, id, {
        submitted_code: code,
        associate_answers: submittedAnswers,
      });
      setEvalData(res);
      setNegativeMarks(res.negative_marks);
      onWebhookActivity();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Evaluation pipeline failed.");
    } finally {
      setBusyAction(null);
    }
  };

  const verdictBadgeClasses = (verdict: string) => {
    if (verdict === "DEPLOY") {
      return "border-[#A7F3D0] bg-[#D1E7DD] text-[#065F46]";
    }
    if (verdict === "DEPLOY_WITH_TRAINING") {
      return "border-[#FDE68A] bg-[#FEF3C7] text-[#92400E]";
    }
    return "border-[#FECDD3] bg-[#FFE4E6] text-[#9F1239]";
  };

  const cartridge = selectedBlueprint?.cartridges[0];

  return (
    <div className="space-y-5">
      {/* Top Scenario & Integrity Strip */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#E2E8F0] bg-white p-4 shadow-sm">
        <div className="flex flex-wrap items-center gap-2">
          <span className="rounded-lg bg-[#E0E7FF] px-3 py-1 text-xs font-bold text-[#3730A3]">
            {account?.name || "Meridian FinTech Core — Account A"}
          </span>

          {account?.blueprints.map((bp) => {
            const active = selectedBlueprint?.id === bp.id;
            return (
              <button
                key={bp.id}
                type="button"
                onClick={() => handleSelectBlueprint(bp)}
                className={`flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-semibold transition ${
                  active
                    ? "border-[#1E293B] bg-[#1E293B] text-white shadow-sm"
                    : "border-[#E2E8F0] bg-[#FAF9F6] text-[#475569] hover:bg-slate-100 hover:text-[#1E293B]"
                }`}
              >
                <span className="font-mono text-[11px]">{bp.ticket_key}</span>
                <span>{bp.title}</span>
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <div
            className={`flex items-center gap-1.5 rounded-xl border px-3 py-1.5 text-xs font-bold ${
              negativeMarks > 0
                ? "border-[#FECDD3] bg-[#FFE4E6] text-[#9F1239]"
                : "border-[#A7F3D0] bg-[#D1E7DD] text-[#065F46]"
            }`}
          >
            {negativeMarks > 0 ? (
              <ShieldAlert className="h-4 w-4" />
            ) : (
              <CheckCircle2 className="h-4 w-4" />
            )}
            <span>
              Integrity Penalty: -{negativeMarks} pts ({cheatEvents.length})
            </span>
          </div>

          <button
            type="button"
            onClick={onOpenEncryptionProof}
            className="flex items-center gap-1.5 rounded-xl border border-[#E2E8F0] bg-[#FAF9F6] px-3 py-1.5 text-xs font-semibold text-[#1E293B] hover:bg-slate-100"
          >
            <Lock className="h-3.5 w-3.5 text-[#475569]" />
            <span>AES-256 Proof</span>
          </button>
        </div>
      </div>

      {errorMsg && (
        <div className="flex items-center gap-2 rounded-xl border border-[#FECDD3] bg-[#FFE4E6] px-4 py-3 text-xs font-semibold text-[#9F1239]">
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {selectedBlueprint && (
        <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
          {/* Left Column: Jira Incident Ticket + Telemetry + Diff Questions */}
          <div className="space-y-4 lg:col-span-5">
            <div className="rounded-2xl border border-[#E2E8F0] bg-white p-5 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <span className="rounded-md bg-[#FFE4E6] px-2 py-0.5 font-mono text-[11px] font-bold text-[#9F1239]">
                    {selectedBlueprint.severity}
                  </span>
                  <span className="font-mono text-xs font-bold text-[#1E293B]">
                    {selectedBlueprint.ticket_key}
                  </span>
                </div>
                <span className="font-mono text-[11px] text-[#475569]">
                  Attempt #{attemptId ?? "—"} • SLA ≥ {account?.sla_target_score ?? 75}
                </span>
              </div>

              <h2 className="mt-2.5 text-base font-bold text-[#1E293B]">
                {selectedBlueprint.title}
              </h2>

              <pre className="mt-3 max-h-60 overflow-auto whitespace-pre-wrap rounded-xl border border-[#E2E8F0] bg-[#FAF9F6] p-3.5 font-sans text-xs leading-relaxed text-[#475569]">
                {selectedBlueprint.incident_summary_md}
              </pre>

              {guidelines && (
                <div className="mt-3 rounded-xl border border-[#C7D2FE] bg-[#E0E7FF]/45 p-3 text-[11px] leading-relaxed text-[#1E293B]">
                  <span className="font-bold text-[#3730A3]">
                    Decrypted Account Guideline:{" "}
                  </span>
                  {guidelines}
                </div>
              )}

              <div className="mt-3 flex flex-wrap gap-1.5">
                {selectedBlueprint.skill_tags.map((tag) => (
                  <span
                    key={tag}
                    className="rounded-full border border-[#E2E8F0] bg-[#FAF9F6] px-2.5 py-0.5 text-[11px] font-medium text-[#475569]"
                  >
                    {tag}
                  </span>
                ))}
              </div>
            </div>

            {/* Anti-Cheating Telemetry Card */}
            <div className="rounded-2xl border border-[#E2E8F0] bg-white p-4 shadow-sm">
              <div className="flex items-center justify-between">
                <span className="text-xs font-bold text-[#1E293B]">
                  Proctoring Integrity Monitor
                </span>
                <span className="font-mono text-[10px] text-[#475569]">
                  Tab/Blur: -5 • Paste &gt;50c: -10
                </span>
              </div>
              {cheatEvents.length === 0 ? (
                <p className="mt-2 text-xs text-[#475569]">
                  No focus switches or large external pastes recorded in this attempt.
                </p>
              ) : (
                <div className="mt-2.5 max-h-28 space-y-1.5 overflow-y-auto">
                  {cheatEvents.map((ev, i) => (
                    <div
                      key={i}
                      className="flex items-center justify-between rounded-lg border border-[#FECDD3] bg-[#FFE4E6] px-3 py-1.5 text-[11px] font-semibold text-[#9F1239]"
                    >
                      <span>{ev.event_type}</span>
                      <span className="font-mono">
                        -{ev.penalty} pts • {ev.timestamp}
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Diff-Anchored Interrogation Card */}
            {questionsData && (
              <div className="rounded-2xl border border-[#C7D2FE] bg-white p-4 shadow-sm">
                <div className="flex items-center justify-between">
                  <div className="flex items-center gap-2">
                    <MessageSquareCode className="h-4 w-4 text-[#3730A3]" />
                    <h3 className="text-xs font-bold text-[#1E293B]">
                      Groq Diff Interrogation Questions
                    </h3>
                  </div>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold ${
                      questionsData.tests_passed
                        ? "bg-[#D1E7DD] text-[#065F46]"
                        : "bg-[#FFE4E6] text-[#9F1239]"
                    }`}
                  >
                    {questionsData.tests_passed ? "Sandbox Passed" : "Sandbox Failed"}
                  </span>
                </div>

                <pre className="mt-2 max-h-24 overflow-auto rounded-lg border border-[#E2E8F0] bg-[#FAF9F6] p-2.5 font-mono text-[10px] text-[#475569]">
                  {questionsData.test_logs}
                </pre>

                <div className="mt-3 space-y-3">
                  {questionsData.interrogator_questions.map((q, idx) => (
                    <div
                      key={idx}
                      className="rounded-xl border border-[#E2E8F0] bg-[#FAF9F6] p-3"
                    >
                      <div className="text-[10px] font-bold uppercase tracking-wider text-[#3730A3]">
                        Question {idx + 1}
                      </div>
                      <p className="mt-1 text-xs font-semibold text-[#1E293B]">{q}</p>
                      <textarea
                        rows={2}
                        value={answers[idx] || ""}
                        onChange={(e) => {
                          const next = [...answers];
                          next[idx] = e.target.value;
                          setAnswers(next);
                        }}
                        placeholder="Provide your architectural rationale for these diff lines..."
                        className="mt-2 w-full rounded-lg border border-[#E2E8F0] bg-white p-2 text-xs text-[#1E293B] focus:border-[#3730A3] focus:outline-none"
                      />
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          {/* Right Column: Monaco Editor & Evaluation Results */}
          <div className="space-y-4 lg:col-span-7">
            <div className="overflow-hidden rounded-2xl border border-[#E2E8F0] bg-white shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#E2E8F0] bg-[#FAF9F6] px-4 py-2.5">
                <div className="flex items-center gap-2">
                  <FileCode2 className="h-4 w-4 text-[#3730A3]" />
                  <span className="font-mono text-xs font-bold text-[#1E293B]">
                    {cartridge?.filename || "solution.py"}
                  </span>
                  <span className="rounded-md bg-white px-2 py-0.5 font-mono text-[10px] text-[#475569] border border-[#E2E8F0]">
                    {cartridge?.stack_tag || "python-fastapi"}
                  </span>
                </div>

                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={handleLoadReferenceFix}
                    className="flex items-center gap-1 rounded-lg border border-[#A7F3D0] bg-[#D1E7DD] px-2.5 py-1 text-[11px] font-semibold text-[#065F46] hover:bg-emerald-200/70"
                  >
                    <Wrench className="h-3.5 w-3.5" />
                    <span>Load Reference Fix</span>
                  </button>
                  <button
                    type="button"
                    onClick={handleResetStarter}
                    className="flex items-center gap-1 rounded-lg border border-[#E2E8F0] bg-white px-2.5 py-1 text-[11px] font-semibold text-[#475569] hover:bg-slate-100"
                  >
                    <RotateCcw className="h-3.5 w-3.5" />
                    <span>Reset Starter</span>
                  </button>
                </div>
              </div>

              <div onPaste={handleContainerPaste} className="h-[380px] w-full">
                <Editor
                  height="100%"
                  defaultLanguage="python"
                  language="python"
                  theme="vs-light"
                  value={code}
                  onChange={(val) => setCode(val || "")}
                  onMount={handleEditorMount}
                  options={{
                    minimap: { enabled: false },
                    fontSize: 13,
                    fontFamily: '"JetBrains Mono", monospace',
                    lineNumbers: "on",
                    scrollBeyondLastLine: false,
                    automaticLayout: true,
                    padding: { top: 12 },
                  }}
                />
              </div>

              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-[#E2E8F0] bg-[#FAF9F6] px-4 py-3">
                <button
                  type="button"
                  disabled={busyAction !== null}
                  onClick={handleGenerateQuestions}
                  className="flex items-center gap-1.5 rounded-xl border border-[#C7D2FE] bg-[#E0E7FF] px-4 py-2 text-xs font-bold text-[#3730A3] transition hover:bg-indigo-200/70 disabled:opacity-60"
                >
                  <Play className="h-3.5 w-3.5" />
                  <span>
                    {busyAction === "questions"
                      ? "Running Sandbox & Diff Analysis..."
                      : "1. Run Sandbox & Generate Questions"}
                  </span>
                </button>

                <button
                  type="button"
                  disabled={busyAction !== null}
                  onClick={handleEvaluate}
                  className="flex items-center gap-1.5 rounded-xl bg-[#1E293B] px-4 py-2 text-xs font-bold text-white transition hover:bg-slate-800 disabled:opacity-60"
                >
                  <Send className="h-3.5 w-3.5" />
                  <span>
                    {busyAction === "evaluate"
                      ? "Executing 4-Node LangGraph..."
                      : "2. Submit & Evaluate Pipeline"}
                  </span>
                </button>
              </div>
            </div>

            {/* Evaluation Verdict Banner + Quick-Learn */}
            {evalData && (
              <div className="space-y-4">
                <div
                  className={`rounded-2xl border p-5 shadow-sm ${verdictBadgeClasses(
                    evalData.verdict
                  )}`}
                >
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div>
                      <div className="text-[10px] font-bold uppercase tracking-wider opacity-80">
                        GatedVerdictAgent Decision
                      </div>
                      <div className="mt-0.5 text-xl font-extrabold">{evalData.verdict}</div>
                      <p className="mt-1 text-xs">{evalData.comprehension_rationale}</p>
                    </div>

                    <div className="flex flex-wrap gap-2 text-xs font-bold">
                      <div className="rounded-xl bg-white/85 px-3 py-2 text-center text-[#1E293B]">
                        <div className="text-[10px] font-semibold text-[#475569]">Sandbox</div>
                        <div>{evalData.tests_passed ? "60 / 60" : "0 / 60"}</div>
                      </div>
                      <div className="rounded-xl bg-white/85 px-3 py-2 text-center text-[#1E293B]">
                        <div className="text-[10px] font-semibold text-[#475569]">
                          Interview
                        </div>
                        <div>{evalData.comprehension_score.toFixed(0)}%</div>
                      </div>
                      <div className="rounded-xl bg-white/85 px-3 py-2 text-center text-[#1E293B]">
                        <div className="text-[10px] font-semibold text-[#475569]">
                          Final Score
                        </div>
                        <div className="font-mono">
                          {evalData.raw_score} - {evalData.negative_marks} ={" "}
                          {evalData.final_score}
                        </div>
                      </div>
                    </div>
                  </div>

                  <div className="mt-3 flex flex-wrap items-center gap-4 text-[11px] font-semibold">
                    <span className="inline-flex items-center gap-1">
                      <Lock className="h-3.5 w-3.5" /> Encrypted at Rest (AES-256 Fernet)
                    </span>
                    <span className="inline-flex items-center gap-1">
                      <Sparkles className="h-3.5 w-3.5" /> Signed Webhook #
                      {evalData.webhook_event_id} Delivered to Use Case 1
                    </span>
                  </div>
                </div>

                {evalData.micro_lesson_md && (
                  <div className="rounded-2xl border border-[#FDE68A] bg-[#FEF3C7]/80 p-4 shadow-sm">
                    <div className="flex items-center gap-2 text-xs font-bold text-[#92400E]">
                      <BookOpen className="h-4 w-4" />
                      <span>QuickLearnAgent — On-Premises RAG Micro-Lesson</span>
                    </div>
                    <pre className="mt-2.5 whitespace-pre-wrap font-sans text-xs leading-relaxed text-[#1E293B]">
                      {evalData.micro_lesson_md}
                    </pre>
                  </div>
                )}
              </div>
            )}
          </div>
        </div>
      )}

      {evalData && <AgentTracePanel trace={evalData.agent_trace} />}
    </div>
  );
};
