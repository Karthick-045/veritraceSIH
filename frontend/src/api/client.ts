export interface ApiResponse<T> {
  data: T | null;
  error: { code: string; message: string } | null;
}

export interface Case {
  id: number;
  case_number: string;
  title: string;
  institution_name: string;
  status: string;
  review_date?: string;
  assigned_to_id?: number | null;
  assigned_to_name?: string | null;
  assigned_to_email?: string | null;
  created_at: string;
  updated_at: string;
  document_count: number;
  finding_count: number;
  pending_findings_count?: number;
  needs_review_fields_count?: number;
  highest_severity?: string | null;
  sla_deadline_at?: string | null;
  sla_remaining_hours?: number | null;
  sla_status?: 'on_track' | 'at_risk' | 'breached' | 'completed';
  priority_score?: number;
}

export interface UserSummary {
  id: number;
  email: string;
  full_name: string;
  role: string;
  created_at: string;
}

export interface ReviewerTurnaroundMetric {
  user_id: number;
  full_name: string;
  email: string;
  role: string;
  assigned_cases: number;
  reviewed_cases: number;
  decisions_count: number;
  confirmed_count: number;
  dismissed_count: number;
  avg_turnaround_hours?: number | null;
  override_rate_pct: number;
}

export interface RuleTriggerMetric {
  rule_code: string;
  rule_name: string;
  total_triggers: number;
  pending_count: number;
  confirmed_count: number;
  dismissed_count: number;
  override_rate_pct: number;
  highest_severity: string;
}

export interface BottleneckCaseItem {
  case_id: number;
  case_number: string;
  institution_name: string;
  status: string;
  assigned_to_name?: string | null;
  pending_findings_count: number;
  highest_severity?: string | null;
  age_hours: number;
  sla_status: string;
  sla_remaining_hours?: number | null;
  bottleneck_reason: string;
}

export interface GovernanceDashboard {
  total_decisions: number;
  overall_avg_turnaround_hours?: number | null;
  overall_override_rate_pct: number;
  unassigned_cases_count: number;
  high_severity_pending_count: number;
  low_confidence_queue_count: number;
  sla_at_risk_count: number;
  sla_breached_count: number;
  status_breakdown: Record<string, number>;
  reviewer_turnarounds: ReviewerTurnaroundMetric[];
  rule_trigger_frequency: RuleTriggerMetric[];
  top_bottlenecks: BottleneckCaseItem[];
}

export interface DocumentIntegritySignal {
  code: string;
  severity: string;
  title: string;
  detail: string;
}

export interface DocumentIntegrityReport {
  sha256_hash: string;
  storage_hash_match?: boolean;
  integrity_status: string;
  pdf_metadata?: {
    metadata?: Record<string, string>;
    eof_count?: number;
    signature_count?: number;
    parsed_pkcs7_count?: number;
  };
  qr_digilocker?: {
    qr_count?: number;
    digilocker_api_status?: string;
    digilocker_uris?: string[];
  };
  hash_registry?: {
    registry_status?: string;
    duplicate_case_ids?: number[];
  };
  signals: DocumentIntegritySignal[];
}

export interface DocumentItem {
  id: number;
  case_id: number;
  doc_type: string;
  original_filename: string;
  mime_type: string;
  file_size_bytes: number;
  sha256_hash: string;
  status: string;
  integrity_status?: string;
  integrity_report?: DocumentIntegrityReport | null;
  created_at: string;
}

export interface DocumentPage {
  page_number: number;
  extracted_text: string;
  ocr_engine: string;
  mean_confidence: number;
  layout_data?: Array<{ text: string; bbox: { x0: number; y0: number; x1: number; y1: number }; confidence: number }>;
  has_image: boolean;
}

export interface ExtractedField {
  id: number;
  case_id: number;
  document_id: number;
  page_number: number;
  field_key: string;
  raw_value: string;
  normalized_value?: string;
  confidence: number;
  bbox?: { x0: number; y0: number; x1: number; y1: number };
  is_ambiguous: boolean;
  review_status: string;
  extraction_method: string;
  verbatim_snippet?: string;
  document_name?: string;
}

export interface EvidenceItem {
  id: number;
  source_label: string;
  document_id: number;
  page_number: number;
  field_key: string;
  raw_value: string;
  normalized_value?: string;
  bbox?: { x0: number; y0: number; x1: number; y1: number };
  document_name?: string;
  extraction_method?: string | null;
  confidence?: number | null;
}

export interface Finding {
  id: number;
  case_id: number;
  analysis_run_id?: number;
  rule_code: string;
  rule_version: string;
  severity: string;
  title: string;
  explanation: string;
  uncertainty_note?: string;
  system_status: string;
  reviewer_status: string;
  superseded: boolean;
  created_at: string;
  evidence_items: EvidenceItem[];
}

export interface EvidenceGraphNode {
  id: string;
  type: 'documentNode' | 'fieldNode' | 'findingNode';
  label: string;
  data: Record<string, unknown>;
}

export interface EvidenceGraphEdge {
  id: string;
  source: string;
  target: string;
  label?: string | null;
  animated?: boolean;
  style?: Record<string, unknown> | null;
}

export interface CaseEvidenceGraph {
  nodes: EvidenceGraphNode[];
  edges: EvidenceGraphEdge[];
}

export interface SimulationFinding {
  rule_code: string;
  title: string;
  severity: string;
  explanation: string;
  evidence: Array<Record<string, unknown>>;
}

export interface SimulationResult {
  review_date?: string | null;
  included_document_count: number;
  enabled_rule_codes: string[];
  finding_count: number;
  findings_by_severity: Record<string, number>;
  findings: SimulationFinding[];
}

export interface ScenarioSimulation {
  baseline: SimulationResult;
  scenario: SimulationResult;
  added_findings: SimulationFinding[];
  resolved_findings: SimulationFinding[];
}

export interface AuditEvent {
  id: number;
  case_id: number;
  user_id?: number;
  event_type: string;
  payload: any;
  created_at: string;
}

export interface BenchmarkRun {
  id: number;
  total_cases: number;
  precision: number;
  recall: number;
  f1_score: number;
  tp_count: number;
  fp_count: number;
  fn_count: number;
  duration_ms: number;
  created_at: string;
  case_results: Array<{
    case_key: string;
    expected_rules: string[];
    detected_rules: string[];
    tp: number;
    fp: number;
    fn: number;
    duration_ms: number;
  }>;
}

export interface BulkJobItem {
  id: number;
  document_id?: number | null;
  filename: string;
  doc_type: string;
  status: 'queued' | 'extracting' | 'completed' | 'failed';
  stage_detail?: string | null;
  error_message?: string | null;
  started_at?: string | null;
  finished_at?: string | null;
}

export interface ProcessingJob {
  id: number;
  job_key: string;
  case_id: number;
  case_number?: string | null;
  institution_name?: string | null;
  status: 'queued' | 'processing' | 'completed' | 'completed_with_errors' | 'failed';
  current_stage: string;
  total_files: number;
  completed_files: number;
  failed_files: number;
  progress_pct: number;
  run_analysis: boolean;
  use_vlm?: boolean | null;
  error_message?: string | null;
  created_at: string;
  started_at?: string | null;
  finished_at?: string | null;
  items: BulkJobItem[];
}

export interface DashboardSummary {
  total_cases: number;
  total_documents: number;
  findings_by_severity: Record<string, number>;
  system_truth_states: Record<string, number>;
  recent_activity: AuditEvent[];
  latest_benchmark?: BenchmarkRun;
  active_jobs?: ProcessingJob[];
}

export interface ValidationRule {
  id: number;
  rule_code: string;
  name: string;
  description: string;
  version: string;
  is_active: boolean;
  severity: string;
  parameters?: Record<string, any> | null;
  is_builtin?: boolean;
}

export interface RulePreviewResult {
  case_id: number;
  case_number: string;
  finding_count: number;
  findings: SimulationFinding[];
}

export interface ValueAlignmentItem {
  field_key: string;
  current_value: string;
  target_value: string;
  source_document: string;
}

export interface RemediationActionItem {
  priority: 'Critical' | 'High' | 'Medium' | 'Low';
  target_document_id?: number | null;
  target_document_name: string;
  recommended_action: string;
  plain_english_issue: string;
  exact_fix_instructions: string;
  values_to_align: ValueAlignmentItem[];
  related_finding_ids: number[];
}

export interface RemediationReport {
  case_id: number;
  case_number: string;
  institution_name: string;
  generation_mode: 'llm_gemini' | 'deterministic_fallback';
  findings_covered: number;
  executive_summary: string;
  overall_readiness: 'ready_for_approval' | 'clarification_required' | 'reupload_required';
  action_items: RemediationActionItem[];
  applicant_deficiency_letter: string;
}

const API_BASE = '/api';

async function request<T>(endpoint: string, options?: RequestInit): Promise<T> {
  const token = localStorage.getItem('token');
  const headers: Record<string, string> = {
    ...(options?.headers as Record<string, string> || {}),
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  const res = await fetch(`${API_BASE}${endpoint}`, {
    ...options,
    headers,
  });

  if (!res.ok) {
    let errMessage = `HTTP error ${res.status}`;
    try {
      const errJson = await res.json();
      if (errJson?.error?.message) {
        errMessage = errJson.error.message;
      }
    } catch {}
    throw new Error(errMessage);
  }

  const json: ApiResponse<T> = await res.json();
  if (json.error) {
    throw new Error(json.error.message);
  }
  return json.data as T;
}

export const api = {
  // Auth
  login: async (email: string, password: string) => {
    const res = await request<{
      access_token: string;
      token_type: string;
      role: string;
      full_name: string;
      user_id: number;
    }>('/auth/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, password }),
    });
    if (res?.access_token) {
      localStorage.setItem('token', res.access_token);
    }
    return res;
  },

  // Cases
  getCases: (options?: {
    assignedToMe?: boolean;
    sortBy?: 'created_desc' | 'priority' | 'sla_urgency';
  }) => {
    const params = new URLSearchParams();
    if (options?.assignedToMe) params.set('assigned_to_me', 'true');
    if (options?.sortBy) params.set('sort_by', options.sortBy);
    const qs = params.toString();
    return request<Case[]>(`/cases${qs ? `?${qs}` : ''}`);
  },
  getReviewers: () => request<UserSummary[]>('/cases/reviewers'),
  getCase: (id: number) => request<Case>(`/cases/${id}`),
  createCase: (payload: { case_number: string; title: string; institution_name: string; review_date?: string }) =>
    request<Case>('/cases', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  updateCase: (
    id: number,
    payload: {
      title?: string;
      institution_name?: string;
      status?: string;
      review_date?: string;
      assigned_to_id?: number | null;
    },
  ) =>
    request<Case>(`/cases/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  // Documents
  getDocuments: (caseId: number) => request<DocumentItem[]>(`/cases/${caseId}/documents`),
  getDocumentPage: (docId: number, pageNum: number) => request<DocumentPage>(`/documents/${docId}/pages/${pageNum}`),
  uploadDocument: (caseId: number, file: File, docType: string = 'general', useVlm?: boolean) => {
    const formData = new FormData();
    formData.append('file', file);
    formData.append('doc_type', docType);
    if (useVlm !== undefined) {
      formData.append('use_vlm', String(useVlm));
    }
    return request<DocumentItem>(`/cases/${caseId}/documents`, {
      method: 'POST',
      body: formData,
    });
  },
  reprocessDocument: (docId: number, useVlm?: boolean) => {
    const query = useVlm !== undefined ? `?use_vlm=${useVlm}` : '';
    return request<DocumentItem>(`/documents/${docId}/reprocess${query}`, {
      method: 'POST',
    });
  },
  verifyDocumentIntegrity: (docId: number) =>
    request<DocumentItem>(`/documents/${docId}/verify-integrity`, {
      method: 'POST',
    }),
  uploadDocumentsBulk: (
    caseId: number,
    files: File[],
    docType: string = 'general',
    useVlm?: boolean,
    runAnalysis: boolean = true,
  ) => {
    const formData = new FormData();
    for (const f of files) {
      formData.append('files', f);
    }
    formData.append('doc_type', docType);
    formData.append('run_analysis', String(runAnalysis));
    if (useVlm !== undefined) {
      formData.append('use_vlm', String(useVlm));
    }
    return request<ProcessingJob>(`/cases/${caseId}/documents/bulk`, {
      method: 'POST',
      body: formData,
    });
  },
  getJobs: (caseId?: number, activeOnly: boolean = false) => {
    const params = new URLSearchParams();
    if (caseId !== undefined) params.set('case_id', String(caseId));
    if (activeOnly) params.set('active_only', 'true');
    const qs = params.toString();
    return request<ProcessingJob[]>(`/jobs${qs ? `?${qs}` : ''}`);
  },
  getJob: (jobId: number) => request<ProcessingJob>(`/jobs/${jobId}`),

  // Analysis & Findings
  analyzeCase: (caseId: number) => request<any>(`/cases/${caseId}/analyze`, { method: 'POST' }),
  simulateCase: (
    caseId: number,
    payload: {
      enabled_rule_codes: string[];
      excluded_document_ids: number[];
      review_date?: string;
      field_overrides: Array<{ field_id: number; raw_value: string }>;
    },
  ) =>
    request<ScenarioSimulation>(`/cases/${caseId}/simulate`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  reproduceRun: (runId: number) => request<any>(`/runs/${runId}/reproduce`, { method: 'POST' }),
  getFindings: (caseId: number) => request<Finding[]>(`/cases/${caseId}/findings`),
  reviewFinding: (findingId: number, decision: string, comment: string) =>
    request<Finding>(`/findings/${findingId}/review`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ decision, comment }),
    }),

  // Fields
  getFields: (caseId: number) => request<ExtractedField[]>(`/cases/${caseId}/fields`),
  correctField: (fieldId: number, correctedValue: string, reason?: string) =>
    request<ExtractedField>(`/fields/${fieldId}/correct`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ corrected_value: correctedValue, reason }),
    }),

  // Graph
  getCaseGraph: (caseId: number) => request<CaseEvidenceGraph>(`/cases/${caseId}/graph`),

  // Audit
  getCaseAudit: (caseId: number) => request<AuditEvent[]>(`/cases/${caseId}/audit`),

  // Benchmark
  runBenchmark: () => request<BenchmarkRun>('/benchmarks/run', { method: 'POST' }),
  getBenchmarks: () => request<BenchmarkRun[]>('/benchmarks'),

  // Rules
  getRules: () => request<ValidationRule[]>('/rules'),
  createRule: (payload: {
    rule_code: string;
    name: string;
    description: string;
    version?: string;
    is_active?: boolean;
    severity: string;
    parameters: Record<string, any>;
  }) =>
    request<ValidationRule>('/rules', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  importRule: (format: 'json' | 'yaml', content: string, upsert: boolean = true) =>
    request<ValidationRule>('/rules/import', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ format, content, upsert }),
    }),
  exportRule: (id: number, format: 'json' | 'yaml' = 'yaml') =>
    request<{ format: string; content: string }>(`/rules/${id}/export?format=${format}`),
  previewRule: (payload: {
    case_id: number;
    rule_code?: string;
    name?: string;
    description?: string;
    severity: string;
    parameters: Record<string, any>;
  }) =>
    request<RulePreviewResult>('/rules/preview', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  updateRule: (id: number, payload: Partial<ValidationRule>) =>
    request<ValidationRule>(`/rules/${id}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),
  deleteRule: (id: number) =>
    request<{ deleted: boolean; rule_code: string }>(`/rules/${id}`, {
      method: 'DELETE',
    }),

  // Dashboard
  getDashboardSummary: () => request<DashboardSummary>('/dashboard/summary'),
  getGovernanceDashboard: () => request<GovernanceDashboard>('/dashboard/governance'),

  // Remediation & Explainability
  generateCaseRemediation: (caseId: number, useLlm: boolean = true) =>
    request<RemediationReport>(`/cases/${caseId}/remediation-report?use_llm=${useLlm}`, {
      method: 'POST',
    }),
  generateFindingRemediation: (findingId: number, useLlm: boolean = true) =>
    request<RemediationReport>(`/findings/${findingId}/remediation?use_llm=${useLlm}`, {
      method: 'POST',
    }),
};
