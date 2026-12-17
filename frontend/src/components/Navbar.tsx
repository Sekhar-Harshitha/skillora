import React from "react";
import { Fingerprint, Lock, Radio, ShieldCheck } from "lucide-react";
import type { AssociateOut, UserRole } from "../types";

interface NavbarProps {
  role: UserRole;
  onRoleChange: (role: UserRole) => void;
  biometricVerified: boolean;
  activeAssociate: AssociateOut | null;
  onOpenBiometricModal: () => void;
  onOpenLmsDrawer: () => void;
  onOpenEncryptionDrawer: () => void;
  unreadLmsCount: number;
}

export const Navbar: React.FC<NavbarProps> = ({
  role,
  onRoleChange,
  biometricVerified,
  activeAssociate,
  onOpenBiometricModal,
  onOpenLmsDrawer,
  onOpenEncryptionDrawer,
  unreadLmsCount,
}) => {
  const roles: { id: UserRole; label: string }[] = [
    { id: "associate", label: "Associate" },
    { id: "trainer", label: "Trainer" },
    { id: "admin", label: "Administrator" },
  ];

  return (
    <header className="sticky top-0 z-30 border-b border-[#E2E8F0] bg-[#FAF9F6]/95 backdrop-blur">
      <div className="mx-auto flex max-w-screen-2xl flex-nowrap items-center justify-between gap-3 overflow-x-auto px-4 py-2.5 sm:px-6 lg:overflow-visible">
        {/* Left: Brand */}
        <div className="flex shrink-0 items-center gap-2.5">
          <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl border border-[#C7D2FE] bg-[#E0E7FF] text-[#3730A3] shadow-sm">
            <ShieldCheck className="h-5 w-5" />
          </div>
          <div className="whitespace-nowrap">
            <div className="text-sm font-bold leading-tight tracking-tight text-[#1E293B]">
              Team Nexora — Skillora 2.0
            </div>
            <div className="text-[11px] font-medium leading-tight text-[#475569]">
              Prep &amp; Deploy Portal • UC2 ↔ Smart LMS
            </div>
          </div>
        </div>

        {/* Center: Segmented Role Switcher */}
        <div
          className="flex shrink-0 items-center whitespace-nowrap rounded-xl border border-[#E2E8F0] bg-white p-1 shadow-sm"
          role="group"
          aria-label="RBAC Role Switcher"
        >
          {roles.map((r) => {
            const active = role === r.id;
            return (
              <button
                key={r.id}
                type="button"
                onClick={() => onRoleChange(r.id)}
                className={`whitespace-nowrap rounded-lg px-3 py-1.5 text-xs font-semibold transition ${
                  active
                    ? "bg-[#1E293B] text-white shadow-sm"
                    : "text-[#475569] hover:bg-slate-100 hover:text-[#1E293B]"
                }`}
              >
                {r.label}
              </button>
            );
          })}
        </div>

        {/* Right: Single-Row Action Buttons */}
        <div className="flex shrink-0 items-center gap-2 whitespace-nowrap">
          {role !== "admin" && (
            <button
              type="button"
              onClick={onOpenEncryptionDrawer}
              className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-xl border border-[#E2E8F0] bg-white px-2.5 py-1.5 text-xs font-semibold text-[#1E293B] shadow-sm transition hover:bg-slate-50"
              title="Inspect AES-256 Encryption at Rest & Audit Trail"
            >
              <Lock className="h-3.5 w-3.5 text-[#475569]" />
              <span>Encryption Proof</span>
            </button>
          )}

          <button
            type="button"
            onClick={onOpenBiometricModal}
            title={
              biometricVerified && activeAssociate
                ? `Verified: ${activeAssociate.name} (${activeAssociate.employee_code})`
                : "Verify Biometric Identity"
            }
            className={`inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-xl border px-2.5 py-1.5 text-xs font-semibold shadow-sm transition ${
              biometricVerified
                ? "border-[#A7F3D0] bg-[#D1E7DD] text-[#065F46] hover:bg-emerald-200/70"
                : "border-[#FDE68A] bg-[#FEF3C7] text-[#92400E] hover:bg-amber-200/70"
            }`}
          >
            <Fingerprint className="h-3.5 w-3.5" />
            <span>{biometricVerified ? "Biometric Verified" : "Verify Biometric"}</span>
          </button>

          <button
            type="button"
            onClick={onOpenLmsDrawer}
            className="inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-xl border border-[#C7D2FE] bg-[#E0E7FF] px-2.5 py-1.5 text-xs font-semibold text-[#3730A3] shadow-sm transition hover:bg-indigo-200/70"
          >
            <Radio className="h-3.5 w-3.5" />
            <span>Use Case 1: Smart LMS Feed</span>
            <span className="rounded-full bg-white px-1.5 py-0.5 font-mono text-[10px] font-bold text-[#3730A3]">
              {unreadLmsCount}
            </span>
          </button>
        </div>
      </div>
    </header>
  );
};
