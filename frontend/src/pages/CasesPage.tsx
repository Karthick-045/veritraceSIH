import React, { useEffect, useMemo, useState } from 'react';
import { api, Case, UserSummary } from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import {
  Folder,
  Plus,
  Search,
  FileText,
  AlertTriangle,
  ArrowRight,
  X,
  Clock,
  UserCheck,
  Filter,
  ArrowUpDown,
} from 'lucide-react';

interface CasesPageProps {
  currentRole?: 'admin' | 'reviewer';
  currentUserId?: number | null;
  onSelectCase: (caseId: number) => void;
}

function formatSlaCountdown(
  slaDeadlineIso?: string | null,
  fallbackHours?: number | null,
  slaStatus?: string,
  nowMs?: number,
): { label: string; badgeClass: string } {
  if (slaStatus === 'completed') {
    return {
      label: 'Completed',
      badgeClass: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    };
  }

  let hours = fallbackHours ?? null;
  if (slaDeadlineIso && nowMs !== undefined) {
    const deadlineMs = Date.parse(slaDeadlineIso);
    if (!Number.isNaN(deadlineMs)) {
      hours = (deadlineMs - nowMs) / 3600000;
    }
  }

  if (hours === null) {
    return {
      label: '120h SLA',
      badgeClass: 'bg-slate-100 text-slate-600 border-slate-200',
    };
  }

  if (hours < 0) {
    return {
      label: `OVERDUE ${Math.abs(hours).toFixed(1)}h`,
      badgeClass: 'bg-rose-50 text-rose-700 border-rose-300 font-bold',
    };
  }

  if (hours <= 12) {
    return {
      label: `${hours.toFixed(1)}h left`,
      badgeClass: 'bg-amber-50 text-amber-800 border-amber-300 font-bold',
    };
  }

  const days = Math.floor(hours / 24);
  const remH = Math.round(hours % 24);
  return {
    label: days > 0 ? `${days}d ${remH}h left` : `${hours.toFixed(1)}h left`,
    badgeClass: 'bg-blue-50 text-blue-700 border-blue-200',
  };
}

function getPriorityBadge(caseItem: Case): { label: string; cls: string } {
  if (caseItem.sla_status === 'completed') {
    return { label: 'DONE', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' };
  }
  const sev = caseItem.highest_severity;
  if (sev === 'Critical') {
    return { label: `P1 · CRITICAL`, cls: 'bg-rose-600 text-white border-rose-700' };
  }
  if (sev === 'High') {
    return { label: `P2 · HIGH`, cls: 'bg-orange-500 text-white border-orange-600' };
  }
  if (sev === 'Medium') {
    return { label: `P3 · MEDIUM`, cls: 'bg-amber-100 text-amber-900 border-amber-300' };
  }
  if ((caseItem.pending_findings_count ?? 0) > 0 || (caseItem.needs_review_fields_count ?? 0) > 0) {
    return { label: `P4 · REVIEW`, cls: 'bg-blue-100 text-blue-800 border-blue-200' };
  }
  return { label: 'INTAKE', cls: 'bg-slate-100 text-slate-600 border-slate-200' };
}

export const CasesPage: React.FC<CasesPageProps> = ({
  currentRole = 'reviewer',
  onSelectCase,
}) => {
  const isAdmin = currentRole === 'admin';
  const [cases, setCases] = useState<Case[]>([]);
  const [reviewers, setReviewers] = useState<UserSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [search, setSearch] = useState('');
  const [queueScope, setQueueScope] = useState<'mine' | 'all'>(isAdmin ? 'all' : 'mine');
  const [sortBy, setSortBy] = useState<'priority' | 'sla_urgency' | 'created_desc'>('priority');
  const [statusFilter, setStatusFilter] = useState<'all' | 'action_needed' | 'reviewed'>('all');
  const [assigningCaseId, setAssigningCaseId] = useState<number | null>(null);
  const [nowMs, setNowMs] = useState<number>(() => Date.now());

  const [showModal, setShowModal] = useState(false);
  const [newCaseNumber, setNewCaseNumber] = useState('');
  const [newTitle, setNewTitle] = useState('');
  const [newInstitution, setNewInstitution] = useState('');
  const [submitting, setSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  useEffect(() => {
    // Switch default view cleanly when role changes
    setQueueScope(isAdmin ? 'all' : 'mine');
  }, [isAdmin]);

  useEffect(() => {
    const timer = window.setInterval(() => setNowMs(Date.now()), 60000);
    return () => window.clearInterval(timer);
  }, []);

  useEffect(() => {
    void loadCases();
  }, [queueScope, sortBy, currentRole]);

  useEffect(() => {
    if (isAdmin) {
      api.getReviewers().then(setReviewers).catch(() => setReviewers([]));
    }
  }, [isAdmin]);

  const loadCases = async () => {
    try {
      setLoading(true);
      const data = await api.getCases({
        assignedToMe: queueScope === 'mine',
        sortBy,
      });
      setCases(data);
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  const handleAssignCase = async (caseId: number, assigneeIdRaw: string) => {
    const assignedToId = assigneeIdRaw === '' ? null : Number(assigneeIdRaw);
    try {
      setAssigningCaseId(caseId);
      const updated = await api.updateCase(caseId, { assigned_to_id: assignedToId });
      setCases((prev) => prev.map((c) => (c.id === updated.id ? updated : c)));
    } catch (err: any) {
      alert(`Assignment failed: ${err.message}`);
    } finally {
      setAssigningCaseId(null);
    }
  };

  const handleCreateCase = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!newCaseNumber.trim() || !newInstitution.trim()) {
      setFormError('Case Number and Institution Name are mandatory.');
      return;
    }
    setSubmitting(true);
    setFormError(null);
    try {
      const created = await api.createCase({
        case_number: newCaseNumber.trim(),
        title: newTitle.trim() || `${newInstitution.trim()} - Scrutiny Application`,
        institution_name: newInstitution.trim(),
      });
      setShowModal(false);
      setNewCaseNumber('');
      setNewTitle('');
      setNewInstitution('');
      await loadCases();
      onSelectCase(created.id);
    } catch (err: any) {
      setFormError(err.message || 'Failed to create case');
    } finally {
      setSubmitting(false);
    }
  };

  const queueStats = useMemo(() => {
    const slaRisk = cases.filter(
      (c) => c.sla_status === 'at_risk' || c.sla_status === 'breached',
    ).length;
    const pendingFindings = cases.reduce(
      (acc, c) => acc + (c.pending_findings_count ?? 0),
      0,
    );
    const unassigned = cases.filter((c) => c.assigned_to_id == null).length;
    const completed = cases.filter((c) => c.sla_status === 'completed').length;
    return { slaRisk, pendingFindings, unassigned, completed };
  }, [cases]);

  const filteredCases = cases.filter((c) => {
    const matchesSearch =
      c.case_number.toLowerCase().includes(search.toLowerCase()) ||
      c.institution_name.toLowerCase().includes(search.toLowerCase()) ||
      c.title.toLowerCase().includes(search.toLowerCase());
    if (!matchesSearch) return false;
    if (statusFilter === 'action_needed') {
      return c.sla_status !== 'completed';
    }
    if (statusFilter === 'reviewed') {
      return c.sla_status === 'completed';
    }
    return true;
  });

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <div className="flex items-center gap-2">
            <h1 className="text-xl font-bold text-slate-900 flex items-center gap-2">
              <Folder size={22} className="text-blue-700" />
              {isAdmin ? 'All Institutional Cases & Assignment Pool' : 'Reviewer Work Queue'}
            </h1>
            <span
              className={`text-[10px] font-mono font-bold px-2 py-0.5 rounded-full border ${
                isAdmin
                  ? 'bg-indigo-50 text-indigo-800 border-indigo-200'
                  : 'bg-emerald-50 text-emerald-800 border-emerald-200'
              }`}
            >
              {isAdmin ? 'ADMIN POOL' : queueScope === 'mine' ? 'MY ASSIGNED QUEUE' : 'ALL CASES'}
            </span>
          </div>
          <p className="text-xs text-slate-500 mt-0.5">
            {isAdmin
              ? 'Monitor the entire institutional application pool, track SLA deadlines, and assign cases to scrutiny officers.'
              : 'Prioritized queue of cases assigned to you with live SLA countdown timers and pending discrepancy counts.'}
          </p>
        </div>

        <button
          onClick={() => setShowModal(true)}
          className="flex items-center gap-1.5 px-4 py-2 bg-blue-700 hover:bg-blue-800 text-white rounded-lg text-xs font-bold shadow-sm transition"
        >
          <Plus size={16} />
          New Application Case
        </button>
      </div>

      {/* Queue KPI Strip */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <div className="bg-white p-3.5 rounded-xl border border-slate-200 shadow-sm">
          <span className="text-[11px] font-semibold text-slate-500">
            {queueScope === 'mine' ? 'Assigned to Me' : 'Cases in View'}
          </span>
          <div className="text-2xl font-black text-slate-900 mt-0.5">{cases.length}</div>
        </div>
        <div className="bg-white p-3.5 rounded-xl border border-amber-200 shadow-sm">
          <span className="text-[11px] font-semibold text-amber-800">Pending Findings</span>
          <div className="text-2xl font-black text-amber-600 mt-0.5">{queueStats.pendingFindings}</div>
        </div>
        <div className="bg-white p-3.5 rounded-xl border border-rose-200 shadow-sm">
          <span className="text-[11px] font-semibold text-rose-800">SLA At Risk / Breached</span>
          <div className="text-2xl font-black text-rose-600 mt-0.5">{queueStats.slaRisk}</div>
        </div>
        <div className="bg-white p-3.5 rounded-xl border border-emerald-200 shadow-sm">
          <span className="text-[11px] font-semibold text-emerald-800">
            {isAdmin ? 'Unassigned Cases' : 'Completed Reviews'}
          </span>
          <div className="text-2xl font-black text-emerald-600 mt-0.5">
            {isAdmin ? queueStats.unassigned : queueStats.completed}
          </div>
        </div>
      </div>

      {/* Filter & Priority Sort Bar */}
      <div className="bg-white p-3.5 rounded-xl border border-slate-200 shadow-sm flex flex-wrap items-center justify-between gap-3">
        {/* Queue Scope Toggle */}
        <div className="flex flex-wrap items-center gap-2">
          <div className="inline-flex bg-slate-100 p-1 rounded-lg text-xs font-semibold">
            <button
              type="button"
              onClick={() => setQueueScope('mine')}
              className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-md transition ${
                queueScope === 'mine'
                  ? 'bg-emerald-700 text-white shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              <UserCheck size={13} />
              My Assigned Queue
            </button>
            <button
              type="button"
              onClick={() => setQueueScope('all')}
              className={`px-3 py-1.5 rounded-md transition ${
                queueScope === 'all'
                  ? 'bg-slate-900 text-white shadow-sm'
                  : 'text-slate-600 hover:text-slate-900'
              }`}
            >
              All Institutional Cases
            </button>
          </div>

          <div className="inline-flex items-center gap-1 bg-slate-50 border border-slate-200 rounded-lg px-2 py-1 text-xs">
            <Filter size={13} className="text-slate-400" />
            <select
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value as any)}
              className="bg-transparent text-xs font-semibold text-slate-700 focus:outline-none"
            >
              <option value="all">Status: All</option>
              <option value="action_needed">Action Needed</option>
              <option value="reviewed">Reviewed / Clear</option>
            </select>
          </div>
        </div>

        {/* Search & Sort Controls */}
        <div className="flex flex-wrap items-center gap-2 flex-1 justify-end min-w-[260px]">
          <div className="inline-flex items-center gap-1.5 bg-slate-50 border border-slate-200 rounded-lg px-2.5 py-1.5 text-xs">
            <ArrowUpDown size={13} className="text-slate-500" />
            <span className="text-[11px] font-semibold text-slate-500">Sort:</span>
            <select
              value={sortBy}
              onChange={(e) => setSortBy(e.target.value as any)}
              className="bg-transparent text-xs font-bold text-slate-800 focus:outline-none"
            >
              <option value="priority">Priority Score (Urgent First)</option>
              <option value="sla_urgency">SLA Timer (Soonest Due)</option>
              <option value="created_desc">Newest Registered</option>
            </select>
          </div>

          <div className="relative flex-1 max-w-xs">
            <Search size={15} className="absolute left-3 top-2.5 text-slate-400" />
            <input
              type="text"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Search case or institution..."
              className="w-full pl-9 pr-3 py-1.5 bg-slate-50 border border-slate-200 rounded-lg text-xs text-slate-800 placeholder-slate-400 focus:outline-none focus:ring-2 focus:ring-blue-500"
            />
          </div>
        </div>
      </div>

      {/* Cases Table */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        {loading ? (
          <div className="p-12 text-center">
            <div className="inline-block animate-spin rounded-full h-8 w-8 border-4 border-blue-600 border-t-transparent"></div>
            <p className="text-xs text-slate-500 mt-2">Loading queue...</p>
          </div>
        ) : filteredCases.length === 0 ? (
          <div className="p-12 text-center">
            <Folder size={36} className="mx-auto text-slate-300 mb-2" />
            <p className="text-sm font-semibold text-slate-700">
              {queueScope === 'mine'
                ? 'No cases currently assigned to your queue'
                : 'No Application Cases Found'}
            </p>
            <p className="text-xs text-slate-400 mt-1">
              {queueScope === 'mine'
                ? 'Switch to "All Institutional Cases" or ask a Chief Scrutiny Officer to assign cases.'
                : 'Create a new application case or adjust filters.'}
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-xs text-left">
              <thead className="bg-slate-50 text-slate-600 font-semibold border-b border-slate-200 uppercase tracking-wider text-[11px]">
                <tr>
                  <th className="py-3 px-4">Priority</th>
                  <th className="py-3 px-4">Case Number</th>
                  <th className="py-3 px-4">Institution Name</th>
                  <th className="py-3 px-4">SLA Timer</th>
                  <th className="py-3 px-4">Docs / Findings</th>
                  <th className="py-3 px-4">{isAdmin ? 'Assigned Officer' : 'Status'}</th>
                  <th className="py-3 px-4 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredCases.map((c) => {
                  const priority = getPriorityBadge(c);
                  const sla = formatSlaCountdown(
                    c.sla_deadline_at,
                    c.sla_remaining_hours,
                    c.sla_status,
                    nowMs,
                  );
                  return (
                    <tr
                      key={c.id}
                      onClick={() => onSelectCase(c.id)}
                      className="hover:bg-blue-50/40 cursor-pointer transition"
                    >
                      <td className="py-3 px-4 whitespace-nowrap">
                        <span
                          className={`inline-block px-2 py-0.5 rounded border text-[10px] font-mono font-bold ${priority.cls}`}
                        >
                          {priority.label}
                        </span>
                      </td>
                      <td className="py-3 px-4 font-mono font-bold text-blue-900 whitespace-nowrap">
                        {c.case_number}
                      </td>
                      <td className="py-3 px-4 font-semibold text-slate-900">
                        {c.institution_name}
                        <span className="block text-[11px] text-slate-500 font-normal truncate max-w-xs">
                          {c.title}
                        </span>
                      </td>
                      <td className="py-3 px-4 whitespace-nowrap">
                        <span
                          className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full border text-[10px] font-mono ${sla.badgeClass}`}
                        >
                          <Clock size={11} />
                          {sla.label}
                        </span>
                      </td>
                      <td className="py-3 px-4 whitespace-nowrap">
                        <div className="flex items-center gap-2">
                          <span className="inline-flex items-center gap-1 font-mono text-slate-700">
                            <FileText size={13} className="text-slate-400" />
                            {c.document_count}
                          </span>
                          {(c.pending_findings_count ?? 0) > 0 ? (
                            <span className="inline-flex items-center gap-1 font-mono font-bold text-amber-700 bg-amber-50 px-1.5 py-0.5 rounded border border-amber-200 text-[10px]">
                              <AlertTriangle size={11} />
                              {c.pending_findings_count} pending
                            </span>
                          ) : c.finding_count > 0 ? (
                            <span className="text-emerald-700 font-mono text-[10px] font-semibold">
                              {c.finding_count} resolved
                            </span>
                          ) : (
                            <span className="text-slate-400 font-mono text-[10px]">0 flags</span>
                          )}
                        </div>
                      </td>
                      <td
                        className="py-3 px-4 whitespace-nowrap"
                        onClick={(e) => {
                          if (isAdmin) e.stopPropagation();
                        }}
                      >
                        {isAdmin ? (
                          <select
                            value={c.assigned_to_id ?? ''}
                            disabled={assigningCaseId === c.id}
                            onChange={(e) => void handleAssignCase(c.id, e.target.value)}
                            className="text-[11px] p-1.5 border border-slate-300 rounded-lg bg-white text-slate-800 font-medium focus:ring-2 focus:ring-indigo-500"
                          >
                            <option value="">Unassigned</option>
                            {reviewers.map((u) => (
                              <option key={u.id} value={u.id}>
                                {u.full_name} ({u.role})
                              </option>
                            ))}
                          </select>
                        ) : (
                          <StatusBadge status={c.status} size="sm" />
                        )}
                      </td>
                      <td className="py-3 px-4 text-right whitespace-nowrap">
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            onSelectCase(c.id);
                          }}
                          className="inline-flex items-center gap-1 px-3 py-1.5 bg-slate-100 hover:bg-blue-600 hover:text-white text-slate-700 rounded text-xs font-semibold transition"
                        >
                          Open Workspace <ArrowRight size={12} />
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </div>

      {/* New Case Modal */}
      {showModal && (
        <div className="fixed inset-0 z-50 bg-slate-950/60 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-xl shadow-2xl max-w-md w-full border border-slate-200 overflow-hidden">
            <div className="bg-slate-900 text-white p-4 flex items-center justify-between">
              <h3 className="text-sm font-bold">Register New Application Case</h3>
              <button onClick={() => setShowModal(false)} className="text-slate-400 hover:text-white">
                <X size={18} />
              </button>
            </div>

            <form onSubmit={handleCreateCase} className="p-6 space-y-4">
              {formError && (
                <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-rose-700 text-xs flex items-center gap-2">
                  <AlertTriangle size={16} className="shrink-0" />
                  <span>{formError}</span>
                </div>
              )}

              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  Case Number / File Identifier *
                </label>
                <input
                  type="text"
                  required
                  placeholder="e.g. CASE-2026-AICTE-099"
                  value={newCaseNumber}
                  onChange={(e) => setNewCaseNumber(e.target.value)}
                  className="w-full text-xs p-2.5 border border-slate-300 rounded-lg font-mono focus:ring-2 focus:ring-blue-500"
                />
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  Name of Institution *
                </label>
                <input
                  type="text"
                  required
                  placeholder="e.g. National Institute of Technology"
                  value={newInstitution}
                  onChange={(e) => setNewInstitution(e.target.value)}
                  className="w-full text-xs p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500"
                />
              </div>

              <div>
                <label className="block text-xs font-bold text-slate-700 mb-1">
                  Application Title / Description
                </label>
                <input
                  type="text"
                  placeholder="e.g. Extension of Approval 2025-26"
                  value={newTitle}
                  onChange={(e) => setNewTitle(e.target.value)}
                  className="w-full text-xs p-2.5 border border-slate-300 rounded-lg focus:ring-2 focus:ring-blue-500"
                />
              </div>

              <div className="flex items-center justify-end gap-2 pt-3 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setShowModal(false)}
                  className="px-4 py-2 text-xs font-medium text-slate-600 hover:bg-slate-100 rounded-lg"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={submitting}
                  className="px-4 py-2 text-xs font-bold bg-blue-700 hover:bg-blue-800 text-white rounded-lg shadow-sm transition disabled:opacity-50"
                >
                  {submitting ? 'Creating...' : 'Create Case'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
