import React, { useState } from 'react';
import { api, Finding, EvidenceItem, RemediationReport } from '../api/client';
import { StatusBadge } from './StatusBadge';
import {
  FileText,
  ArrowRightLeft,
  ShieldCheck,
  CheckCircle2,
  XCircle,
  AlertCircle,
  Sparkles,
  ZoomIn,
  ZoomOut,
  Crosshair,
} from 'lucide-react';

interface EvidenceLensProps {
  finding: Finding;
  onReview: (decision: string, comment: string) => Promise<void>;
}

const METHOD_LABELS: Record<string, { label: string; badgeClass: string }> = {
  layout_table_kv: {
    label: 'Layout Table/KV',
    badgeClass: 'bg-indigo-50 text-indigo-700 border-indigo-200',
  },
  vlm_gemini_anchored: {
    label: 'Gemini VLM (Anchored)',
    badgeClass: 'bg-violet-50 text-violet-700 border-violet-200',
  },
  vlm_gemini: {
    label: 'Gemini VLM (Visual)',
    badgeClass: 'bg-purple-50 text-purple-700 border-purple-200',
  },
  layoutlmv3: {
    label: 'LayoutLMv3 QA',
    badgeClass: 'bg-cyan-50 text-cyan-700 border-cyan-200',
  },
  regex_heuristic: {
    label: 'Regex + Span BBox',
    badgeClass: 'bg-slate-100 text-slate-700 border-slate-200',
  },
};

interface DocumentEvidencePaneProps {
  evidence: EvidenceItem;
  claimTag: 'CLAIM A' | 'CLAIM B';
  tone: 'rose' | 'amber';
}

const DocumentEvidencePane: React.FC<DocumentEvidencePaneProps> = ({
  evidence,
  claimTag,
  tone,
}) => {
  const [zoomToRegion, setZoomToRegion] = useState(false);

  const bbox = evidence.bbox;
  const hasValidBbox =
    bbox !== undefined &&
    bbox !== null &&
    bbox.x1 > bbox.x0 &&
    bbox.y1 > bbox.y0;

  const focusX = hasValidBbox ? ((bbox.x0 + bbox.x1) / 2) * 100 : 50;
  const focusY = hasValidBbox ? ((bbox.y0 + bbox.y1) / 2) * 100 : 50;

  const methodInfo = evidence.extraction_method
    ? METHOD_LABELS[evidence.extraction_method] ?? {
        label: evidence.extraction_method,
        badgeClass: 'bg-slate-100 text-slate-700 border-slate-200',
      }
    : null;

  const borderColor = tone === 'rose' ? 'border-rose-500 bg-rose-500/15' : 'border-amber-500 bg-amber-500/15';
  const tagBg = tone === 'rose' ? 'bg-rose-600' : 'bg-amber-600';
  const iconColor = tone === 'rose' ? 'text-blue-600' : 'text-amber-600';

  return (
    <div className="bg-white rounded-lg border border-slate-200 p-3 shadow-sm flex flex-col">
      <div className="flex items-center justify-between gap-2 pb-2 mb-2 border-b border-slate-100 text-xs">
        <span className="font-semibold text-slate-700 flex items-center gap-1.5 min-w-0 truncate">
          <FileText size={14} className={`${iconColor} shrink-0`} />
          <span className="truncate">{evidence.document_name}</span>
        </span>
        <div className="flex items-center gap-2 shrink-0">
          {hasValidBbox && (
            <button
              type="button"
              onClick={() => setZoomToRegion((z) => !z)}
              className="inline-flex items-center gap-1 px-2 py-0.5 rounded border border-slate-200 bg-slate-50 hover:bg-slate-100 text-[10px] font-semibold text-slate-700 transition"
              title={zoomToRegion ? 'Reset full-page view' : 'Zoom into highlighted region'}
            >
              {zoomToRegion ? <ZoomOut size={11} /> : <ZoomIn size={11} />}
              {zoomToRegion ? '1x Page' : 'Zoom Region'}
            </button>
          )}
          <span className="text-slate-500 font-mono">Page {evidence.page_number}</span>
        </div>
      </div>

      {/* Tight relative wrapper sized exactly to rendered page image so % bbox coords align 1:1 */}
      <div className="relative bg-slate-100 rounded border border-slate-200 h-80 overflow-hidden flex items-center justify-center">
        <div
          className="relative inline-block transition-transform duration-300 ease-out"
          style={
            zoomToRegion && hasValidBbox
              ? {
                  transform: 'scale(2.1)',
                  transformOrigin: `${focusX}% ${focusY}%`,
                }
              : undefined
          }
        >
          <img
            src={`/api/documents/${evidence.document_id}/pages/${evidence.page_number}/image`}
            alt={`Document ${claimTag}`}
            className="block max-h-80 w-auto max-w-full select-none"
            onError={(e) => {
              (e.target as HTMLElement).style.display = 'none';
            }}
          />

          {hasValidBbox && bbox && (
            <div
              className={`absolute border-2 ${borderColor} pulsing-highlight pointer-events-none rounded-sm`}
              style={{
                left: `${bbox.x0 * 100}%`,
                top: `${bbox.y0 * 100}%`,
                width: `${(bbox.x1 - bbox.x0) * 100}%`,
                height: `${(bbox.y1 - bbox.y0) * 100}%`,
              }}
            >
              <span
                className={`absolute -top-5 left-0 text-[10px] ${tagBg} text-white px-1.5 py-0.5 rounded font-mono shadow whitespace-nowrap`}
              >
                {claimTag}
              </span>
            </div>
          )}
        </div>
      </div>

      <div className="mt-2 text-xs bg-slate-50 p-2.5 rounded border border-slate-200 space-y-1">
        <div className="flex flex-wrap items-center justify-between gap-1">
          <span className="text-slate-500 font-medium">Extracted Claim ({evidence.field_key}):</span>
          <div className="flex items-center gap-1.5">
            {methodInfo && (
              <span className={`px-1.5 py-0.5 rounded border text-[10px] font-semibold ${methodInfo.badgeClass}`}>
                {methodInfo.label}
              </span>
            )}
            {typeof evidence.confidence === 'number' && (
              <span className="font-mono text-[10px] text-slate-600 bg-white px-1.5 py-0.5 rounded border border-slate-200">
                conf {evidence.confidence.toFixed(2)}
              </span>
            )}
          </div>
        </div>
        <div className="font-bold text-slate-900 text-sm font-mono break-words">
          "{evidence.raw_value}"
        </div>
        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-slate-500">
          {evidence.normalized_value && evidence.normalized_value !== evidence.raw_value ? (
            <span>
              Normalized: <span className="font-mono text-slate-700">{evidence.normalized_value}</span>
            </span>
          ) : (
            <span />
          )}
          {hasValidBbox && bbox ? (
            <span className="font-mono text-[10px] text-slate-400 inline-flex items-center gap-1">
              <Crosshair size={10} />
              [{bbox.x0.toFixed(2)}, {bbox.y0.toFixed(2)}, {bbox.x1.toFixed(2)}, {bbox.y1.toFixed(2)}]
            </span>
          ) : (
            <span className="text-[10px] text-amber-600 font-medium">No bounding box anchored</span>
          )}
        </div>
      </div>
    </div>
  );
};

export const EvidenceLens: React.FC<EvidenceLensProps> = ({ finding, onReview }) => {
  const [comment, setComment] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [clarificationDraft, setClarificationDraft] = useState<string | null>(null);
  const [findingRemediation, setFindingRemediation] = useState<RemediationReport | null>(null);
  const [generatingRemediation, setGeneratingRemediation] = useState(false);

  const evA = finding.evidence_items[0];
  const evB = finding.evidence_items[1] || finding.evidence_items[0];

  const handleAction = async (decision: string) => {
    if (!comment.trim()) {
      alert('A review comment is mandatory to maintain the immutable audit trail.');
      return;
    }
    setSubmitting(true);
    try {
      await onReview(decision, comment);
      setComment('');
    } finally {
      setSubmitting(false);
    }
  };

  const generateClarificationDraft = async () => {
    setGeneratingRemediation(true);
    try {
      const report = await api.generateFindingRemediation(finding.id, true);
      setFindingRemediation(report);
      setClarificationDraft(report.applicant_deficiency_letter);
    } catch {
      const fallbackText = `To,\nThe Authorized Representative,\nReference: Application Inconsistency Scrutiny - Rule [${finding.rule_code} v${finding.rule_version}]\n\nDuring routine automated validation of your application documents, the following discrepancy was noted:\n\n• Discrepancy: ${finding.title}\n• Details: ${finding.explanation}\n• Source Evidence 1: ${evA.document_name} (Page ${evA.page_number}) indicates "${evA.raw_value}".\n${evB !== evA ? `• Source Evidence 2: ${evB.document_name} (Page ${evB.page_number}) indicates "${evB.raw_value}".\n` : ''}\nPlease provide necessary documentary clarification or amended certificates within 7 working days to resume institutional processing.\n\nOffice of Verification Scrutiny\nGovernment Application Scrutiny Directorate`;
      setClarificationDraft(fallbackText);
    } finally {
      setGeneratingRemediation(false);
    }
  };

  return (
    <div className="bg-white rounded-xl shadow-md border border-slate-200 overflow-hidden">
      {/* Header Bar */}
      <div className="bg-slate-900 text-white p-4 flex flex-wrap items-center justify-between gap-4 border-b border-slate-800">
        <div>
          <div className="flex items-center gap-3">
            <span className="font-mono text-xs px-2.5 py-1 bg-blue-950 text-blue-300 rounded border border-blue-800">
              {finding.rule_code} v{finding.rule_version}
            </span>
            <StatusBadge status={finding.severity} size="sm" />
            <StatusBadge status="Potential inconsistency" size="sm" />
          </div>
          <h2 className="text-lg font-bold mt-1 text-slate-50">{finding.title}</h2>
        </div>

        <div className="flex items-center gap-2">
          <button
            onClick={generateClarificationDraft}
            disabled={generatingRemediation}
            className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium rounded-lg bg-slate-800 hover:bg-slate-700 text-slate-200 border border-slate-700 transition disabled:opacity-50"
          >
            <Sparkles size={14} className="text-amber-400" />
            {generatingRemediation ? 'Generating...' : 'Generate Remediation & Letter'}
          </button>
        </div>
      </div>

      {/* Signature Split View: Evidence Lens */}
      <div className="p-4 bg-slate-100 border-b border-slate-200">
        <div className="flex items-center justify-between mb-3">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-500 flex items-center gap-1.5">
            <ArrowRightLeft size={14} className="text-blue-600" />
            Evidence Lens: Anchored Bounding Box Comparison
          </span>
          <span className="text-xs text-slate-500">
            Current Review Status: <span className="font-semibold text-slate-700 uppercase">{finding.reviewer_status}</span>
          </span>
        </div>

        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 relative">
          {/* Connecting bridge badge */}
          <div className="hidden md:flex absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 z-20 bg-rose-600 text-white rounded-full p-2.5 shadow-lg border-2 border-white items-center justify-center">
            <ArrowRightLeft size={18} />
          </div>

          <DocumentEvidencePane evidence={evA} claimTag="CLAIM A" tone="rose" />
          <DocumentEvidencePane evidence={evB} claimTag="CLAIM B" tone="amber" />
        </div>
      </div>

      {/* Docked Rule Explanation & Officer Review Decision */}
      <div className="p-4 bg-white grid grid-cols-1 lg:grid-cols-3 gap-6">
        {/* Left 2 Cols: Explanation & Uncertainty Note */}
        <div className="lg:col-span-2 space-y-3">
          <div>
            <h3 className="text-xs font-semibold text-slate-500 uppercase tracking-wider">
              Rule Execution Analysis
            </h3>
            <p className="text-sm text-slate-800 font-medium mt-1 leading-relaxed">
              {finding.explanation}
            </p>
          </div>

          <div className="bg-amber-50/70 border border-amber-200 rounded-lg p-3 text-xs text-amber-900 flex items-start gap-2.5">
            <AlertCircle size={16} className="text-amber-600 shrink-0 mt-0.5" />
            <div>
              <span className="font-semibold">Uncertainty Note: </span>
              {finding.uncertainty_note || 'Potential inconsistency; reviewer confirmation is required. Automated system never accuses.'}
            </div>
          </div>

          {clarificationDraft && (
            <div className="mt-3 p-3 bg-blue-50 border border-blue-200 rounded-lg space-y-2">
              <div className="flex items-center justify-between text-xs font-bold text-blue-900">
                <span>
                  Plain-English Remediation & Deficiency Notice
                  {findingRemediation && (
                    <span className="ml-2 font-mono text-[10px] px-1.5 py-0.5 rounded bg-blue-100 text-blue-700">
                      {findingRemediation.generation_mode === 'llm_gemini'
                        ? 'Gemini LLM'
                        : 'Deterministic Plain-English'}
                    </span>
                  )}
                </span>
                <button
                  onClick={() => navigator.clipboard.writeText(clarificationDraft)}
                  className="text-blue-600 hover:underline"
                >
                  Copy to Clipboard
                </button>
              </div>
              {findingRemediation?.action_items?.[0] && (
                <div className="text-[11px] bg-white border border-blue-200 rounded p-2 text-slate-700">
                  <span className="font-bold text-slate-900">
                    Target Document: {findingRemediation.action_items[0].target_document_name} —{' '}
                  </span>
                  {findingRemediation.action_items[0].exact_fix_instructions}
                </div>
              )}
              <textarea
                value={clarificationDraft}
                onChange={(e) => setClarificationDraft(e.target.value)}
                rows={6}
                className="w-full text-xs font-mono p-2 border border-blue-300 rounded bg-white text-slate-800"
              />
            </div>
          )}
        </div>

        {/* Right Col: Human Decision Panel */}
        <div className="bg-slate-50 rounded-xl p-4 border border-slate-200 flex flex-col justify-between">
          <div>
            <h3 className="text-xs font-semibold text-slate-600 uppercase tracking-wider flex items-center gap-1.5">
              <ShieldCheck size={14} className="text-blue-700" />
              Human Reviewer Decision
            </h3>
            <p className="text-xs text-slate-500 mt-1">
              Officer review is required to confirm or dismiss. Decisions are permanently audited.
            </p>

            <div className="mt-3">
              <label className="block text-xs font-medium text-slate-700 mb-1">
                Mandatory Review Reason / Comment:
              </label>
              <textarea
                value={comment}
                onChange={(e) => setComment(e.target.value)}
                placeholder="e.g. Confirmed discrepancy between AICTE Approval and Fire NOC..."
                rows={3}
                className="w-full text-xs p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500 focus:border-blue-500 bg-white"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2 mt-4">
            <button
              onClick={() => handleAction('confirmed')}
              disabled={submitting}
              className="flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-semibold rounded-lg bg-rose-600 hover:bg-rose-700 text-white shadow-sm transition disabled:opacity-50"
            >
              <CheckCircle2 size={14} />
              Confirm Discrepancy
            </button>
            <button
              onClick={() => handleAction('dismissed')}
              disabled={submitting}
              className="flex items-center justify-center gap-1.5 px-3 py-2 text-xs font-semibold rounded-lg bg-slate-200 hover:bg-slate-300 text-slate-800 transition disabled:opacity-50"
            >
              <XCircle size={14} />
              Dismiss
            </button>
          </div>
        </div>
      </div>
    </div>
  );
};
