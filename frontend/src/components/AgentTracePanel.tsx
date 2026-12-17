import React from "react";
import { ArrowRight, GitBranch } from "lucide-react";
import type { AgentTraceStep } from "../types";

interface AgentTracePanelProps {
  trace: AgentTraceStep[];
}

export const AgentTracePanel: React.FC<AgentTracePanelProps> = ({ trace }) => {
  if (!trace || trace.length === 0) return null;

  return (
    <section className="rounded-2xl border border-[#C7D2FE] bg-[#E0E7FF]/55 p-5 shadow-sm">
      <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <GitBranch className="h-4 w-4 text-[#3730A3]" />
          <h3 className="text-sm font-bold text-[#1E293B]">
            Live Agent Trace (O/P → I/P LangGraph Chaining)
          </h3>
        </div>
        <span className="rounded-full bg-white px-3 py-1 text-[11px] font-bold text-[#3730A3]">
          {trace.length}-Node Explicit State Handoff
        </span>
      </div>

      <div className="grid grid-cols-1 gap-3.5 lg:grid-cols-2">
        {trace.map((item) => (
          <div
            key={item.step}
            className="rounded-xl border border-[#C7D2FE] bg-white p-4 shadow-sm"
          >
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <span className="flex h-6 w-6 items-center justify-center rounded-full bg-[#E0E7FF] font-mono text-xs font-bold text-[#3730A3]">
                  {item.step}
                </span>
                <span className="text-xs font-bold text-[#1E293B]">{item.agent}</span>
              </div>
              {item.duration_ms !== undefined && (
                <span className="font-mono text-[10px] text-[#475569]">{item.duration_ms} ms</span>
              )}
            </div>

            <div className="mt-3 grid grid-cols-1 gap-2 sm:grid-cols-[1fr_auto_1fr] sm:items-stretch">
              <div className="rounded-lg border border-[#E2E8F0] bg-[#FAF9F6] p-2.5">
                <div className="text-[10px] font-bold uppercase tracking-wider text-[#475569]">
                  input_from_prev
                </div>
                <pre className="mt-1 max-h-32 overflow-auto whitespace-pre-wrap break-words font-mono text-[10px] text-[#1E293B]">
                  {JSON.stringify(item.input_from_prev, null, 2)}
                </pre>
              </div>

              <div className="hidden items-center justify-center sm:flex">
                <ArrowRight className="h-4 w-4 text-[#3730A3]" />
              </div>

              <div className="rounded-lg border border-[#C7D2FE] bg-[#E0E7FF]/45 p-2.5">
                <div className="text-[10px] font-bold uppercase tracking-wider text-[#3730A3]">
                  output_passed_to_next
                </div>
                <pre className="mt-1 max-h-32 overflow-auto whitespace-pre-wrap break-words font-mono text-[10px] text-[#1E293B]">
                  {JSON.stringify(item.output_passed_to_next, null, 2)}
                </pre>
              </div>
            </div>
          </div>
        ))}
      </div>
    </section>
  );
};
