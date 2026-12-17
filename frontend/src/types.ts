export type UserRole = "associate" | "trainer" | "admin";

export interface CartridgeOut {
  id: number;
  stack_tag: string;
  filename: string;
  docker_image: string;
  starter_code: string;
  reference_fix: string;
  is_validated: boolean;
}

export interface BlueprintOut {
  id: number;
  ticket_key: string;
  severity: string;
  title: string;
  incident_summary_md: string;
  rubric_json: Record<string, unknown>;
  skill_tags: string[];
  cartridges: CartridgeOut[];
}

export interface AccountOut {
  id: number;
  slug: string;
  name: string;
  industry: string;
  stack_config: Record<string, unknown>;
  critical_skills: string[];
  sla_target_score: number;
  guidelines: string | null;
  created_at: string;
  blueprints: BlueprintOut[];
}

export interface AssociateOut {
  id: number;
  employee_code: string;
  name: string;
  email: string;
  role_track: string;
  baseline_skills: string[];
  biometric_status: string;
  biometric_provider: string;
}

export interface BiometricAdapterCapability {
  provider_id: string;
  display_name: string;
  stage: string;
  hardware_sdk_interface?: string;
  supported_modalities?: string[];
}

export interface StartAttemptResponse {
  attempt_id: number;
  status: string;
  associate_id: number;
  employee_code: string;
  associate_name: string;
  account_name: string;
  guidelines: string;
  ticket_key: string;
  severity: string;
  title: string;
  incident_summary_md: string;
  skill_tags: string[];
  cartridge_id: number;
  stack_tag: string;
  filename: string;
  starter_code: string;
}

export interface SandboxRunResponse {
  attempt_id: number;
  tests_passed: boolean;
  exit_code: number;
  execution_time_ms: number;
  test_logs: string;
  git_diff: string;
  sandbox_mode: string;
}

export interface CheatEventResponse {
  attempt_id: number;
  event_type: string;
  penalty_applied: number;
  total_negative_marks: number;
  alert_count: number;
  webhook_event_id: number;
}

export interface AgentTraceStep {
  step: number;
  agent: string;
  input_from_prev: Record<string, unknown>;
  output_passed_to_next: Record<string, unknown>;
  duration_ms?: number;
}

export interface GenerateQuestionsResponse {
  attempt_id: number;
  tests_passed: boolean;
  test_logs: string;
  git_diff: string;
  interrogator_questions: string[];
  agent_trace: AgentTraceStep[];
}

export interface EvaluateAttemptResponse {
  attempt_id: number;
  status: string;
  tests_passed: boolean;
  test_logs: string;
  git_diff: string;
  interrogator_questions: string[];
  comprehension_score: number;
  comprehension_rationale: string;
  micro_lesson_md: string | null;
  raw_score: number;
  negative_marks: number;
  final_score: number;
  verdict: "DEPLOY" | "DEPLOY_WITH_TRAINING" | "ESCALATE_TO_TRAINER" | string;
  blocking_gaps: string[];
  agent_trace: AgentTraceStep[];
  webhook_event_id: number;
}

export interface CheatingLogEntryOut {
  id: number;
  event_type: string;
  penalty_points: number;
  metadata_json: Record<string, unknown>;
  detected_at: string;
}

export interface TrainerDossierEntry {
  attempt_id: number;
  status: string;
  employee_code: string;
  associate_name: string;
  associate_email: string;
  client_account: string;
  ticket_key: string;
  scenario_title: string;
  submitted_code: string | null;
  git_diff: string | null;
  interview_transcript: string | null;
  tests_passed: boolean | null;
  test_logs: string | null;
  cheating_logs: CheatingLogEntryOut[];
  agent_trace: AgentTraceStep[];
  micro_lesson_md: string | null;
  comprehension_score: number;
  raw_score: number;
  negative_marks: number;
  final_score: number;
  verdict: string;
  trainer_note: string | null;
  created_at: string;
  evaluated_at: string | null;
}

export interface AdminMarksLedgerRow {
  attempt_id: number;
  employee_code: string;
  associate_name: string;
  client_account: string;
  ticket_key: string;
  raw_score: number;
  negative_marks: number;
  final_score: number;
  verdict: string;
  evaluated_at: string;
}

export interface EncryptionProofResponse {
  cipher_suite: string;
  account_guidelines_proof: {
    account_slug: string;
    raw_db_ciphertext: string;
    authorized_decrypted_text: string;
    plaintext_sha256: string;
  }[];
  attempt_artifacts_proof: {
    attempt_id: number;
    employee_code: string;
    associate_name: string;
    ticket_key: string;
    raw_db_ciphertext: {
      encrypted_submitted_code: string | null;
      encrypted_git_diff: string | null;
      encrypted_transcript: string | null;
    };
    authorized_decrypted_view: {
      submitted_code: string | null;
      git_diff: string | null;
      transcript: string | null;
    };
  }[];
  recent_audit_logs: {
    id: number;
    actor_role: string;
    action: string;
    resource_type: string;
    resource_id: string | null;
    created_at: string;
  }[];
}

export interface SmartLmsFeedItem {
  id: number;
  event_type: string;
  signature: string;
  signature_verified: boolean;
  learning_paths: {
    course_code: string;
    title: string;
    reason: string;
    priority: string;
  }[];
  payload: Record<string, unknown>;
  received_at: string;
}
