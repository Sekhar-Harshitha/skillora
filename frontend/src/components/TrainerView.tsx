import React, { useCallback, useEffect, useState } from "react";
import { CheckCircle2, FileWarning, RefreshCw, ShieldAlert } from "lucide-react";
import { apiV1 } from "../lib/api";
import type { TrainerDossierEntry, UserRole } from "../types";
import { AgentTracePanel } from "./AgentTracePanel";

interface TrainerViewProps {
  role: UserRole;
  onWebhookActivity: () => void;
}

export const TrainerView: React.FC<TrainerViewProps> = ({ role, onWebhookActivity }) => {
  const [entries, setEntries] = useState<TrainerDossierEntry[]>([]);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [overrideVerdict, setOverrideVerdict] = useState<string>("DEPLOY");
  const [trainerNote, setTrainerNote] = useState<string>("");
  const [saving, setSaving] = useState<boolean>(false);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadDossier = useCallback(() => {
    setErrorMsg(null);
    apiV1
      .getTrainerDossier(role)
      .then((list) => {
        setEntries(list);
        if (list.length > 0) {
          setSelectedId((prev) => {
            if (prev !== null && list.some((item) => item.attempt_id === prev)) {
              return prev;
            }
            const first = list[0];
            setOverrideVerdict(
              first.verdict === "PENDING" ? "DEPLOY_WITH_TRAINING" : first.verdict
            );
            setTrainerNote(first.trainer_note || "");
            return first.attempt_id;
          });
        }
      })
      .catch((err) =>
        setErrorMsg(err instanceof Error ? err.message : "Failed to load Trainer Dossier.")
      );
  }, [role]);

  useEffect(() => {
    loadDossier();
  }, [loadDossier]);

  const current = entries.find((e) => e.attempt_id === selectedId) || entries[0] || null;

  const handleOverride = async () => {
    if (!current) return;
    setSaving(true);
    setErrorMsg(null);
    try {
      await apiV1.overrideVerdict(role, current.attempt_id, {
        verdict: overrideVerdict,
        trainer_note: trainerNote,
      });
      loadDossier();
      onWebhookActivity();
    } catch (err) {
      setErrorMsg(err instanceof Error ? err.message : "Override failed.");
    } finally {
      setSaving(false);
    }
  };

  const verdictPill = (verdict: string) => {
    if (verdict === "DEPLOY") return "bg-[#D1E7DD] text-[#065F46]";
    if (verdict === "DEPLOY_WITH_TRAINING") return "bg-[#FEF3C7] text-[#92400E]";
    return "bg-[#FFE4E6] text-[#9F1239]";
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#E2E8F0] bg-white p-5 shadow-sm">
        <div>
          <h2 className="text-base font-bold text-[#1E293B]">
            Trainer Evidence Dossier &amp; HITL Verdict Override
          </h2>
          <p className="text-xs text-[#475569]">
            RBAC: X-User-Role: trainer • Decrypted git diff, interview transcript, proctoring logs &amp; agent trace
          </p>
        </div>
        <button
          type="button"
          onClick={loadDossier}
          className="flex items-center gap-1.5 rounded-xl border border-[#E2E8F0] bg-[#FAF9F6] px-3 py-2 text-xs font-semibold text-[#1E293B] hover:bg-slate-100"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          <span>Refresh Dossier</span>
        </button>
      </div>

      {errorMsg && (
        <div className="rounded-xl border border-[#FECDD3] bg-[#FFE4E6] p-3 text-xs font-semibold text-[#9F1239]">
          {errorMsg}
        </div>
      )}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-12">
        {/* Left List */}
        <div className="space-y-2.5 lg:col-span-4">
          {entries.map((item) => {
            const active = current?.attempt_id === item.attempt_id;
            return (
              <button
                key={item.attempt_id}
                type="button"
                onClick={() => {
                  setSelectedId(item.attempt_id);
                  setOverrideVerdict(
                    item.verdict === "PENDING" ? "DEPLOY_WITH_TRAINING" : item.verdict
                  );
                  setTrainerNote(item.trainer_note || "");
                }}
                className={`w-full rounded-2xl border p-4 text-left transition ${
                  active
                    ? "border-[#1E293B] bg-white shadow-md"
                    : "border-[#E2E8F0] bg-white/80 hover:bg-white"
                }`}
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-bold text-[#1E293B]">
                    {item.associate_name}{" "}
                    <span className="font-mono text-[11px] text-[#475569]">
                      ({item.employee_code})
                    </span>
                  </span>
                  <span
                    className={`rounded-full px-2.5 py-0.5 text-[10px] font-bold ${verdictPill(
                      item.verdict
                    )}`}
                  >
                    {item.verdict}
                  </span>
                </div>
                <div className="mt-1.5 flex items-center justify-between text-[11px] text-[#475569]">
                  <span>
                    {item.ticket_key} • {item.scenario_title}
                  </span>
                  <span className="font-mono font-bold text-[#1E293B]">
                    {item.final_score.toFixed(1)}
                  </span>
                </div>
              </button>
            );
          })}
        </div>

        {/* Right Detail */}
        {current && (
          <div className="space-y-4 lg:col-span-8">
            <div className="rounded-2xl border border-[#E2E8F0] bg-white p-5 shadow-sm">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h3 className="text-sm font-bold text-[#1E293B]">
                    Attempt #{current.attempt_id} — {current.associate_name} (
                    {current.employee_code})
                  </h3>
                  <p className="text-xs text-[#475569]">
                    {current.client_account} • {current.ticket_key}: {current.scenario_title} •{" "}
                    <span className="font-semibold">{current.status}</span>
                  </p>
                </div>

                <div className="flex flex-wrap gap-2 text-xs font-bold">
                  <span className="rounded-lg border border-[#E2E8F0] bg-[#FAF9F6] px-2.5 py-1 font-mono">
                    Raw: {current.raw_score.toFixed(1)}
                  </span>
                  <span className="rounded-lg bg-[#FFE4E6] px-2.5 py-1 font-mono text-[#9F1239]">
                    Penalty: -{current.negative_marks.toFixed(1)}
                  </span>
                  <span className="rounded-lg bg-[#D1E7DD] px-2.5 py-1 font-mono text-[#065F46]">
                    Final: {current.final_score.toFixed(1)}
                  </span>
                </div>
              </div>

              <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
                <div>
                  <div className="text-xs font-bold text-[#1E293B]">Decrypted Git Diff</div>
                  <pre className="mt-1.5 max-h-48 overflow-auto rounded-xl border border-[#E2E8F0] bg-[#FAF9F6] p-3 font-mono text-[11px] text-[#1E293B]">
                    {current.git_diff || "No diff recorded yet."}
                  </pre>
                </div>

                <div>
                  <div className="text-xs font-bold text-[#1E293B]">
                    Decrypted Interview Transcript
                  </div>
                  <pre className="mt-1.5 max-h-48 overflow-auto whitespace-pre-wrap rounded-xl border border-[#E2E8F0] bg-[#FAF9F6] p-3 font-mono text-[11px] text-[#1E293B]">
                    {current.interview_transcript || "No interrogation transcript recorded."}
                  </pre>
                </div>
              </div>

              <div className="mt-4 grid grid-cols-1 gap-4 md:grid-cols-2">
                <div>
                  <div className="text-xs font-bold text-[#1E293B]">Sandbox Test Logs</div>
                  <pre className="mt-1.5 max-h-36 overflow-auto rounded-xl border border-[#E2E8F0] bg-[#FAF9F6] p-3 font-mono text-[11px] text-[#475569]">
                    {current.test_logs || "No sandbox run executed yet."}
                  </pre>
                </div>

                <div>
                  <div className="flex items-center gap-1.5 text-xs font-bold text-[#1E293B]">
                    <ShieldAlert className="h-4 w-4 text-[#9F1239]" />
                    <span>Cheating Logs ({current.cheating_logs.length})</span>
                  </div>
                  <div className="mt-1.5 max-h-36 space-y-1.5 overflow-auto rounded-xl border border-[#E2E8F0] bg-[#FAF9F6] p-3">
                    {current.cheating_logs.length === 0 ? (
                      <div className="text-xs text-[#475569]">Clean session — zero alerts.</div>
                    ) : (
                      current.cheating_logs.map((cl) => (
                        <div
                          key={cl.id}
                          className="flex items-center justify-between rounded-lg bg-[#FFE4E6] px-2.5 py-1 text-[11px] font-semibold text-[#9F1239]"
                        >
                          <span>{cl.event_type}</span>
                          <span className="font-mono">-{cl.penalty_points} pts</span>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </div>

              {current.micro_lesson_md && (
                <div className="mt-4 rounded-xl border border-[#FDE68A] bg-[#FEF3C7]/70 p-3.5">
                  <div className="text-xs font-bold text-[#92400E]">
                    Generated Quick-Learn Micro-Lesson
                  </div>
                  <pre className="mt-1.5 whitespace-pre-wrap font-sans text-xs text-[#1E293B]">
                    {current.micro_lesson_md}
                  </pre>
                </div>
              )}

              {/* HITL Override Form */}
              <div className="mt-5 rounded-xl border border-[#C7D2FE] bg-[#E0E7FF]/45 p-4">
                <div className="flex items-center gap-2 text-xs font-bold text-[#3730A3]">
                  <FileWarning className="h-4 w-4" />
                  <span>Human-in-the-Loop (HITL) Verdict Override</span>
                </div>
                <div className="mt-3 grid grid-cols-1 gap-3 sm:grid-cols-3">
                  <select
                    value={overrideVerdict}
                    onChange={(e) => setOverrideVerdict(e.target.value)}
                    className="rounded-xl border border-[#E2E8F0] bg-white px-3 py-2 text-xs font-semibold text-[#1E293B]"
                  >
                    <option value="DEPLOY">DEPLOY</option>
                    <option value="DEPLOY_WITH_TRAINING">DEPLOY_WITH_TRAINING</option>
                    <option value="ESCALATE_TO_TRAINER">ESCALATE_TO_TRAINER</option>
                  </select>

                  <input
                    type="text"
                    value={trainerNote}
                    onChange={(e) => setTrainerNote(e.target.value)}
                    placeholder="Enter trainer sign-off or escalation rationale..."
                    className="rounded-xl border border-[#E2E8F0] bg-white px-3 py-2 text-xs text-[#1E293B] sm:col-span-2"
                  />
                </div>
                <div className="mt-3 flex items-center justify-between">
                  <span className="text-[11px] text-[#475569]">
                    {current.status === "OVERRIDDEN" ? (
                      <span className="inline-flex items-center gap-1 font-semibold text-[#065F46]">
                        <CheckCircle2 className="h-3.5 w-3.5" /> Verdict Overridden by Trainer
                      </span>
                    ) : (
                      "Dispatches signed verdict.overridden webhook to Use Case 1"
                    )}
                  </span>
                  <button
                    type="button"
                    disabled={saving}
                    onClick={handleOverride}
                    className="rounded-xl bg-[#1E293B] px-4 py-2 text-xs font-bold text-white hover:bg-slate-800 disabled:opacity-60"
                  >
                    {saving ? "Saving..." : "Apply Verdict Override"}
                  </button>
                </div>
              </div>
            </div>

            <AgentTracePanel trace={current.agent_trace} />
          </div>
        )}
      </div>
    </div>
  );
};
