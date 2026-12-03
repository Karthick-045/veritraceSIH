from datetime import date, datetime
from typing import Optional, Any, Generic, TypeVar
from pydantic import BaseModel, Field, EmailStr

T = TypeVar("T")

class ErrorDetail(BaseModel):
    code: str
    message: str

class ApiResponse(BaseModel, Generic[T]):
    data: Optional[T] = None
    error: Optional[ErrorDetail] = None

# Auth
class LoginRequest(BaseModel):
    email: EmailStr
    password: str

class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    full_name: str
    user_id: int

class UserOut(BaseModel):
    id: int
    email: str
    full_name: str
    role: str
    created_at: datetime

    class Config:
        from_attributes = True

# Case
class CaseCreate(BaseModel):
    case_number: str
    title: str
    institution_name: str
    review_date: Optional[datetime] = None

class CaseUpdate(BaseModel):
    title: Optional[str] = None
    institution_name: Optional[str] = None
    status: Optional[str] = None
    review_date: Optional[datetime] = None
    assigned_to_id: Optional[int] = None

class CaseOut(BaseModel):
    id: int
    case_number: str
    title: str
    institution_name: str
    status: str
    review_date: Optional[datetime] = None
    assigned_to_id: Optional[int] = None
    assigned_to_name: Optional[str] = None
    assigned_to_email: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    document_count: Optional[int] = 0
    finding_count: Optional[int] = 0
    pending_findings_count: int = 0
    needs_review_fields_count: int = 0
    highest_severity: Optional[str] = None
    sla_deadline_at: Optional[datetime] = None
    sla_remaining_hours: Optional[float] = None
    sla_status: str = "on_track"  # on_track | at_risk | breached | completed
    priority_score: int = 0

    class Config:
        from_attributes = True

# Documents
class DocumentPageOut(BaseModel):
    page_number: int
    extracted_text: str
    ocr_engine: str
    mean_confidence: float
    layout_data: Optional[Any] = None
    has_image: bool = False

    class Config:
        from_attributes = True

class DocumentOut(BaseModel):
    id: int
    case_id: int
    doc_type: str
    original_filename: str
    mime_type: str
    file_size_bytes: int
    sha256_hash: str
    status: str
    integrity_status: str = "pending"
    integrity_report: Optional[dict[str, Any]] = None
    created_at: datetime

    class Config:
        from_attributes = True

# Extracted Fields
class ExtractedFieldOut(BaseModel):
    id: int
    case_id: int
    document_id: int
    page_number: int
    field_key: str
    raw_value: str
    normalized_value: Optional[str] = None
    confidence: float
    bbox: Optional[dict[str, Any]] = None
    is_ambiguous: bool
    review_status: str
    extraction_method: str
    verbatim_snippet: Optional[str] = None
    document_name: Optional[str] = None

    class Config:
        from_attributes = True

class FieldCorrectionCreate(BaseModel):
    corrected_value: str
    reason: Optional[str] = None

# Analysis & Findings
class EvidenceItemOut(BaseModel):
    id: int
    source_label: str
    document_id: int
    page_number: int
    field_key: str
    raw_value: str
    normalized_value: Optional[str] = None
    bbox: Optional[dict[str, Any]] = None
    document_name: Optional[str] = None
    extraction_method: Optional[str] = None
    confidence: Optional[float] = None

    class Config:
        from_attributes = True

class FindingOut(BaseModel):
    id: int
    case_id: int
    analysis_run_id: Optional[int] = None
    rule_code: str
    rule_version: str
    severity: str
    title: str
    explanation: str
    uncertainty_note: Optional[str] = None
    system_status: str
    reviewer_status: str
    superseded: bool
    created_at: datetime
    evidence_items: list[EvidenceItemOut] = []

    class Config:
        from_attributes = True

class ReviewActionCreate(BaseModel):
    decision: str = Field(..., pattern="^(confirmed|dismissed|needs_more_evidence|resolved)$")
    comment: str = Field(..., min_length=3, description="Mandatory review comment for audit trail")

class AnalysisRunOut(BaseModel):
    id: int
    case_id: int
    input_hash: str
    rule_versions: dict[str, Any]
    status: str
    started_at: datetime
    finished_at: Optional[datetime] = None
    duration_ms: Optional[int] = None

    class Config:
        from_attributes = True

# Audit
class AuditEventOut(BaseModel):
    id: int
    case_id: int
    user_id: Optional[int] = None
    event_type: str
    payload: dict[str, Any]
    created_at: datetime

    class Config:
        from_attributes = True

# Rules
class ValidationRuleOut(BaseModel):
    id: int
    rule_code: str
    name: str
    description: str
    version: str
    is_active: bool
    severity: str
    parameters: Optional[dict[str, Any]] = None
    is_builtin: bool = True

    class Config:
        from_attributes = True

class ValidationRuleCreate(BaseModel):
    rule_code: str = Field(..., pattern=r"^[A-Z][A-Z0-9_]{2,90}$")
    name: str = Field(..., min_length=3, max_length=255)
    description: str = Field(..., min_length=3)
    version: str = Field(default="1.0", max_length=20)
    is_active: bool = True
    severity: str = Field(default="Medium", pattern=r"^(Info|Low|Medium|High|Critical)$")
    parameters: dict[str, Any]

class ValidationRuleUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=3, max_length=255)
    description: Optional[str] = Field(default=None, min_length=3)
    version: Optional[str] = Field(default=None, max_length=20)
    is_active: Optional[bool] = None
    severity: Optional[str] = Field(default=None, pattern=r"^(Info|Low|Medium|High|Critical)$")
    parameters: Optional[dict[str, Any]] = None

class RuleImportRequest(BaseModel):
    format: str = Field(default="yaml", pattern=r"^(json|yaml|yml)$")
    content: str = Field(..., min_length=2)
    upsert: bool = True

class RulePreviewRequest(BaseModel):
    case_id: int
    rule_code: Optional[str] = "PREVIEW_RULE"
    name: Optional[str] = "Preview Rule"
    description: Optional[str] = "Dry-run dynamic rule preview"
    severity: str = Field(default="Medium", pattern=r"^(Info|Low|Medium|High|Critical)$")
    parameters: dict[str, Any]

# Graph
class GraphNode(BaseModel):
    id: str
    type: str  # document | field | finding
    label: str
    data: dict[str, Any]

class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    label: Optional[str] = None
    animated: Optional[bool] = False
    style: Optional[dict[str, Any]] = None

class CaseEvidenceGraphOut(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]

# What-if simulation
class SimulationFieldOverride(BaseModel):
    field_id: int
    raw_value: str = Field(..., min_length=1, max_length=500)

class ScenarioSimulationRequest(BaseModel):
    enabled_rule_codes: Optional[list[str]] = Field(default=None, max_length=20)
    excluded_document_ids: list[int] = Field(default_factory=list, max_length=100)
    review_date: Optional[date] = None
    field_overrides: list[SimulationFieldOverride] = Field(default_factory=list, max_length=100)

class SimulationFindingOut(BaseModel):
    rule_code: str
    title: str
    severity: str
    explanation: str
    evidence: list[dict[str, Any]]

class SimulationResultOut(BaseModel):
    review_date: Optional[date] = None
    included_document_count: int
    enabled_rule_codes: list[str]
    finding_count: int
    findings_by_severity: dict[str, int]
    findings: list[SimulationFindingOut]

class ScenarioSimulationOut(BaseModel):
    baseline: SimulationResultOut
    scenario: SimulationResultOut
    added_findings: list[SimulationFindingOut]
    resolved_findings: list[SimulationFindingOut]

# Benchmarks
class BenchmarkRunOut(BaseModel):
    id: int
    total_cases: int
    precision: float
    recall: float
    f1_score: float
    tp_count: int
    fp_count: int
    fn_count: int
    duration_ms: int
    created_at: datetime
    case_results: list[dict[str, Any]] = []

    class Config:
        from_attributes = True

# Dashboard
class DashboardSummaryOut(BaseModel):
    total_cases: int
    total_documents: int
    findings_by_severity: dict[str, int]
    system_truth_states: dict[str, int]  # Consistent, Potential inconsistency, Needs human review
    recent_activity: list[dict[str, Any]]
    latest_benchmark: Optional[dict[str, Any]] = None
    active_jobs: list[dict[str, Any]] = []


# Async Bulk Processing Jobs
class BulkJobItemOut(BaseModel):
    id: int
    document_id: Optional[int] = None
    filename: str
    doc_type: str
    status: str
    stage_detail: Optional[str] = None
    error_message: Optional[str] = None
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class ProcessingJobOut(BaseModel):
    id: int
    job_key: str
    case_id: int
    case_number: Optional[str] = None
    institution_name: Optional[str] = None
    status: str
    current_stage: str
    total_files: int
    completed_files: int
    failed_files: int
    progress_pct: float
    run_analysis: bool
    use_vlm: Optional[bool] = None
    error_message: Optional[str] = None
    created_at: datetime
    started_at: Optional[datetime] = None
    finished_at: Optional[datetime] = None
    items: list[BulkJobItemOut] = []

    class Config:
        from_attributes = True


# Admin Governance Oversight
class ReviewerTurnaroundMetric(BaseModel):
    user_id: int
    full_name: str
    email: str
    role: str
    assigned_cases: int
    reviewed_cases: int
    decisions_count: int
    confirmed_count: int
    dismissed_count: int
    avg_turnaround_hours: Optional[float] = None
    override_rate_pct: float = 0.0


class RuleTriggerMetric(BaseModel):
    rule_code: str
    rule_name: str
    total_triggers: int
    pending_count: int
    confirmed_count: int
    dismissed_count: int
    override_rate_pct: float = 0.0
    highest_severity: str = "Medium"


class BottleneckCaseItem(BaseModel):
    case_id: int
    case_number: str
    institution_name: str
    status: str
    assigned_to_name: Optional[str] = None
    pending_findings_count: int
    highest_severity: Optional[str] = None
    age_hours: float
    sla_status: str
    sla_remaining_hours: Optional[float] = None
    bottleneck_reason: str


class GovernanceDashboardOut(BaseModel):
    total_decisions: int
    overall_avg_turnaround_hours: Optional[float] = None
    overall_override_rate_pct: float = 0.0
    unassigned_cases_count: int
    high_severity_pending_count: int
    low_confidence_queue_count: int
    sla_at_risk_count: int
    sla_breached_count: int
    status_breakdown: dict[str, int]
    reviewer_turnarounds: list[ReviewerTurnaroundMetric]
    rule_trigger_frequency: list[RuleTriggerMetric]
    top_bottlenecks: list[BottleneckCaseItem]
