import React, { useEffect, useState } from 'react';
import {
  api,
  Case,
  DashboardSummary,
  GovernanceDashboard,
  ProcessingJob,
} from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import {
  ShieldCheck,
  FileText,
  AlertTriangle,
  Layers,
  Clock,
  ArrowRight,
  GitCompareArrows,
  Loader2,
  CheckCircle2,
  RefreshCw,
  Gauge,
  Activity,
  Users,
  UserCheck,
  Sliders,
} from 'lucide-react';

interface DashboardPageProps {
  currentRole?: 'admin' | 'reviewer';
  onSelectCase: (caseId: number) => void;
  onNavigateToCases?: () => void;
  onNavigateToBenchmark: () => void;
  onNavigateToSimulator: () => void;
}

export const DashboardPage: React.FC<DashboardPageProps> = ({
  currentRole = 'reviewer',
  onSelectCase,
  onNavigateToCases,
  onNavigateToBenchmark,
  onNavigateToSimulator,
}) => {
  const isAdmin = currentRole === 'admin';
  const [summary, setSummary] = useState<DashboardSummary | null>(null);
  const [governance, setGovernance] = useState<GovernanceDashboard | null>(null);
  const [myAssignedCases, setMyAssignedCases] = useState<Case[]>([]);
  const [jobs, setJobs] = useState<ProcessingJob[]>([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    void loadSummary();
  }, [currentRole]);

  useEffect(() => {
    const hasRunning = jobs.some(
      (j) => j.status === 'queued' || j.status === 'processing',
    );
    if (!hasRunning) return;

    const timer = window.setInterval(async () => {
      try {
        const latestJobs = await api.getJobs();
        setJobs(latestJobs);
        const stillRunning = latestJobs.some(
          (j) => j.status === 'queued' || j.status === 'processing',
        );
        if (!stillRunning) {
          await loadSummary(false);
        }
      } catch {
        // Ignore transient polling errors
      }
    }, 1500);

    return () => window.clearInterval(timer);
  }, [jobs]);

  const loadSummary = async (showSpinner: boolean = true) => {
    try {
      if (showSpinner) setLoading(true);
      const [data, jobsData] = await Promise.all([
        api.getDashboardSummary(),
        api.getJobs().catch(() => [] as ProcessingJob[]),
      ]);
      setSummary(data);
      setJobs(jobsData.length > 0 ? jobsData : data.active_jobs || []);

      if (isAdmin) {
        const gov = await api.getGovernanceDashboard().catch(() => null);
        setGovernance(gov);
        setMyAssignedCases([]);
      } else {
        setGovernance(null);
        const assigned = await api
          .getCases({ assignedToMe: true, sortBy: 'priority' })
          .catch(() => [] as Case[]);
        setMyAssignedCases(assigned);
      }
    } catch (err) {
      console.error(err);
    } finally {
      if (showSpinner) setLoading(false);
    }
  };

  if (loading) {
    return (
      <div className="p-12 text-center">
        <div className="inline-block animate-spin rounded-full h-8 w-8 border-4 border-blue-600 border-t-transparent"></div>
        <p className="text-xs text-slate-500 mt-2 font-medium">
          {isAdmin ? 'Loading Admin Governance Dashboard...' : 'Loading Reviewer Operations Overview...'}
        </p>
      </div>
    );
  }

  const truth = summary?.system_truth_states || {
    Consistent: 0,
    'Potential Inconsistency': 0,
    'Needs Human Review': 0,
  };

  const maxRuleTriggers = Math.max(
    1,
    ...(governance?.rule_trigger_frequency.map((r) => r.total_triggers) || [1]),
  );

  return (
    <div className="space-y-6">
      {/* Role-Specific Hero Banner */}
      <div
        className={`text-white rounded-xl p-6 shadow-md flex flex-wrap items-center justify-between gap-4 ${
          isAdmin
            ? 'bg-gradient-to-r from-slate-950 via-indigo-950 to-indigo-900 border border-indigo-800'
            : 'bg-gradient-to-r from-blue-900 to-emerald-900'
        }`}
      >
        <div>
          <div className="inline-flex items-center gap-1.5 px-2.5 py-0.5 rounded-full bg-white/10 border border-white/20 text-[11px] font-semibold tracking-wider text-blue-100 uppercase mb-2">
            {isAdmin
              ? 'Chief Scrutiny Officer · Governance & Oversight'
              : 'Verification Reviewer · Adjudication Workspace'}
          </div>
          <h1 className="text-2xl font-black tracking-tight text-white">
            {isAdmin
              ? 'VeriTrace Governance & Bottleneck Control Center'
              : 'VeriTrace Reviewer Scrutiny Dashboard'}
          </h1>
          <p className="text-xs text-blue-100/90 mt-1 max-w-2xl leading-relaxed">
            {isAdmin
              ? 'Track reviewer turnaround SLAs, human override rates across deterministic rules, policy trigger frequency, and workflow bottlenecks.'
              : 'Focus on your assigned institutional cases, resolve flagged cross-document discrepancies in Evidence Lens, and track SLA deadlines.'}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          <button
            onClick={onNavigateToSimulator}
            className="flex items-center gap-2 px-4 py-2 bg-white/10 hover:bg-white/20 text-white rounded-lg text-xs font-bold border border-white/20 transition"
          >
            What-if Simulator
            <GitCompareArrows size={14} />
          </button>
          {!isAdmin && onNavigateToCases ? (
            <button
              onClick={onNavigateToCases}
              className="flex items-center gap-2 px-4 py-2 bg-emerald-500 hover:bg-emerald-400 text-slate-950 rounded-lg text-xs font-bold shadow transition"
            >
              Open My Assigned Queue ({myAssignedCases.length})
              <ArrowRight size={14} />
            </button>
          ) : (
            <button
              onClick={() => onSelectCase(1)}
              className="flex items-center gap-2 px-4 py-2 bg-blue-500 hover:bg-blue-400 text-white rounded-lg text-xs font-bold shadow transition"
            >
              Inspect Demo Case (CASE-DEMO-01)
              <ArrowRight size={14} />
            </button>
          )}
        </div>
      </div>

      {/* ADMIN-ONLY GOVERNANCE WIDGETS */}
      {isAdmin && governance && (
        <div className="space-y-6">
          {/* Governance KPI Cards */}
          <div>
            <h2 className="text-xs font-bold text-slate-500 uppercase tracking-wider mb-3">
              Admin Governance & SLA Oversight Metrics
            </h2>
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
              <div className="bg-white p-5 rounded-xl border border-indigo-200 shadow-sm">
                <div className="flex items-center justify-between text-xs font-semibold text-indigo-900">
                  <span>Avg Reviewer Turnaround</span>
                  <Clock size={16} className="text-indigo-600" />
                </div>
                <div className="text-3xl font-black text-indigo-700 mt-1.5">
                  {governance.overall_avg_turnaround_hours !== null &&
                  governance.overall_avg_turnaround_hours !== undefined
                    ? `${governance.overall_avg_turnaround_hours}h`
                    : '—'}
                </div>
                <p className="text-[11px] text-slate-500 mt-1">
                  Across {governance.total_decisions} recorded adjudication(s)
                </p>
              </div>

              <div className="bg-white p-5 rounded-xl border border-amber-200 shadow-sm">
                <div className="flex items-center justify-between text-xs font-semibold text-amber-900">
                  <span>Rule Override / Dismiss Rate</span>
                  <Sliders size={16} className="text-amber-600" />
                </div>
                <div className="text-3xl font-black text-amber-600 mt-1.5">
                  {governance.overall_override_rate_pct.toFixed(1)}%
                </div>
                <p className="text-[11px] text-slate-500 mt-1">
                  Automated findings dismissed or overridden by reviewers
                </p>
              </div>

              <div className="bg-white p-5 rounded-xl border border-rose-200 shadow-sm">
                <div className="flex items-center justify-between text-xs font-semibold text-rose-900">
                  <span>High / Critical Pending</span>
                  <AlertTriangle size={16} className="text-rose-600" />
                </div>
                <div className="text-3xl font-black text-rose-600 mt-1.5">
                  {governance.high_severity_pending_count}
                </div>
                <p className="text-[11px] text-slate-500 mt-1">
                  + {governance.low_confidence_queue_count} low-conf / ambiguous OCR field(s)
                </p>
              </div>

              <div className="bg-white p-5 rounded-xl border border-slate-200 shadow-sm">
                <div className="flex items-center justify-between text-xs font-semibold text-slate-800">
                  <span>SLA Risk & Unassigned</span>
                  <Gauge size={16} className="text-slate-600" />
                </div>
                <div className="text-3xl font-black text-slate-900 mt-1.5">
                  {governance.sla_breached_count + governance.sla_at_risk_count}
                  <span className="text-sm font-semibold text-slate-500 ml-1.5">
                    / {governance.unassigned_cases_count} unassigned
                  </span>
                </div>
                <p className="text-[11px] text-slate-500 mt-1">
                  {governance.sla_breached_count} breached · {governance.sla_at_risk_count} due &lt; 12h
                </p>
              </div>
            </div>
          </div>

          {/* Rule Trigger Frequency + Bottlenecks Grid */}
          <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
            {/* Rule Trigger Frequency & Override Rates */}
            <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-sm space-y-4">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-bold text-slate-600 uppercase tracking-wider flex items-center gap-2">
                  <Activity size={16} className="text-indigo-600" />
                  Rule Trigger Frequency &amp; Override Rate
                </h3>
                <span className="text-[10px] font-mono text-slate-400">Active Non-Superseded</span>
              </div>

              {governance.rule_trigger_frequency.length === 0 ? (
                <p className="text-xs text-slate-500">No rule triggers recorded yet.</p>
              ) : (
                <div className="space-y-3">
                  {governance.rule_trigger_frequency.map((rt) => (
                    <div key={rt.rule_code} className="space-y-1">
                      <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                        <div className="flex items-center gap-2">
                          <span className="font-mono font-bold text-blue-900 text-[11px]">
                            {rt.rule_code}
                          </span>
                          <StatusBadge status={rt.highest_severity} size="sm" />
                        </div>
                        <div className="flex items-center gap-2 font-mono text-[11px]">
                          <span className="font-bold text-slate-900">{rt.total_triggers} hits</span>
                          <span className="text-slate-400">·</span>
                          <span
                            className={
                              rt.override_rate_pct >= 40
                                ? 'text-rose-700 font-bold'
                                : 'text-slate-600'
                            }
                          >
                            {rt.override_rate_pct}% override
                          </span>
                        </div>
                      </div>
                      <div className="w-full h-2 bg-slate-100 rounded-full overflow-hidden">
                        <div
                          className="h-full bg-indigo-600 rounded-full"
                          style={{
                            width: `${Math.max(8, (rt.total_triggers / maxRuleTriggers) * 100)}%`,
                          }}
                        />
                      </div>
                      <div className="flex items-center gap-3 text-[10px] text-slate-500 font-mono">
                        <span>Pending: {rt.pending_count}</span>
                        <span>Confirmed: {rt.confirmed_count}</span>
                        <span>Dismissed: {rt.dismissed_count}</span>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>

            {/* Workflow Bottleneck Cases */}
            <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-sm space-y-4">
              <div className="flex items-center justify-between">
                <h3 className="text-xs font-bold text-slate-600 uppercase tracking-wider flex items-center gap-2">
                  <AlertTriangle size={16} className="text-rose-600" />
                  Pipeline Bottlenecks &amp; Stalled Cases
                </h3>
                <span className="text-[10px] font-mono text-slate-400">
                  Sorted by Priority &amp; Age
                </span>
              </div>

              {governance.top_bottlenecks.length === 0 ? (
                <p className="text-xs text-emerald-700 font-medium">
                  No bottlenecks detected — all cases are progressing within SLA.
                </p>
              ) : (
                <div className="space-y-2.5">
                  {governance.top_bottlenecks.map((b) => (
                    <div
                      key={b.case_id}
                      className="p-3 rounded-lg border border-slate-200 bg-slate-50/70 flex flex-wrap items-center justify-between gap-2 text-xs"
                    >
                      <div className="min-w-0 flex-1">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span className="font-mono font-bold text-blue-900">
                            {b.case_number}
                          </span>
                          {b.highest_severity && <StatusBadge status={b.highest_severity} size="sm" />}
                          <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-white border border-slate-200 text-slate-600">
                            Age: {b.age_hours}h
                          </span>
                        </div>
                        <div className="font-semibold text-slate-800 truncate mt-0.5">
                          {b.institution_name}
                        </div>
                        <div className="text-[11px] text-rose-700 mt-0.5">
                          {b.bottleneck_reason} ·{' '}
                          <span className="text-slate-600">
                            {b.assigned_to_name || 'Unassigned'}
                          </span>
                        </div>
                      </div>
                      <button
                        onClick={() => onSelectCase(b.case_id)}
                        className="px-2.5 py-1.5 text-[11px] font-bold bg-white border border-slate-300 hover:border-indigo-400 text-slate-800 rounded-lg transition shrink-0"
                      >
                        Inspect →
                      </button>
                    </div>
                  ))}
                </div>
              )}
            </div>
          </div>

          {/* Reviewer Turnaround Leaderboard */}
          <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-sm space-y-3">
            <h3 className="text-xs font-bold text-slate-600 uppercase tracking-wider flex items-center gap-2">
              <Users size={16} className="text-indigo-600" />
              Reviewer Turnaround &amp; Adjudication Metrics
            </h3>
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="bg-slate-50 text-slate-600 uppercase text-[10px] border-b border-slate-200">
                  <tr>
                    <th className="py-2 px-3">Officer</th>
                    <th className="py-2 px-3 text-center">Assigned Cases</th>
                    <th className="py-2 px-3 text-center">Reviewed Cases</th>
                    <th className="py-2 px-3 text-center">Decisions (Conf / Dism)</th>
                    <th className="py-2 px-3 text-center">Avg Turnaround</th>
                    <th className="py-2 px-3 text-right">Override Rate</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-100">
                  {governance.reviewer_turnarounds.map((rev) => (
                    <tr key={rev.user_id}>
                      <td className="py-2.5 px-3">
                        <div className="font-bold text-slate-900">{rev.full_name}</div>
                        <div className="text-[10px] font-mono text-slate-500">{rev.email}</div>
                      </td>
                      <td className="py-2.5 px-3 text-center font-mono font-bold">
                        {rev.assigned_cases}
                      </td>
                      <td className="py-2.5 px-3 text-center font-mono text-emerald-700 font-bold">
                        {rev.reviewed_cases}
                      </td>
                      <td className="py-2.5 px-3 text-center font-mono">
                        {rev.decisions_count} ({rev.confirmed_count} / {rev.dismissed_count})
                      </td>
                      <td className="py-2.5 px-3 text-center font-mono">
                        {rev.avg_turnaround_hours !== null && rev.avg_turnaround_hours !== undefined
                          ? `${rev.avg_turnaround_hours}h`
                          : '—'}
                      </td>
                      <td className="py-2.5 px-3 text-right font-mono font-bold text-amber-700">
                        {rev.override_rate_pct.toFixed(1)}%
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {/* REVIEWER-ONLY PRIORITY QUEUE PREVIEW */}
      {!isAdmin && (
        <div className="bg-white p-6 rounded-xl border border-emerald-200 shadow-sm space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-xs font-bold text-emerald-900 uppercase tracking-wider flex items-center gap-2">
                <UserCheck size={16} className="text-emerald-600" />
                My Priority Review Queue ({myAssignedCases.length})
              </h3>
              <p className="text-[11px] text-slate-500 mt-0.5">
                Cases assigned directly to you, ordered by severity priority and remaining SLA time.
              </p>
            </div>
            {onNavigateToCases && (
              <button
                onClick={onNavigateToCases}
                className="text-xs font-bold text-emerald-700 hover:underline flex items-center gap-1"
              >
                View Full Queue &amp; SLA Timers <ArrowRight size={13} />
              </button>
            )}
          </div>

          {myAssignedCases.length === 0 ? (
            <p className="text-xs text-slate-500">
              No cases are currently assigned to you. Visit All Institutional Cases or contact an Admin.
            </p>
          ) : (
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
              {myAssignedCases.slice(0, 4).map((c) => (
                <div
                  key={c.id}
                  onClick={() => onSelectCase(c.id)}
                  className="p-4 rounded-xl border border-slate-200 hover:border-emerald-400 bg-slate-50/70 cursor-pointer transition flex items-center justify-between gap-3"
                >
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-mono text-xs font-bold text-blue-900">
                        {c.case_number}
                      </span>
                      {c.highest_severity && <StatusBadge status={c.highest_severity} size="sm" />}
                      <span className="font-mono text-[10px] px-1.5 py-0.5 rounded bg-white border border-slate-200 text-slate-600">
                        {c.sla_status === 'completed'
                          ? 'Completed'
                          : c.sla_remaining_hours !== undefined && c.sla_remaining_hours !== null
                          ? c.sla_remaining_hours < 0
                            ? `OVERDUE ${Math.abs(c.sla_remaining_hours).toFixed(1)}h`
                            : `${c.sla_remaining_hours.toFixed(1)}h SLA left`
                          : 'SLA Active'}
                      </span>
                    </div>
                    <div className="font-bold text-sm text-slate-900 truncate mt-1">
                      {c.institution_name}
                    </div>
                    <div className="text-[11px] text-slate-500 mt-0.5">
                      {c.pending_findings_count ?? 0} pending finding(s) · {c.document_count} PDF(s)
                    </div>
                  </div>
                  <ArrowRight size={16} className="text-slate-400 shrink-0" />
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Three-State Truth Model Bar (Shared Baseline Context) */}
      <div>
        <h2 className="text-xs font-bold text-slate-500 uppercase tracking-wider mb-3">
          Three-State Truth Model Overview
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
          <div className="bg-white p-5 rounded-xl border border-emerald-200 shadow-sm flex items-center justify-between">
            <div>
              <span className="text-xs font-semibold text-emerald-800">Consistent Checks</span>
              <div className="text-3xl font-black text-emerald-600 mt-1">{truth['Consistent']}</div>
              <p className="text-[11px] text-slate-500 mt-0.5">Anchored claims agreeing across documents</p>
            </div>
            <StatusBadge status="consistent" size="sm" />
          </div>

          <div className="bg-white p-5 rounded-xl border border-amber-200 shadow-sm flex items-center justify-between">
            <div>
              <span className="text-xs font-semibold text-amber-800">Potential Inconsistencies</span>
              <div className="text-3xl font-black text-amber-600 mt-1">{truth['Potential Inconsistency']}</div>
              <p className="text-[11px] text-slate-500 mt-0.5">Discrepancies flagged for reviewer scrutiny</p>
            </div>
            <StatusBadge status="potential inconsistency" size="sm" />
          </div>

          <div className="bg-white p-5 rounded-xl border border-blue-200 shadow-sm flex items-center justify-between">
            <div>
              <span className="text-xs font-semibold text-blue-800">Needs Human Review</span>
              <div className="text-3xl font-black text-blue-600 mt-1">{truth['Needs Human Review']}</div>
              <p className="text-[11px] text-slate-500 mt-0.5">Low-confidence or ambiguous date formats</p>
            </div>
            <StatusBadge status="needs human review" size="sm" />
          </div>
        </div>
      </div>

      {/* High-Level Numbers & Benchmark Quick Card (Admin gets Benchmark Lab link) */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
        <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-sm space-y-4">
          <h3 className="text-xs font-bold text-slate-600 uppercase tracking-wider flex items-center gap-2">
            <FileText size={16} className="text-blue-600" />
            Applications &amp; Documents Under Scrutiny
          </h3>

          <div className="grid grid-cols-2 gap-4">
            <div className="p-3 bg-slate-50 rounded-lg border border-slate-100">
              <span className="text-xs text-slate-500">Total Cases</span>
              <div className="text-2xl font-bold text-slate-900 mt-0.5">{summary?.total_cases || 0}</div>
            </div>
            <div className="p-3 bg-slate-50 rounded-lg border border-slate-100">
              <span className="text-xs text-slate-500">Total Ingested PDFs</span>
              <div className="text-2xl font-bold text-slate-900 mt-0.5">{summary?.total_documents || 0}</div>
            </div>
          </div>

          <div className="border-t border-slate-100 pt-3">
            <span className="text-xs font-semibold text-slate-700 block mb-2">Findings by Severity</span>
            <div className="flex items-center gap-2 flex-wrap">
              {Object.entries(summary?.findings_by_severity || {}).map(([sev, cnt]) => (
                <div key={sev} className="flex items-center gap-1.5 text-xs bg-slate-50 px-2.5 py-1 rounded border border-slate-200">
                  <span className="font-semibold text-slate-700">{sev}:</span>
                  <span className="font-mono font-bold text-blue-700">{cnt}</span>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* Latest Benchmark Snapshot */}
        <div className="lg:col-span-2 bg-white p-6 rounded-xl border border-slate-200 shadow-sm flex flex-col justify-between">
          <div>
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-xs font-bold text-slate-600 uppercase tracking-wider flex items-center gap-2">
                <ShieldCheck size={16} className="text-emerald-600" />
                Latest Benchmark Evaluation Snapshot
              </h3>
              <span className="text-[11px] font-mono bg-amber-50 text-amber-800 px-2 py-0.5 rounded border border-amber-200">
                Synthetic Benchmark Lab
              </span>
            </div>

            {summary?.latest_benchmark ? (
              <div className="grid grid-cols-3 gap-4 my-2">
                <div className="bg-blue-50/60 border border-blue-200 p-3.5 rounded-lg text-center">
                  <span className="text-xs font-bold text-blue-800 uppercase">Precision</span>
                  <div className="text-2xl font-black text-blue-700 mt-1">
                    {(summary.latest_benchmark.precision * 100).toFixed(1)}%
                  </div>
                </div>
                <div className="bg-emerald-50/60 border border-emerald-200 p-3.5 rounded-lg text-center">
                  <span className="text-xs font-bold text-emerald-800 uppercase">Recall</span>
                  <div className="text-2xl font-black text-emerald-700 mt-1">
                    {(summary.latest_benchmark.recall * 100).toFixed(1)}%
                  </div>
                </div>
                <div className="bg-indigo-50/60 border border-indigo-200 p-3.5 rounded-lg text-center">
                  <span className="text-xs font-bold text-indigo-800 uppercase">F1 Score</span>
                  <div className="text-2xl font-black text-indigo-700 mt-1">
                    {(summary.latest_benchmark.f1_score * 100).toFixed(1)}%
                  </div>
                </div>
              </div>
            ) : (
              <p className="text-xs text-slate-500">No benchmark run completed yet.</p>
            )}
          </div>

          <div className="pt-4 border-t border-slate-100 flex items-center justify-between">
            <span className="text-xs text-slate-500">
              Live evaluation on 12 test cases with negative examples and ambiguity checks.
            </span>
            {isAdmin && (
              <button
                onClick={onNavigateToBenchmark}
                className="text-xs font-bold text-blue-700 hover:text-blue-800 flex items-center gap-1"
              >
                Open Benchmark Lab <ArrowRight size={14} />
              </button>
            )}
          </div>
        </div>
      </div>

      {/* Real-Time Async Bulk Upload Queue */}
      <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-sm space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h3 className="text-xs font-bold text-slate-600 uppercase tracking-wider flex items-center gap-2">
              <Layers size={16} className="text-indigo-600" />
              Asynchronous Bulk Bundle Processing Queue
            </h3>
            <p className="text-[11px] text-slate-500 mt-0.5">
              Concurrent worker pool for multi-PDF extraction, tamper verification, and rule evaluation. Auto-updates in real time.
            </p>
          </div>
          <button
            onClick={() => void loadSummary()}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-semibold bg-slate-100 hover:bg-slate-200 text-slate-700 rounded-lg transition"
          >
            <RefreshCw size={13} />
            Refresh Queue
          </button>
        </div>

        {jobs.length === 0 ? (
          <div className="p-4 rounded-lg bg-slate-50 border border-slate-100 text-xs text-slate-500">
            No bulk bundle jobs queued yet. Open any case workspace and upload multiple PDFs in Documents &amp; Upload to track concurrent processing here.
          </div>
        ) : (
          <div className="space-y-3">
            {jobs.slice(0, 5).map((job) => {
              const isActive = job.status === 'queued' || job.status === 'processing';
              return (
                <div
                  key={job.id}
                  className="p-4 rounded-xl border border-slate-200 bg-slate-50/70 space-y-2.5"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2">
                      {isActive ? (
                        <Loader2 size={15} className="text-blue-600 animate-spin" />
                      ) : job.status === 'completed' ? (
                        <CheckCircle2 size={15} className="text-emerald-600" />
                      ) : (
                        <AlertTriangle size={15} className="text-amber-600" />
                      )}
                      <span className="font-mono text-xs font-bold text-slate-900">
                        JOB-{job.job_key}
                      </span>
                      <span className="text-xs font-semibold text-slate-700">
                        {job.case_number || `Case #${job.case_id}`}
                        {job.institution_name ? ` — ${job.institution_name}` : ''}
                      </span>
                    </div>

                    <div className="flex items-center gap-2">
                      <span className="font-mono text-[11px] px-2 py-0.5 rounded bg-white border border-slate-200 text-slate-700 uppercase">
                        {job.current_stage}
                      </span>
                      <span className="font-mono text-xs font-bold text-blue-700">
                        {job.completed_files + job.failed_files}/{job.total_files} files ·{' '}
                        {job.progress_pct.toFixed(0)}%
                      </span>
                      <button
                        onClick={() => onSelectCase(job.case_id)}
                        className="text-xs font-bold text-blue-700 hover:underline flex items-center gap-0.5"
                      >
                        Open Case <ArrowRight size={12} />
                      </button>
                    </div>
                  </div>

                  <div className="w-full h-2 bg-slate-200 rounded-full overflow-hidden">
                    <div
                      className={`h-full transition-all duration-300 ${
                        job.status === 'failed'
                          ? 'bg-rose-600'
                          : job.status === 'completed_with_errors'
                          ? 'bg-amber-500'
                          : job.status === 'completed'
                          ? 'bg-emerald-600'
                          : 'bg-blue-600'
                      }`}
                      style={{ width: `${Math.max(4, job.progress_pct)}%` }}
                    />
                  </div>

                  {job.items && job.items.length > 0 && (
                    <div className="flex flex-wrap gap-1.5">
                      {job.items.map((item) => (
                        <span
                          key={item.id}
                          className={`text-[10px] font-mono px-2 py-0.5 rounded border ${
                            item.status === 'completed'
                              ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
                              : item.status === 'failed'
                              ? 'bg-rose-50 text-rose-700 border-rose-200'
                              : item.status === 'extracting'
                              ? 'bg-blue-50 text-blue-700 border-blue-200'
                              : 'bg-white text-slate-600 border-slate-200'
                          }`}
                        >
                          {item.filename}: {item.status}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Recent Scrutiny Activity */}
      <div className="bg-white p-6 rounded-xl border border-slate-200 shadow-sm">
        <h3 className="text-xs font-bold text-slate-600 uppercase tracking-wider flex items-center gap-2 mb-3">
          <Clock size={16} className="text-blue-600" />
          Recent Scrutiny &amp; Audit Activity
        </h3>

        <div className="divide-y divide-slate-100">
          {(summary?.recent_activity || []).slice(0, 5).map((act: any) => (
            <div key={act.id} className="py-2.5 flex items-center justify-between text-xs">
              <div className="flex items-center gap-3">
                <span className="font-mono font-bold text-slate-800 px-2 py-0.5 bg-slate-100 rounded text-[10px]">
                  {act.event_type}
                </span>
                <span className="text-slate-600">Case ID #{act.case_id}</span>
                <span className="text-slate-400 font-mono text-[11px] truncate max-w-md">
                  {JSON.stringify(act.payload)}
                </span>
              </div>
              <span className="text-slate-400 font-mono text-[11px]">
                {new Date(act.created_at).toLocaleTimeString()}
              </span>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
};
