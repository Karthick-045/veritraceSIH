import React, { useEffect, useState } from 'react';
import {
  api,
  Case,
  DocumentItem,
  Finding,
  ExtractedField,
  AuditEvent,
  RemediationReport,
  ProcessingJob,
} from '../api/client';
import { EvidenceLens } from '../components/EvidenceLens';
import { CaseEvidenceGraph } from '../components/CaseEvidenceGraph';
import { AuditTimeline } from '../components/AuditTimeline';
import { StatusBadge } from '../components/StatusBadge';
import {
  ArrowLeft,
  Play,
  RotateCcw,
  FileText,
  Layers,
  History,
  Upload,
  CheckCircle2,
  AlertTriangle,
  HelpCircle,
  Database,
  Edit2,
  Sparkles,
  ExternalLink,
} from 'lucide-react';

interface CaseWorkspacePageProps {
  caseId: number;
  onBack: () => void;
}

export const CaseWorkspacePage: React.FC<CaseWorkspacePageProps> = ({ caseId, onBack }) => {
  const [caseObj, setCaseObj] = useState<Case | null>(null);
  const [documents, setDocuments] = useState<DocumentItem[]>([]);
  const [findings, setFindings] = useState<Finding[]>([]);
  const [fields, setFields] = useState<ExtractedField[]>([]);
  const [auditEvents, setAuditEvents] = useState<AuditEvent[]>([]);
  const [loading, setLoading] = useState(true);
  const [analyzing, setAnalyzing] = useState(false);
  const [reproducing, setReproducing] = useState(false);
  const [reproduceResult, setReproduceResult] = useState<any | null>(null);

  // Tabs: lens | remediation | fields | graph | audit | upload
  const [activeTab, setActiveTab] = useState<'lens' | 'remediation' | 'fields' | 'graph' | 'audit' | 'upload'>('lens');
  const [selectedFindingIndex, setSelectedFindingIndex] = useState(0);
  const [remediationReport, setRemediationReport] = useState<RemediationReport | null>(null);
  const [generatingRemediation, setGeneratingRemediation] = useState(false);

  // Field editing state
  const [editingFieldId, setEditingFieldId] = useState<number | null>(null);
  const [correctedValue, setCorrectedValue] = useState('');
  const [correctionReason, setCorrectionReason] = useState('');

  // Upload file state (supports single sync or multi-file async bulk queue)
  const [uploadFiles, setUploadFiles] = useState<File[]>([]);
  const [uploadDocType, setUploadDocType] = useState('general');
  const [uploadUseVlm, setUploadUseVlm] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [activeBulkJob, setActiveBulkJob] = useState<ProcessingJob | null>(null);
  const [reprocessingDocId, setReprocessingDocId] = useState<number | null>(null);
  const [verifyingDocId, setVerifyingDocId] = useState<number | null>(null);

  useEffect(() => {
    loadAllData();
  }, [caseId]);

  useEffect(() => {
    if (!activeBulkJob || !['queued', 'processing'].includes(activeBulkJob.status)) {
      return;
    }
    const timer = window.setInterval(async () => {
      try {
        const updated = await api.getJob(activeBulkJob.id);
        setActiveBulkJob(updated);
        if (!['queued', 'processing'].includes(updated.status)) {
          await loadAllData();
        }
      } catch {
        // Ignore transient poll errors
      }
    }, 1200);
    return () => window.clearInterval(timer);
  }, [activeBulkJob]);

  const loadAllData = async () => {
    try {
      setLoading(true);
      const [cData, docsData, findingsData, fieldsData, auditData] = await Promise.all([
        api.getCase(caseId),
        api.getDocuments(caseId),
        api.getFindings(caseId),
        api.getFields(caseId),
        api.getCaseAudit(caseId),
      ]);
      setCaseObj(cData);
      setDocuments(docsData);
      setFindings(findingsData);
      setFields(fieldsData);
      setAuditEvents(auditData);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  const handleRunAnalysis = async () => {
    try {
      setAnalyzing(true);
      await api.analyzeCase(caseId);
      await loadAllData();
    } catch (err: any) {
      alert(`Analysis failed: ${err.message}`);
    } finally {
      setAnalyzing(false);
    }
  };

  const handleReproduceRun = async () => {
    if (findings.length === 0 || !findings[0].analysis_run_id) {
      alert('Run analysis first to test reproducibility.');
      return;
    }
    try {
      setReproducing(true);
      const res = await api.reproduceRun(findings[0].analysis_run_id);
      setReproduceResult(res);
    } catch (err: any) {
      alert(`Reproduce failed: ${err.message}`);
    } finally {
      setReproducing(false);
    }
  };

  const handleReviewFinding = async (decision: string, comment: string) => {
    if (findings.length === 0) return;
    const currentFinding = findings[selectedFindingIndex];
    try {
      await api.reviewFinding(currentFinding.id, decision, comment);
      await loadAllData();
    } catch (err: any) {
      alert(`Review action failed: ${err.message}`);
    }
  };

  const handleSaveCorrection = async (fieldId: number) => {
    if (!correctedValue.trim()) return;
    try {
      await api.correctField(fieldId, correctedValue.trim(), correctionReason.trim());
      setEditingFieldId(null);
      setCorrectedValue('');
      setCorrectionReason('');
      await loadAllData();
    } catch (err: any) {
      alert(`Correction failed: ${err.message}`);
    }
  };

  const handleUploadDocument = async (e: React.FormEvent) => {
    e.preventDefault();
    if (uploadFiles.length === 0) return;
    try {
      setUploading(true);
      if (uploadFiles.length > 1) {
        const job = await api.uploadDocumentsBulk(
          caseId,
          uploadFiles,
          uploadDocType,
          uploadUseVlm ? true : undefined,
          true,
        );
        setActiveBulkJob(job);
        setUploadFiles([]);
      } else {
        await api.uploadDocument(
          caseId,
          uploadFiles[0],
          uploadDocType,
          uploadUseVlm ? true : undefined,
        );
        setUploadFiles([]);
        await loadAllData();
        alert('Document uploaded and extracted successfully.');
      }
    } catch (err: any) {
      alert(`Upload failed: ${err.message}`);
    } finally {
      setUploading(false);
    }
  };

  const handleQueueBulkUpload = async () => {
    if (uploadFiles.length === 0) return;
    try {
      setUploading(true);
      const job = await api.uploadDocumentsBulk(
        caseId,
        uploadFiles,
        uploadDocType,
        uploadUseVlm ? true : undefined,
        true,
      );
      setActiveBulkJob(job);
      setUploadFiles([]);
    } catch (err: any) {
      alert(`Bulk queue failed: ${err.message}`);
    } finally {
      setUploading(false);
    }
  };

  const handleReprocessDocument = async (docId: number, useVlm?: boolean) => {
    try {
      setReprocessingDocId(docId);
      await api.reprocessDocument(docId, useVlm);
      await loadAllData();
    } catch (err: any) {
      alert(`Re-extraction failed: ${err.message}`);
    } finally {
      setReprocessingDocId(null);
    }
  };

  const handleVerifyIntegrity = async (docId: number) => {
    try {
      setVerifyingDocId(docId);
      await api.verifyDocumentIntegrity(docId);
      await loadAllData();
    } catch (err: any) {
      alert(`Integrity verification failed: ${err.message}`);
    } finally {
      setVerifyingDocId(null);
    }
  };

  const handleGenerateRemediation = async (useLlm: boolean = true) => {
    try {
      setGeneratingRemediation(true);
      setActiveTab('remediation');
      const report = await api.generateCaseRemediation(caseId, useLlm);
      setRemediationReport(report);
    } catch (err: any) {
      alert(`Remediation generation failed: ${err.message}`);
    } finally {
      setGeneratingRemediation(false);
    }
  };

  if (loading || !caseObj) {
    return (
      <div className="p-12 text-center">
        <div className="inline-block animate-spin rounded-full h-8 w-8 border-4 border-blue-600 border-t-transparent"></div>
        <p className="text-xs text-slate-500 mt-2">Loading Case Workspace...</p>
      </div>
    );
  }

  const selectedFinding = findings[selectedFindingIndex];

  return (
    <div className="space-y-6">
      {/* Top Header / Nav */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-5 flex flex-wrap items-center justify-between gap-4">
        <div className="flex items-center gap-3">
          <button
            onClick={onBack}
            className="p-2 hover:bg-slate-100 rounded-lg text-slate-600 transition"
          >
            <ArrowLeft size={18} />
          </button>
          <div>
            <div className="flex items-center gap-2">
              <span className="font-mono text-xs font-bold text-blue-900 bg-blue-50 px-2.5 py-0.5 rounded border border-blue-200">
                {caseObj.case_number}
              </span>
              <StatusBadge status={caseObj.status} size="sm" />
            </div>
            <h1 className="text-lg font-black text-slate-900 mt-0.5">
              {caseObj.institution_name}
            </h1>
            <p className="text-xs text-slate-500">{caseObj.title}</p>
          </div>
        </div>

        {/* Action Controls */}
        <div className="flex flex-wrap items-center gap-2">
          <button
            onClick={() => handleGenerateRemediation(true)}
            disabled={generatingRemediation}
            className="flex items-center gap-1.5 px-3.5 py-2 text-xs font-bold bg-indigo-700 hover:bg-indigo-800 text-white rounded-lg shadow-sm transition disabled:opacity-50"
          >
            <Sparkles size={14} />
            {generatingRemediation ? 'Explaining...' : 'Deficiency Report'}
          </button>

          <button
            onClick={handleRunAnalysis}
            disabled={analyzing}
            className="flex items-center gap-1.5 px-3.5 py-2 text-xs font-bold bg-blue-700 hover:bg-blue-800 text-white rounded-lg shadow-sm transition disabled:opacity-50"
          >
            <Play size={14} fill="currentColor" />
            {analyzing ? 'Evaluating Rules...' : 'Re-Run Rule Engine'}
          </button>

          <button
            onClick={handleReproduceRun}
            disabled={reproducing}
            className="flex items-center gap-1.5 px-3.5 py-2 text-xs font-bold bg-slate-800 hover:bg-slate-700 text-slate-100 rounded-lg shadow-sm transition disabled:opacity-50"
          >
            <RotateCcw size={14} className={reproducing ? 'animate-spin' : ''} />
            Reproduce Run (Proof)
          </button>
        </div>
      </div>

      {/* Reproducibility Proof Modal / Card */}
      {reproduceResult && (
        <div className="bg-emerald-500/10 border-2 border-emerald-500/50 rounded-xl p-4 flex items-center justify-between gap-4">
          <div className="flex items-center gap-3">
            <div className="p-2 bg-emerald-600 text-white rounded-lg">
              <CheckCircle2 size={20} />
            </div>
            <div>
              <div className="text-xs font-mono font-bold text-emerald-900 flex items-center gap-2">
                REPRODUCIBILITY PROOF: IDENTICAL = {reproduceResult.identical ? 'TRUE' : 'FALSE'}
              </div>
              <p className="text-xs text-emerald-800 mt-0.5">
                Input Hash: <span className="font-mono font-semibold">{reproduceResult.input_hash}</span>
              </p>
              <p className="text-[11px] text-emerald-700 mt-0.5">{reproduceResult.message}</p>
            </div>
          </div>
          <button
            onClick={() => setReproduceResult(null)}
            className="text-xs font-bold text-emerald-800 hover:underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {/* Processing Theatre: Honest Pipeline Tracker */}
      <div className="bg-slate-900 text-slate-100 rounded-xl p-4 shadow-sm border border-slate-800">
        <div className="flex items-center justify-between mb-3 text-xs">
          <span className="font-semibold text-slate-300 uppercase tracking-wider text-[11px] flex items-center gap-1.5">
            <Sparkles size={14} className="text-blue-400" />
            Processing Pipeline Live Tracker
          </span>
          <span className="text-slate-400 font-mono text-[11px]">
            {documents.length} Ingested PDFs · {fields.length} Anchored Claims · {findings.length} Findings
          </span>
        </div>

        <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
          <div className="p-2.5 rounded-lg bg-slate-800/80 border border-slate-700 flex items-center gap-2.5">
            <CheckCircle2 size={18} className="text-emerald-400 shrink-0" />
            <div className="text-xs">
              <div className="font-bold text-slate-200">1. Uploaded</div>
              <div className="text-[10px] text-slate-400 font-mono">{documents.length} documents validated</div>
            </div>
          </div>

          <div className="p-2.5 rounded-lg bg-slate-800/80 border border-slate-700 flex items-center gap-2.5">
            <CheckCircle2 size={18} className="text-emerald-400 shrink-0" />
            <div className="text-xs">
              <div className="font-bold text-slate-200">2. Layout Parsed</div>
              <div className="text-[10px] text-slate-400 font-mono">Layout OCR / VLM BBoxes</div>
            </div>
          </div>

          <div className="p-2.5 rounded-lg bg-slate-800/80 border border-slate-700 flex items-center gap-2.5">
            <CheckCircle2 size={18} className="text-emerald-400 shrink-0" />
            <div className="text-xs">
              <div className="font-bold text-slate-200">3. Claims Anchored</div>
              <div className="text-[10px] text-slate-400 font-mono">{fields.length} fields normalized</div>
            </div>
          </div>

          <div className="p-2.5 rounded-lg bg-slate-800/80 border border-slate-700 flex items-center gap-2.5">
            <CheckCircle2 size={18} className="text-emerald-400 shrink-0" />
            <div className="text-xs">
              <div className="font-bold text-slate-200">4. Rules Evaluated</div>
              <div className="text-[10px] text-slate-400 font-mono">5 Versioned Rules Executed</div>
            </div>
          </div>
        </div>
      </div>

      {/* Tabs Navigation */}
      <div className="flex items-center gap-2 border-b border-slate-200 pb-1">
        <button
          onClick={() => setActiveTab('lens')}
          className={`flex items-center gap-1.5 px-4 py-2 text-xs font-bold rounded-lg transition ${
            activeTab === 'lens'
              ? 'bg-blue-700 text-white shadow-sm'
              : 'text-slate-600 hover:bg-slate-100'
          }`}
        >
          <AlertTriangle size={15} />
          Evidence Lens ({findings.length})
        </button>

        <button
          onClick={() => setActiveTab('fields')}
          className={`flex items-center gap-1.5 px-4 py-2 text-xs font-bold rounded-lg transition ${
            activeTab === 'fields'
              ? 'bg-blue-700 text-white shadow-sm'
              : 'text-slate-600 hover:bg-slate-100'
          }`}
        >
          <Database size={15} />
          Extracted Claims ({fields.length})
        </button>

        <button
          onClick={() => setActiveTab('graph')}
          className={`flex items-center gap-1.5 px-4 py-2 text-xs font-bold rounded-lg transition ${
            activeTab === 'graph'
              ? 'bg-blue-700 text-white shadow-sm'
              : 'text-slate-600 hover:bg-slate-100'
          }`}
        >
          <Layers size={15} />
          Case Evidence Graph
        </button>

        <button
          onClick={() => setActiveTab('audit')}
          className={`flex items-center gap-1.5 px-4 py-2 text-xs font-bold rounded-lg transition ${
            activeTab === 'audit'
              ? 'bg-blue-700 text-white shadow-sm'
              : 'text-slate-600 hover:bg-slate-100'
          }`}
        >
          <History size={15} />
          Audit Timeline ({auditEvents.length})
        </button>

        <button
          onClick={() => setActiveTab('upload')}
          className={`flex items-center gap-1.5 px-4 py-2 text-xs font-bold rounded-lg transition ${
            activeTab === 'upload'
              ? 'bg-blue-700 text-white shadow-sm'
              : 'text-slate-600 hover:bg-slate-100'
          }`}
        >
          <Upload size={15} />
          Documents & Upload ({documents.length})
        </button>

        <button
          onClick={() => {
            setActiveTab('remediation');
            if (!remediationReport && !generatingRemediation) {
              void handleGenerateRemediation(true);
            }
          }}
          className={`flex items-center gap-1.5 px-4 py-2 text-xs font-bold rounded-lg transition ${
            activeTab === 'remediation'
              ? 'bg-indigo-700 text-white shadow-sm'
              : 'text-slate-600 hover:bg-slate-100'
          }`}
        >
          <Sparkles size={15} />
          Deficiency Report
        </button>
      </div>

      {/* TAB CONTENT 6: PLAIN-ENGLISH DEFICIENCY & REMEDIATION REPORT */}
      {activeTab === 'remediation' && (
        <div className="space-y-4">
          <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-5 flex flex-wrap items-center justify-between gap-4">
            <div>
              <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
                <Sparkles size={18} className="text-indigo-700" />
                Plain-English Deficiency & Remediation Report
              </h2>
              <p className="text-xs text-slate-500 mt-0.5">
                Translates cross-document conflicts and rule violations into exact document-replacement and value-alignment steps.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <button
                onClick={() => handleGenerateRemediation(true)}
                disabled={generatingRemediation}
                className="px-3.5 py-2 text-xs font-bold bg-indigo-700 hover:bg-indigo-800 text-white rounded-lg transition disabled:opacity-50"
              >
                {generatingRemediation ? 'Generating Report...' : 'Regenerate (LLM / Auto)'}
              </button>
              <button
                onClick={() => handleGenerateRemediation(false)}
                disabled={generatingRemediation}
                className="px-3 py-2 text-xs font-semibold bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg transition disabled:opacity-50"
              >
                Deterministic Only
              </button>
            </div>
          </div>

          {generatingRemediation && !remediationReport ? (
            <div className="bg-white p-12 text-center rounded-xl border border-slate-200 text-xs text-slate-500">
              Synthesizing plain-English deficiency & value-alignment report...
            </div>
          ) : remediationReport ? (
            <div className="space-y-4">
              {/* Executive Summary */}
              <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-5 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <span
                      className={`px-2.5 py-0.5 rounded-full text-xs font-bold border ${
                        remediationReport.overall_readiness === 'ready_for_approval'
                          ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                          : remediationReport.overall_readiness === 'reupload_required'
                          ? 'bg-rose-50 text-rose-700 border-rose-200'
                          : 'bg-amber-50 text-amber-700 border-amber-200'
                      }`}
                    >
                      {remediationReport.overall_readiness.replace(/_/g, ' ').toUpperCase()}
                    </span>
                    <span className="font-mono text-[11px] bg-indigo-50 text-indigo-700 px-2 py-0.5 rounded border border-indigo-200">
                      {remediationReport.generation_mode === 'llm_gemini'
                        ? 'Gemini LLM Grounded'
                        : 'Deterministic Plain-English'}
                    </span>
                  </div>
                  <span className="text-xs text-slate-500 font-mono">
                    {remediationReport.findings_covered} finding(s) covered
                  </span>
                </div>
                <p className="text-sm text-slate-800 leading-relaxed">
                  {remediationReport.executive_summary}
                </p>
              </div>

              {/* Action Items Checklist */}
              {remediationReport.action_items.length > 0 && (
                <div className="space-y-3">
                  {remediationReport.action_items.map((item, idx) => (
                    <div
                      key={`${item.target_document_name}-${idx}`}
                      className="bg-white rounded-xl border border-slate-200 shadow-sm p-5 space-y-3"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <StatusBadge status={item.priority} size="sm" />
                          <span className="text-xs font-bold text-slate-900 flex items-center gap-1.5">
                            <FileText size={14} className="text-blue-700" />
                            Target Document: {item.target_document_name}
                          </span>
                        </div>
                        <span className="font-mono text-[10px] uppercase px-2 py-0.5 rounded bg-slate-100 text-slate-700 border border-slate-200">
                          {item.recommended_action.replace(/_/g, ' ')}
                        </span>
                      </div>

                      <div className="text-xs text-slate-700 space-y-1">
                        <p>
                          <span className="font-semibold text-slate-900">Issue: </span>
                          {item.plain_english_issue}
                        </p>
                        <p className="bg-blue-50/70 border border-blue-100 rounded-lg p-2.5 text-slate-800">
                          <span className="font-bold text-blue-900">Exact Remediation: </span>
                          {item.exact_fix_instructions}
                        </p>
                      </div>

                      {item.values_to_align.length > 0 && (
                        <div className="overflow-x-auto">
                          <table className="w-full text-xs text-left border border-slate-200 rounded-lg overflow-hidden">
                            <thead className="bg-slate-50 text-slate-600 text-[11px] uppercase">
                              <tr>
                                <th className="py-1.5 px-3">Field</th>
                                <th className="py-1.5 px-3">Current Value</th>
                                <th className="py-1.5 px-3">Must Align With</th>
                                <th className="py-1.5 px-3">Reference Source</th>
                              </tr>
                            </thead>
                            <tbody className="divide-y divide-slate-100 font-mono">
                              {item.values_to_align.map((v, vIdx) => (
                                <tr key={vIdx}>
                                  <td className="py-1.5 px-3 font-semibold text-slate-800">
                                    {v.field_key}
                                  </td>
                                  <td className="py-1.5 px-3 text-rose-700">{v.current_value}</td>
                                  <td className="py-1.5 px-3 text-emerald-700 font-semibold">
                                    {v.target_value}
                                  </td>
                                  <td className="py-1.5 px-3 text-slate-500">{v.source_document}</td>
                                </tr>
                              ))}
                            </tbody>
                          </table>
                        </div>
                      )}
                    </div>
                  ))}
                </div>
              )}

              {/* Ready-to-send Institutional Deficiency Letter */}
              <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-5 space-y-2">
                <div className="flex items-center justify-between">
                  <h3 className="text-xs font-bold text-slate-800 uppercase tracking-wider">
                    Institutional Deficiency & Remediation Notice
                  </h3>
                  <button
                    onClick={() =>
                      navigator.clipboard.writeText(remediationReport.applicant_deficiency_letter)
                    }
                    className="text-xs font-bold text-blue-700 hover:underline"
                  >
                    Copy Notice to Clipboard
                  </button>
                </div>
                <textarea
                  readOnly
                  rows={12}
                  value={remediationReport.applicant_deficiency_letter}
                  className="w-full text-xs font-mono p-3 bg-slate-50 border border-slate-200 rounded-lg text-slate-800"
                />
              </div>
            </div>
          ) : null}
        </div>
      )}

      {/* TAB CONTENT 1: EVIDENCE LENS */}
      {activeTab === 'lens' && (
        <div className="space-y-4">
          {findings.length === 0 ? (
            <div className="bg-white p-12 text-center rounded-xl border border-slate-200">
              <CheckCircle2 size={40} className="mx-auto text-emerald-500 mb-2" />
              <h3 className="text-base font-bold text-slate-800">
                No Inconsistencies Detected within Checked Rules
              </h3>
              <p className="text-xs text-slate-500 mt-1 max-w-md mx-auto">
                All extracted claims satisfy the enabled validation rules. Note: this applies only to verified rules and does not claim official production certification.
              </p>
            </div>
          ) : (
            <div className="grid grid-cols-1 lg:grid-cols-4 gap-6">
              {/* Finding Selector Sidebar */}
              <div className="lg:col-span-1 space-y-2">
                <span className="text-xs font-bold text-slate-500 uppercase tracking-wider block mb-2">
                  Flagged Inconsistencies ({findings.length})
                </span>

                {findings.map((f, idx) => (
                  <div
                    key={f.id}
                    onClick={() => setSelectedFindingIndex(idx)}
                    className={`p-3 rounded-xl border text-xs cursor-pointer transition ${
                      selectedFindingIndex === idx
                        ? 'border-blue-600 bg-blue-50/70 shadow-sm ring-2 ring-blue-500/20'
                        : 'border-slate-200 bg-white hover:border-blue-200'
                    }`}
                  >
                    <div className="flex items-center justify-between gap-1 mb-1">
                      <span className="font-mono text-[10px] text-blue-800 font-bold">
                        {f.rule_code}
                      </span>
                      <StatusBadge status={f.severity} size="sm" />
                    </div>
                    <div className="font-bold text-slate-900 line-clamp-1">{f.title}</div>
                    <div className="text-[11px] text-slate-500 mt-1 flex items-center justify-between">
                      <span>Status: {f.reviewer_status}</span>
                      <span className="text-blue-600 font-semibold">View Lens →</span>
                    </div>
                  </div>
                ))}
              </div>

              {/* Signature Screen: Evidence Lens */}
              <div className="lg:col-span-3">
                {selectedFinding && (
                  <EvidenceLens
                    finding={selectedFinding}
                    onReview={handleReviewFinding}
                  />
                )}
              </div>
            </div>
          )}
        </div>
      )}

      {/* TAB CONTENT 2: ANCHORED CLAIMS & PROVENANCE CORRECTIONS */}
      {activeTab === 'fields' && (
        <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-6 space-y-4">
          <div className="flex items-center justify-between pb-3 border-b border-slate-100">
            <div>
              <h3 className="text-base font-bold text-slate-900">
                Anchored Claims & Provenance Normalization
              </h3>
              <p className="text-xs text-slate-500 mt-0.5">
                Raw verbatim extraction displayed side-by-side with normalized values. Reviewers can correct values while preserving original raw values.
              </p>
            </div>
          </div>

          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 text-slate-600 font-semibold border-b border-slate-200 uppercase text-[11px]">
                <tr>
                  <th className="py-2.5 px-4">Field Key</th>
                  <th className="py-2.5 px-4">Document / Page</th>
                  <th className="py-2.5 px-4">Raw Extracted Value</th>
                  <th className="py-2.5 px-4">Normalized Value</th>
                  <th className="py-2.5 px-4 text-center">Extractor</th>
                  <th className="py-2.5 px-4 text-center">Confidence</th>
                  <th className="py-2.5 px-4 text-center">Status</th>
                  <th className="py-2.5 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {fields.map((f) => (
                  <tr key={f.id} className="hover:bg-slate-50">
                    <td className="py-2.5 px-4 font-mono font-bold text-slate-800">
                      {f.field_key}
                    </td>
                    <td className="py-2.5 px-4 text-slate-600">
                      {f.document_name || `Doc #${f.document_id}`} (P.{f.page_number})
                    </td>
                    <td className="py-2.5 px-4 font-mono text-slate-900 font-medium">
                      "{f.raw_value}"
                    </td>
                    <td className="py-2.5 px-4 font-mono text-blue-700">
                      {f.normalized_value || <span className="italic text-slate-400">None</span>}
                    </td>
                    <td className="py-2.5 px-4 text-center">
                      <span className="font-mono text-[10px] px-2 py-0.5 rounded bg-indigo-50 text-indigo-700 border border-indigo-200">
                        {f.extraction_method}
                      </span>
                    </td>
                    <td className="py-2.5 px-4 text-center">
                      <span className="font-mono text-xs px-2 py-0.5 rounded bg-slate-100">
                        {f.confidence.toFixed(2)}
                      </span>
                    </td>
                    <td className="py-2.5 px-4 text-center">
                      {f.is_ambiguous ? (
                        <span className="px-2 py-0.5 rounded-full bg-blue-50 text-blue-700 border border-blue-200 text-[10px] font-bold">
                          Ambiguous Date
                        </span>
                      ) : f.review_status === 'corrected' ? (
                        <span className="px-2 py-0.5 rounded-full bg-purple-50 text-purple-700 border border-purple-200 text-[10px] font-bold">
                          Corrected
                        </span>
                      ) : (
                        <span className="px-2 py-0.5 rounded-full bg-emerald-50 text-emerald-700 text-[10px] font-medium">
                          Extracted
                        </span>
                      )}
                    </td>
                    <td className="py-2.5 px-4 text-right">
                      <button
                        onClick={() => {
                          setEditingFieldId(f.id);
                          setCorrectedValue(f.raw_value);
                        }}
                        className="p-1 hover:bg-slate-200 rounded text-slate-600 transition"
                        title="Correct OCR Value"
                      >
                        <Edit2 size={14} />
                      </button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          {/* Edit Modal */}
          {editingFieldId && (
            <div className="fixed inset-0 z-50 bg-slate-950/60 backdrop-blur-sm flex items-center justify-center p-4">
              <div className="bg-white rounded-xl shadow-xl max-w-sm w-full p-5 space-y-3">
                <h4 className="text-sm font-bold text-slate-900">
                  Reviewer Correction with Provenance
                </h4>
                <p className="text-xs text-slate-500">
                  Original raw value is permanently preserved in the audit database.
                </p>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Corrected Value:
                  </label>
                  <input
                    type="text"
                    value={correctedValue}
                    onChange={(e) => setCorrectedValue(e.target.value)}
                    className="w-full text-xs p-2.5 border border-slate-300 rounded-lg font-mono focus:ring-2 focus:ring-blue-500"
                  />
                </div>

                <div>
                  <label className="block text-xs font-semibold text-slate-700 mb-1">
                    Reason for Correction:
                  </label>
                  <input
                    type="text"
                    placeholder="e.g. OCR misread digit '1' as 'I'"
                    value={correctionReason}
                    onChange={(e) => setCorrectionReason(e.target.value)}
                    className="w-full text-xs p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500"
                  />
                </div>

                <div className="flex items-center justify-end gap-2 pt-2">
                  <button
                    onClick={() => setEditingFieldId(null)}
                    className="px-3 py-1.5 text-xs text-slate-600 hover:bg-slate-100 rounded"
                  >
                    Cancel
                  </button>
                  <button
                    onClick={() => handleSaveCorrection(editingFieldId)}
                    className="px-3 py-1.5 text-xs font-bold bg-blue-700 hover:bg-blue-800 text-white rounded"
                  >
                    Save & Re-Normalize
                  </button>
                </div>
              </div>
            </div>
          )}
        </div>
      )}

      {/* TAB CONTENT 3: EVIDENCE GRAPH */}
      {activeTab === 'graph' && <CaseEvidenceGraph caseId={caseId} />}

      {/* TAB CONTENT 4: AUDIT TIMELINE */}
      {activeTab === 'audit' && <AuditTimeline events={auditEvents} />}

      {/* TAB CONTENT 5: DOCUMENTS & UPLOAD */}
      {activeTab === 'upload' && (
        <div className="space-y-6">
          <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-6 space-y-4">
            <div>
              <h3 className="text-sm font-bold text-slate-900 uppercase tracking-wider mb-1">
                Upload PDFs to Bundle (Single or Async Bulk Queue)
              </h3>
              <p className="text-xs text-slate-500">
                Select one file for immediate extraction or multiple PDFs to queue concurrent background extraction, tamper verification, and rule evaluation.
              </p>
            </div>

            <form onSubmit={handleUploadDocument} className="flex flex-wrap items-center gap-4">
              <input
                type="file"
                multiple
                accept=".pdf,image/png,image/jpeg"
                onChange={(e) => setUploadFiles(Array.from(e.target.files || []))}
                className="text-xs text-slate-600 file:mr-3 file:py-2 file:px-4 file:rounded-lg file:border-0 file:text-xs file:font-semibold file:bg-blue-50 file:text-blue-700 hover:file:bg-blue-100"
              />

              <select
                value={uploadDocType}
                onChange={(e) => setUploadDocType(e.target.value)}
                className="text-xs p-2 border border-slate-300 rounded-lg bg-white"
              >
                <option value="aicte_approval">AICTE Approval Letter</option>
                <option value="land_certificate">Land Certificate</option>
                <option value="fire_safety_noc">Fire Safety Clearance NOC</option>
                <option value="building_plan">Building Safety Plan</option>
                <option value="general">General Statutory Document</option>
              </select>

              <label className="inline-flex items-center gap-1.5 text-xs text-slate-700 cursor-pointer">
                <input
                  type="checkbox"
                  checked={uploadUseVlm}
                  onChange={(e) => setUploadUseVlm(e.target.checked)}
                  className="rounded border-slate-300 text-blue-700 focus:ring-blue-500"
                />
                Force VLM Extraction
              </label>

              <button
                type="submit"
                disabled={uploadFiles.length === 0 || uploading}
                className="px-4 py-2 bg-blue-700 hover:bg-blue-800 text-white text-xs font-bold rounded-lg transition disabled:opacity-50"
              >
                {uploading
                  ? 'Uploading...'
                  : uploadFiles.length > 1
                  ? `Queue ${uploadFiles.length} PDFs Async`
                  : 'Upload & Extract'}
              </button>

              {uploadFiles.length === 1 && (
                <button
                  type="button"
                  onClick={handleQueueBulkUpload}
                  disabled={uploading}
                  className="px-3.5 py-2 bg-indigo-50 hover:bg-indigo-100 text-indigo-800 border border-indigo-200 text-xs font-bold rounded-lg transition disabled:opacity-50"
                >
                  Queue Async Job
                </button>
              )}
            </form>

            {activeBulkJob && (
              <div className="p-4 rounded-xl border border-indigo-200 bg-indigo-50/60 space-y-2">
                <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                  <span className="font-mono font-bold text-indigo-900">
                    Bulk Job JOB-{activeBulkJob.job_key} ({activeBulkJob.status})
                  </span>
                  <span className="font-mono font-semibold text-indigo-700">
                    {activeBulkJob.completed_files + activeBulkJob.failed_files}/
                    {activeBulkJob.total_files} files · {activeBulkJob.progress_pct.toFixed(0)}% (
                    {activeBulkJob.current_stage})
                  </span>
                </div>
                <div className="w-full h-2 bg-indigo-100 rounded-full overflow-hidden">
                  <div
                    className="h-full bg-indigo-600 transition-all duration-300"
                    style={{ width: `${Math.max(4, activeBulkJob.progress_pct)}%` }}
                  />
                </div>
                <div className="flex flex-wrap gap-1.5">
                  {activeBulkJob.items.map((item) => (
                    <span
                      key={item.id}
                      className="text-[10px] font-mono px-2 py-0.5 rounded bg-white border border-indigo-200 text-slate-700"
                    >
                      {item.filename}: {item.status}
                    </span>
                  ))}
                </div>
              </div>
            )}
          </div>

          <div className="bg-white rounded-xl border border-slate-200 shadow-sm p-6">
            <h3 className="text-sm font-bold text-slate-900 uppercase tracking-wider mb-4">
              Current Documents in Case Bundle ({documents.length})
            </h3>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-4">
              {documents.map((doc) => (
                <div key={doc.id} className="p-4 rounded-xl border border-slate-200 bg-slate-50 flex flex-col justify-between">
                  <div>
                    <div className="flex items-center justify-between text-xs mb-1">
                      <span className="font-mono text-blue-700 font-semibold">{doc.doc_type}</span>
                      <span className="text-slate-400 font-mono text-[10px]">
                        {(doc.file_size_bytes / 1024).toFixed(1)} KB
                      </span>
                    </div>
                    <div className="font-bold text-slate-800 text-sm truncate">{doc.original_filename}</div>
                    <div className="text-[10px] text-slate-400 font-mono mt-1 truncate">
                      SHA256: {doc.sha256_hash.substring(0, 16)}...
                    </div>

                    {/* Cryptographic & Metadata Integrity Summary */}
                    <div className="mt-2.5 flex flex-wrap items-center gap-1.5">
                      <span
                        className={`px-2 py-0.5 rounded-full text-[10px] font-bold border ${
                          doc.integrity_status === 'verified'
                            ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                            : doc.integrity_status === 'flagged'
                            ? 'bg-rose-50 text-rose-700 border-rose-200'
                            : 'bg-slate-100 text-slate-600 border-slate-200'
                        }`}
                      >
                        {doc.integrity_status === 'verified'
                          ? 'Crypto Verified'
                          : doc.integrity_status === 'flagged'
                          ? `Tamper Signals (${doc.integrity_report?.signals?.length ?? 1})`
                          : 'Unverified Provenance'}
                      </span>
                      {doc.integrity_report?.pdf_metadata?.signature_count ? (
                        <span className="px-1.5 py-0.5 rounded bg-blue-50 text-blue-700 border border-blue-200 text-[10px] font-mono">
                          Sig: {doc.integrity_report.pdf_metadata.signature_count}
                        </span>
                      ) : null}
                      {doc.integrity_report?.qr_digilocker?.qr_count ? (
                        <span className="px-1.5 py-0.5 rounded bg-violet-50 text-violet-700 border border-violet-200 text-[10px] font-mono">
                          QR: {doc.integrity_report.qr_digilocker.qr_count}
                        </span>
                      ) : null}
                    </div>

                    {doc.integrity_report?.signals && doc.integrity_report.signals.length > 0 && (
                      <ul className="mt-2 space-y-1 bg-rose-50/70 border border-rose-200 rounded-lg p-2 text-[10px] text-rose-900">
                        {doc.integrity_report.signals.slice(0, 3).map((sig, idx) => (
                          <li key={`${sig.code}-${idx}`} className="leading-snug">
                            <span className="font-mono font-bold">[{sig.code}]</span> {sig.title}
                          </li>
                        ))}
                      </ul>
                    )}
                  </div>

                  <div className="mt-3 pt-3 border-t border-slate-200 flex flex-wrap items-center justify-between gap-2">
                    <span className="text-emerald-700 text-xs font-medium flex items-center gap-1">
                      <CheckCircle2 size={14} /> Extracted
                    </span>
                    <div className="flex items-center gap-2.5">
                      <button
                        type="button"
                        onClick={() => handleVerifyIntegrity(doc.id)}
                        disabled={verifyingDocId === doc.id}
                        className="text-[11px] font-semibold text-slate-700 hover:underline disabled:opacity-50"
                      >
                        {verifyingDocId === doc.id ? 'Verifying...' : 'Verify Integrity'}
                      </button>
                      <button
                        type="button"
                        onClick={() => handleReprocessDocument(doc.id, true)}
                        disabled={reprocessingDocId === doc.id}
                        className="text-[11px] font-semibold text-violet-700 hover:underline disabled:opacity-50"
                      >
                        {reprocessingDocId === doc.id ? 'Re-Extracting...' : 'Re-Extract (VLM)'}
                      </button>
                      <a
                        href={`/api/documents/${doc.id}/pages/1/image`}
                        target="_blank"
                        rel="noreferrer"
                        className="text-xs font-semibold text-blue-700 hover:underline flex items-center gap-1"
                      >
                        View Page <ExternalLink size={12} />
                      </a>
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
};
