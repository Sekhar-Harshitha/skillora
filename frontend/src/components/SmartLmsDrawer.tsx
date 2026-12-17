import React from "react";
import { BookOpenCheck, RefreshCw, ShieldCheck, X } from "lucide-react";
import type { SmartLmsFeedItem } from "../types";

interface SmartLmsDrawerProps {
  isOpen: boolean;
  events: SmartLmsFeedItem[];
  onRefresh: () => void;
  onClose: () => void;
}

export const SmartLmsDrawer: React.FC<SmartLmsDrawerProps> = ({
  isOpen,
  events,
  onRefresh,
  onClose,
}) => {
  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/30 backdrop-blur-sm">
      <div className="flex h-full w-full max-w-xl flex-col border-l border-[#E2E8F0] bg-[#FAF9F6] shadow-2xl">
        <div className="flex items-center justify-between border-b border-[#E2E8F0] bg-white px-5 py-4">
          <div>
            <h2 className="text-base font-bold text-[#1E293B]">
              Use Case 1: Smart LMS Feed
            </h2>
            <p className="text-xs text-[#475569]">
              HMAC-SHA256 verified webhook stream from Skillora 2.0
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={onRefresh}
              className="rounded-xl border border-[#E2E8F0] bg-[#FAF9F6] p-2 text-[#475569] hover:bg-slate-100 hover:text-[#1E293B]"
              title="Refresh Feed"
            >
              <RefreshCw className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl p-2 text-[#475569] hover:bg-slate-100 hover:text-[#1E293B]"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        <div className="flex-1 space-y-3 overflow-y-auto p-5">
          {events.length === 0 ? (
            <div className="rounded-2xl border border-[#E2E8F0] bg-white p-6 text-center text-sm text-[#475569]">
              No signed Smart LMS events received yet. Evaluate an attempt or trigger an integrity event to observe live webhook interconnect.
            </div>
          ) : (
            events.map((ev) => (
              <div
                key={ev.id}
                className="rounded-2xl border border-[#E2E8F0] bg-white p-4 shadow-sm"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={`rounded-full px-2.5 py-0.5 text-[11px] font-bold ${
                        ev.event_type === "cheating.detected"
                          ? "bg-[#FFE4E6] text-[#9F1239]"
                          : "bg-[#E0E7FF] text-[#3730A3]"
                      }`}
                    >
                      {ev.event_type}
                    </span>
                    <span className="font-mono text-[11px] text-[#475569]">
                      {new Date(ev.received_at).toLocaleTimeString()}
                    </span>
                  </div>

                  <span className="inline-flex items-center gap-1 rounded-full bg-[#D1E7DD] px-2.5 py-0.5 text-[10px] font-bold text-[#065F46]">
                    <ShieldCheck className="h-3 w-3" />
                    {ev.signature_verified ? "HMAC Verified" : "Unverified"}
                  </span>
                </div>

                <div className="mt-2 truncate font-mono text-[10px] text-[#475569]">
                  X-Skillora-Signature: {ev.signature}
                </div>

                {ev.learning_paths.length > 0 && (
                  <div className="mt-3 space-y-2 rounded-xl border border-[#FDE68A] bg-[#FEF3C7]/60 p-3">
                    <div className="flex items-center gap-1.5 text-[11px] font-bold text-[#92400E]">
                      <BookOpenCheck className="h-3.5 w-3.5" />
                      <span>Assigned Smart LMS Remediation Paths</span>
                    </div>
                    {ev.learning_paths.map((lp, idx) => (
                      <div
                        key={idx}
                        className="rounded-lg border border-[#E2E8F0] bg-white px-3 py-2 text-xs"
                      >
                        <div className="flex items-center justify-between">
                          <span className="font-bold text-[#1E293B]">{lp.title}</span>
                          <span className="font-mono text-[10px] font-semibold text-[#3730A3]">
                            {lp.course_code} • {lp.priority}
                          </span>
                        </div>
                        <p className="mt-0.5 text-[11px] text-[#475569]">{lp.reason}</p>
                      </div>
                    ))}
                  </div>
                )}

                <details className="mt-3">
                  <summary className="cursor-pointer text-[11px] font-semibold text-[#475569] hover:text-[#1E293B]">
                    Inspect Signed JSON Payload
                  </summary>
                  <pre className="mt-2 max-h-44 overflow-auto rounded-xl border border-[#E2E8F0] bg-[#FAF9F6] p-3 font-mono text-[10px] text-[#1E293B]">
                    {JSON.stringify(ev.payload, null, 2)}
                  </pre>
                </details>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
};
