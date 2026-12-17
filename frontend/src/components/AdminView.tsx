import React, { useEffect, useState } from "react";
import { Lock, RefreshCw, ShieldCheck } from "lucide-react";
import { apiV1 } from "../lib/api";
import type { AdminMarksLedgerRow, UserRole } from "../types";

interface AdminViewProps {
  role: UserRole;
}

export const AdminView: React.FC<AdminViewProps> = ({ role }) => {
  const [rows, setRows] = useState<AdminMarksLedgerRow[]>([]);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadLedger = () => {
    setErrorMsg(null);
    apiV1
      .getAdminMarks(role)
      .then(setRows)
      .catch((err) =>
        setErrorMsg(err instanceof Error ? err.message : "Failed to load admin marks.")
      );
  };

  useEffect(() => {
    loadLedger();
  }, [role]);

  const verdictBadge = (verdict: string) => {
    if (verdict === "DEPLOY") return "bg-[#D1E7DD] text-[#065F46]";
    if (verdict === "DEPLOY_WITH_TRAINING") return "bg-[#FEF3C7] text-[#92400E]";
    return "bg-[#FFE4E6] text-[#9F1239]";
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border border-[#E2E8F0] bg-white p-5 shadow-sm">
        <div className="flex items-center gap-3">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl border border-[#C7D2FE] bg-[#E0E7FF] text-[#3730A3]">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div>
            <h2 className="text-base font-bold text-[#1E293B]">
              Administrator Read-Only Marks Ledger
            </h2>
            <p className="text-xs text-[#475569]">
              Strict RBAC (`GET /api/v1/admin/marks` backed by `admin_marks_view`) — Zero source code, zero transcripts, zero edit actions
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          <span className="inline-flex items-center gap-1 rounded-full border border-[#E2E8F0] bg-[#FAF9F6] px-3 py-1 text-[11px] font-semibold text-[#475569]">
            <Lock className="h-3 w-3" /> Read-Only Ledger
          </span>
          <button
            type="button"
            onClick={loadLedger}
            className="flex items-center gap-1.5 rounded-xl border border-[#E2E8F0] bg-[#FAF9F6] px-3 py-1.5 text-xs font-semibold text-[#1E293B] hover:bg-slate-100"
          >
            <RefreshCw className="h-3.5 w-3.5" />
            <span>Refresh</span>
          </button>
        </div>
      </div>

      {errorMsg && (
        <div className="rounded-xl border border-[#FECDD3] bg-[#FFE4E6] p-3 text-xs font-semibold text-[#9F1239]">
          {errorMsg}
        </div>
      )}

      <div className="overflow-hidden rounded-2xl border border-[#E2E8F0] bg-white shadow-sm">
        <div className="overflow-x-auto">
          <table className="w-full text-left text-xs">
            <thead className="border-b border-[#E2E8F0] bg-[#FAF9F6] text-[11px] font-bold uppercase tracking-wider text-[#475569]">
              <tr>
                <th className="px-5 py-3.5">Attempt</th>
                <th className="px-5 py-3.5">Employee ID</th>
                <th className="px-5 py-3.5">Associate Name</th>
                <th className="px-5 py-3.5">Client Account</th>
                <th className="px-5 py-3.5">Ticket</th>
                <th className="px-5 py-3.5 text-right">Raw Score</th>
                <th className="px-5 py-3.5 text-right">Negative Marks</th>
                <th className="px-5 py-3.5 text-right">Final Score</th>
                <th className="px-5 py-3.5">Verdict</th>
                <th className="px-5 py-3.5">Evaluated At</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-[#E2E8F0]/70">
              {rows.length === 0 ? (
                <tr>
                  <td colSpan={10} className="px-5 py-8 text-center text-[#475569]">
                    No evaluated marks recorded yet.
                  </td>
                </tr>
              ) : (
                rows.map((r) => (
                  <tr key={r.attempt_id} className="hover:bg-[#FAF9F6]">
                    <td className="px-5 py-3.5 font-mono text-[#475569]">#{r.attempt_id}</td>
                    <td className="px-5 py-3.5 font-mono font-semibold text-[#1E293B]">
                      {r.employee_code}
                    </td>
                    <td className="px-5 py-3.5 font-semibold text-[#1E293B]">
                      {r.associate_name}
                    </td>
                    <td className="px-5 py-3.5 text-[#475569]">{r.client_account}</td>
                    <td className="px-5 py-3.5 font-mono text-[#1E293B]">{r.ticket_key}</td>
                    <td className="px-5 py-3.5 text-right font-mono text-[#1E293B]">
                      {r.raw_score.toFixed(1)}
                    </td>
                    <td className="px-5 py-3.5 text-right font-mono font-semibold text-[#9F1239]">
                      -{r.negative_marks.toFixed(1)}
                    </td>
                    <td className="px-5 py-3.5 text-right font-mono font-bold text-[#1E293B]">
                      {r.final_score.toFixed(1)}
                    </td>
                    <td className="px-5 py-3.5">
                      <span
                        className={`inline-block rounded-full px-2.5 py-0.5 text-[11px] font-bold ${verdictBadge(
                          r.verdict
                        )}`}
                      >
                        {r.verdict}
                      </span>
                    </td>
                    <td className="px-5 py-3.5 font-mono text-[11px] text-[#475569]">
                      {new Date(r.evaluated_at).toLocaleString()}
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
};
