import React, { useEffect, useState } from "react";
import { Lock, RefreshCw, Shield, Unlock, X } from "lucide-react";
import { apiV1 } from "../lib/api";
import type { EncryptionProofResponse, UserRole } from "../types";

interface EncryptionProofDrawerProps {
  isOpen: boolean;
  role: UserRole;
  onClose: () => void;
}

export const EncryptionProofDrawer: React.FC<EncryptionProofDrawerProps> = ({
  isOpen,
  role,
  onClose,
}) => {
  const [proof, setProof] = useState<EncryptionProofResponse | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const loadProof = () => {
    setErrorMsg(null);
    apiV1
      .getEncryptionProof(role)
      .then(setProof)
      .catch((err) => setErrorMsg(err instanceof Error ? err.message : "Failed to load proof"));
  };

  useEffect(() => {
    if (isOpen) loadProof();
  }, [isOpen, role]);

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-slate-900/30 backdrop-blur-sm">
      <div className="flex h-full w-full max-w-3xl flex-col border-l border-[#E2E8F0] bg-[#FAF9F6] shadow-2xl">
        <div className="flex items-center justify-between border-b border-[#E2E8F0] bg-white px-6 py-4">
          <div>
            <h2 className="text-base font-bold text-[#1E293B]">
              AES-256 Encryption at Rest &amp; Immutable Audit Trail
            </h2>
            <p className="text-xs text-[#475569]">
              {proof?.cipher_suite || "AES-256 Fernet (cryptography.fernet) + SHA-256"}
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={loadProof}
              className="rounded-xl border border-[#E2E8F0] bg-[#FAF9F6] p-2 text-[#475569] hover:bg-slate-100"
              title="Refresh Proof"
            >
              <RefreshCw className="h-4 w-4" />
            </button>
            <button
              type="button"
              onClick={onClose}
              className="rounded-xl p-2 text-[#475569] hover:bg-slate-100"
            >
              <X className="h-5 w-5" />
            </button>
          </div>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto p-6">
          {errorMsg && (
            <div className="rounded-xl border border-rose-200 bg-[#FFE4E6] p-3 text-xs font-semibold text-[#9F1239]">
              {errorMsg}
            </div>
          )}

          {proof?.attempt_artifacts_proof.slice(0, 5).map((item) => (
            <div
              key={item.attempt_id}
              className="rounded-2xl border border-[#E2E8F0] bg-white p-4 shadow-sm"
            >
              <div className="mb-3 flex items-center justify-between">
                <span className="text-xs font-bold text-[#1E293B]">
                  Attempt #{item.attempt_id} • {item.associate_name} ({item.employee_code}) •{" "}
                  {item.ticket_key}
                </span>
              </div>
              <div className="grid grid-cols-1 gap-3 md:grid-cols-2">
                <div className="rounded-xl border border-rose-200 bg-[#FFE4E6]/45 p-3">
                  <div className="mb-1.5 flex items-center gap-1.5 text-[11px] font-bold text-[#9F1239]">
                    <Lock className="h-3.5 w-3.5" />
                    <span>Stored in Database (Ciphertext)</span>
                  </div>
                  <pre className="max-h-36 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-white p-2.5 font-mono text-[10px] text-[#9F1239]">
                    {item.raw_db_ciphertext.encrypted_git_diff ||
                      item.raw_db_ciphertext.encrypted_submitted_code ||
                      "null"}
                  </pre>
                </div>

                <div className="rounded-xl border border-emerald-200 bg-[#D1E7DD]/45 p-3">
                  <div className="mb-1.5 flex items-center gap-1.5 text-[11px] font-bold text-[#065F46]">
                    <Unlock className="h-3.5 w-3.5" />
                    <span>Authorized API Layer (Decrypted)</span>
                  </div>
                  <pre className="max-h-36 overflow-auto whitespace-pre-wrap rounded-lg bg-white p-2.5 font-mono text-[10px] text-[#1E293B]">
                    {item.authorized_decrypted_view.git_diff ||
                      item.authorized_decrypted_view.submitted_code ||
                      "null"}
                  </pre>
                </div>
              </div>
            </div>
          ))}

          {proof && (
            <div className="rounded-2xl border border-[#E2E8F0] bg-white p-4 shadow-sm">
              <div className="mb-3 flex items-center gap-2 text-xs font-bold text-[#1E293B]">
                <Shield className="h-4 w-4 text-[#3730A3]" />
                <span>Immutable Audit Trail (Latest Access Events)</span>
              </div>
              <div className="max-h-60 space-y-1.5 overflow-y-auto">
                {proof.recent_audit_logs.map((log) => (
                  <div
                    key={log.id}
                    className="flex items-center justify-between rounded-lg border border-[#E2E8F0] bg-[#FAF9F6] px-3 py-2 text-[11px]"
                  >
                    <div>
                      <span className="font-mono font-bold text-[#3730A3]">{log.action}</span>
                      <span className="ml-2 text-[#475569]">
                        by <strong className="text-[#1E293B]">{log.actor_role}</strong> on{" "}
                        {log.resource_type}#{log.resource_id}
                      </span>
                    </div>
                    <span className="font-mono text-[10px] text-[#475569]">
                      {new Date(log.created_at).toLocaleTimeString()}
                    </span>
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
};
