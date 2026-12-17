import type {
  AccountOut,
  AdminMarksLedgerRow,
  AssociateOut,
  BiometricAdapterCapability,
  CheatEventResponse,
  EncryptionProofResponse,
  EvaluateAttemptResponse,
  GenerateQuestionsResponse,
  SandboxRunResponse,
  SmartLmsFeedItem,
  StartAttemptResponse,
  TrainerDossierEntry,
  UserRole,
} from "../types";

const RAW_BASE = (import.meta.env.VITE_API_URL || "/api/v1").replace(/\/+$/, "");
const API_V1_BASE = RAW_BASE.endsWith("/api/v1") ? RAW_BASE : `${RAW_BASE}/api/v1`;

async function requestV1<T>(
  path: string,
  role: UserRole,
  options: RequestInit = {}
): Promise<T> {
  const response = await fetch(`${API_V1_BASE}${path}`, {
    ...options,
    headers: {
      "Content-Type": "application/json",
      "X-User-Role": role,
      ...(options.headers || {}),
    },
  });

  if (!response.ok) {
    let message = `Request failed (${response.status})`;
    try {
      const err = await response.json();
      if (err && typeof err.detail === "string") {
        message = err.detail;
      }
    } catch {
      // keep status message
    }
    throw new Error(message);
  }

  return (await response.json()) as T;
}

export const apiV1 = {
  getAccounts: (role: UserRole) => requestV1<AccountOut[]>("/accounts", role),

  getAssociates: (role: UserRole) =>
    requestV1<AssociateOut[]>("/accounts/associates", role),

  getBiometricAdapters: (role: UserRole) =>
    requestV1<{ adapters: BiometricAdapterCapability[] }>("/accounts/biometric/adapters", role),

  issueBiometricChallenge: (
    role: UserRole,
    payload: { employee_code: string; email: string; provider_id?: string }
  ) =>
    requestV1<{
      provider_id: string;
      rp_id: string;
      rp_name: string;
      challenge: string;
      user_handle: string;
    }>("/accounts/biometric/challenge", role, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  verifyBiometric: (
    role: UserRole,
    payload: {
      employee_code: string;
      provider_id: string;
      challenge: string;
      assertion: Record<string, unknown>;
    }
  ) =>
    requestV1<{
      verified: boolean;
      provider_id: string;
      employee_code: string;
      detail: string;
    }>("/accounts/biometric/verify", role, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  startAttempt: (
    role: UserRole,
    payload: { associate_id: number; cartridge_id: number }
  ) =>
    requestV1<StartAttemptResponse>("/attempts/start", role, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  runSandbox: (role: UserRole, attemptId: number, submittedCode: string) =>
    requestV1<SandboxRunResponse>(`/attempts/${attemptId}/sandbox-run`, role, {
      method: "POST",
      body: JSON.stringify({ submitted_code: submittedCode }),
    }),

  logCheatEvent: (
    role: UserRole,
    attemptId: number,
    payload: {
      event_type: "TAB_SWITCH" | "WINDOW_BLUR" | "LARGE_PASTE";
      metadata: Record<string, unknown>;
    }
  ) =>
    requestV1<CheatEventResponse>(`/attempts/${attemptId}/cheat-event`, role, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  generateQuestions: (role: UserRole, attemptId: number, submittedCode?: string) =>
    requestV1<GenerateQuestionsResponse>(`/attempts/${attemptId}/generate-questions`, role, {
      method: "POST",
      body: JSON.stringify({ submitted_code: submittedCode }),
    }),

  evaluateAttempt: (
    role: UserRole,
    attemptId: number,
    payload: { submitted_code: string; associate_answers: string[] }
  ) =>
    requestV1<EvaluateAttemptResponse>(`/attempts/${attemptId}/evaluate`, role, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getTrainerDossier: (role: UserRole) =>
    requestV1<TrainerDossierEntry[]>("/trainer/dossier", role),

  overrideVerdict: (
    role: UserRole,
    attemptId: number,
    payload: { verdict: string; trainer_note: string }
  ) =>
    requestV1<{
      attempt_id: number;
      status: string;
      verdict: string;
      trainer_note: string | null;
      webhook_event_id: number;
    }>(`/trainer/attempts/${attemptId}/override`, role, {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getAdminMarks: (role: UserRole) =>
    requestV1<AdminMarksLedgerRow[]>("/admin/marks", role),

  getEncryptionProof: (role: UserRole) =>
    requestV1<EncryptionProofResponse>("/audit/encryption-proof", role),

  getSmartLmsFeed: (role: UserRole) =>
    requestV1<SmartLmsFeedItem[]>("/lms-uc1/feed", role),
};
