import React, { useEffect, useState } from 'react';
import {
  api,
  Case,
  RulePreviewResult,
  ValidationRule,
} from '../api/client';
import { StatusBadge } from '../components/StatusBadge';
import {
  ShieldCheck,
  ToggleLeft,
  ToggleRight,
  Info,
  Plus,
  SlidersHorizontal,
  Code2,
  Play,
  Trash2,
  Download,
  Upload,
  X,
  CheckCircle2,
  AlertTriangle,
} from 'lucide-react';

type DynamicRuleType =
  | 'ratio_threshold'
  | 'numeric_threshold'
  | 'validity_window'
  | 'required_field';

interface RuleDraft {
  editingId: number | null;
  isBuiltin: boolean;
  rule_code: string;
  name: string;
  description: string;
  severity: 'Info' | 'Low' | 'Medium' | 'High' | 'Critical';
  version: string;
  rule_type: DynamicRuleType;
  doc_type: string;
  numerator_key: string;
  denominator_key: string;
  scale_factor: number;
  field_key: string;
  operator: '>=' | '<=' | '>' | '<' | '==' | '!=';
  threshold: number;
  unit_label: string;
  start_key: string;
  end_key: string;
  min_days: string;
  max_days: string;
  min_remaining_days: string;
  regex_pattern: string;
  builtin_params: Record<string, any>;
}

const DEFAULT_DRAFT: RuleDraft = {
  editingId: null,
  isBuiltin: false,
  rule_code: 'MIN_LAND_PER_SEAT',
  name: 'Minimum Land Area per Intake Seat',
  description:
    'Ensures institutional campus land area meets minimum acreage per sanctioned student seat.',
  severity: 'High',
  version: '1.0',
  rule_type: 'ratio_threshold',
  doc_type: '',
  numerator_key: 'land_area',
  denominator_key: 'intake_capacity',
  scale_factor: 1,
  field_key: 'land_area',
  operator: '>=',
  threshold: 0.02,
  unit_label: 'acres/seat',
  start_key: 'issue_date',
  end_key: 'valid_until',
  min_days: '365',
  max_days: '',
  min_remaining_days: '90',
  regex_pattern: '',
  builtin_params: {},
};

const TEMPLATES: Array<{ label: string; draft: Partial<RuleDraft> }> = [
  {
    label: 'Min Land Area / Seat',
    draft: {
      rule_code: 'MIN_LAND_PER_SEAT',
      name: 'Minimum Land Area per Intake Seat',
      description: 'Checks that campus land_area divided by intake_capacity meets policy ratio.',
      severity: 'High',
      rule_type: 'ratio_threshold',
      numerator_key: 'land_area',
      denominator_key: 'intake_capacity',
      scale_factor: 1,
      operator: '>=',
      threshold: 0.02,
      unit_label: 'acres/seat',
    },
  },
  {
    label: 'Min 1-Year Validity Window',
    draft: {
      rule_code: 'MIN_VALIDITY_WINDOW_365D',
      name: 'Minimum Certificate Validity Window',
      description: 'Requires issue_date to valid_until span >= 365 days and >= 90 days remaining.',
      severity: 'Medium',
      rule_type: 'validity_window',
      start_key: 'issue_date',
      end_key: 'valid_until',
      min_days: '365',
      max_days: '',
      min_remaining_days: '90',
    },
  },
  {
    label: 'Min Campus Land (2.5 Acres)',
    draft: {
      rule_code: 'MIN_CAMPUS_LAND_AREA',
      name: 'Minimum Campus Land Area',
      description: 'Verifies total campus land area is at least 2.5 Acres.',
      severity: 'High',
      rule_type: 'numeric_threshold',
      field_key: 'land_area',
      operator: '>=',
      threshold: 2.5,
      unit_label: 'Acres',
    },
  },
  {
    label: 'Mandatory AICTE ID Format',
    draft: {
      rule_code: 'AICTE_ID_FORMAT_REQUIRED',
      name: 'Mandatory AICTE Permanent ID Format',
      description: 'Ensures AICTE approval contains a valid numeric/hyphenated institution_id.',
      severity: 'Medium',
      rule_type: 'required_field',
      doc_type: 'aicte_approval',
      field_key: 'institution_id',
      regex_pattern: '^[0-9]+-[0-9]+$',
    },
  },
];

function buildParametersFromDraft(draft: RuleDraft): Record<string, any> {
  if (draft.isBuiltin) {
    return draft.builtin_params;
  }

  const base: Record<string, any> = {
    rule_type: draft.rule_type,
  };
  if (draft.doc_type.trim()) base.doc_type = draft.doc_type.trim();

  if (draft.rule_type === 'ratio_threshold') {
    base.numerator_key = draft.numerator_key;
    base.denominator_key = draft.denominator_key;
    base.scale_factor = Number(draft.scale_factor) || 1;
    base.operator = draft.operator;
    base.threshold = Number(draft.threshold);
    if (draft.unit_label.trim()) base.unit_label = draft.unit_label.trim();
  } else if (draft.rule_type === 'numeric_threshold') {
    base.field_key = draft.field_key;
    base.operator = draft.operator;
    base.threshold = Number(draft.threshold);
    if (draft.unit_label.trim()) base.unit_label = draft.unit_label.trim();
  } else if (draft.rule_type === 'validity_window') {
    base.start_key = draft.start_key || 'issue_date';
    base.end_key = draft.end_key || 'valid_until';
    if (draft.min_days !== '') base.min_days = Number(draft.min_days);
    if (draft.max_days !== '') base.max_days = Number(draft.max_days);
    if (draft.min_remaining_days !== '') {
      base.min_remaining_days = Number(draft.min_remaining_days);
    }
  } else if (draft.rule_type === 'required_field') {
    base.field_key = draft.field_key;
    if (draft.regex_pattern.trim()) base.regex_pattern = draft.regex_pattern.trim();
  }
  return base;
}

function ruleToDraft(rule: ValidationRule): RuleDraft {
  const params = rule.parameters ?? {};
  const ruleType = (params.rule_type as DynamicRuleType) || 'numeric_threshold';
  return {
    ...DEFAULT_DRAFT,
    editingId: rule.id,
    isBuiltin: Boolean(rule.is_builtin),
    rule_code: rule.rule_code,
    name: rule.name,
    description: rule.description,
    severity: (rule.severity as RuleDraft['severity']) || 'Medium',
    version: rule.version,
    rule_type: ruleType,
    doc_type: params.doc_type || '',
    numerator_key: params.numerator_key || 'land_area',
    denominator_key: params.denominator_key || 'intake_capacity',
    scale_factor: Number(params.scale_factor ?? 1),
    field_key: params.field_key || 'land_area',
    operator: params.operator || '>=',
    threshold: Number(params.threshold ?? 1),
    unit_label: params.unit_label || '',
    start_key: params.start_key || 'issue_date',
    end_key: params.end_key || 'valid_until',
    min_days: params.min_days !== undefined ? String(params.min_days) : '',
    max_days: params.max_days !== undefined ? String(params.max_days) : '',
    min_remaining_days:
      params.min_remaining_days !== undefined ? String(params.min_remaining_days) : '',
    regex_pattern: params.regex_pattern || '',
    builtin_params: { ...params },
  };
}

interface RulesPageProps {
  currentRole?: 'admin' | 'reviewer';
}

export const RulesPage: React.FC<RulesPageProps> = ({ currentRole = 'admin' }) => {
  const isAdmin = currentRole === 'admin';
  const [rules, setRules] = useState<ValidationRule[]>([]);
  const [cases, setCases] = useState<Case[]>([]);
  const [loading, setLoading] = useState(true);

  // Builder / Editor modal state
  const [showBuilder, setShowBuilder] = useState(false);
  const [builderTab, setBuilderTab] = useState<'form' | 'dsl'>('form');
  const [draft, setDraft] = useState<RuleDraft>(DEFAULT_DRAFT);
  const [dslFormat, setDslFormat] = useState<'yaml' | 'json'>('yaml');
  const [dslText, setDslText] = useState('');
  const [saving, setSaving] = useState(false);
  const [builderError, setBuilderError] = useState<string | null>(null);

  // Preview state
  const [previewCaseId, setPreviewCaseId] = useState<number>(1);
  const [previewing, setPreviewing] = useState(false);
  const [previewResult, setPreviewResult] = useState<RulePreviewResult | null>(null);

  // Export modal
  const [exportedRuleText, setExportedRuleText] = useState<{
    title: string;
    format: string;
    content: string;
  } | null>(null);

  useEffect(() => {
    void loadInitial();
  }, []);

  const loadInitial = async () => {
    try {
      setLoading(true);
      const [rulesData, casesData] = await Promise.all([api.getRules(), api.getCases()]);
      setRules(rulesData);
      setCases(casesData);
      if (casesData.length > 0) {
        setPreviewCaseId(casesData[0].id);
      }
    } catch (err) {
      console.error(err);
    } finally {
      setLoading(false);
    }
  };

  const syncDslFromDraft = (nextDraft: RuleDraft, fmt: 'json' | 'yaml' = dslFormat) => {
    const obj = {
      rule_code: nextDraft.rule_code,
      name: nextDraft.name,
      description: nextDraft.description,
      version: nextDraft.version,
      severity: nextDraft.severity,
      is_active: true,
      parameters: buildParametersFromDraft(nextDraft),
    };
    if (fmt === 'json') {
      setDslText(JSON.stringify(obj, null, 2));
    } else {
      const p = obj.parameters;
      const paramLines = Object.entries(p)
        .map(([k, v]) => `  ${k}: ${JSON.stringify(v)}`)
        .join('\n');
      setDslText(
        `rule_code: ${obj.rule_code}\nname: ${JSON.stringify(obj.name)}\ndescription: ${JSON.stringify(
          obj.description,
        )}\nversion: "${obj.version}"\nseverity: ${obj.severity}\nis_active: true\nparameters:\n${paramLines}`,
      );
    }
  };

  const openNewBuilder = (initialTab: 'form' | 'dsl' = 'form') => {
    setDraft(DEFAULT_DRAFT);
    setBuilderTab(initialTab);
    setPreviewResult(null);
    setBuilderError(null);
    syncDslFromDraft(DEFAULT_DRAFT);
    setShowBuilder(true);
  };

  const openEditRule = (rule: ValidationRule) => {
    const nextDraft = ruleToDraft(rule);
    setDraft(nextDraft);
    setBuilderTab('form');
    setPreviewResult(null);
    setBuilderError(null);
    syncDslFromDraft(nextDraft);
    setShowBuilder(true);
  };

  const applyTemplate = (tpl: Partial<RuleDraft>) => {
    const merged: RuleDraft = { ...DEFAULT_DRAFT, ...tpl };
    setDraft(merged);
    setPreviewResult(null);
    setBuilderError(null);
    syncDslFromDraft(merged);
  };

  const toggleRuleActive = async (rule: ValidationRule) => {
    try {
      const updated = await api.updateRule(rule.id, { is_active: !rule.is_active });
      setRules((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
    } catch (err: any) {
      alert(`Update failed: ${err.message}`);
    }
  };

  const handleDeleteRule = async (rule: ValidationRule) => {
    if (!confirm(`Delete custom rule '${rule.rule_code}'?`)) return;
    try {
      await api.deleteRule(rule.id);
      setRules((prev) => prev.filter((r) => r.id !== rule.id));
    } catch (err: any) {
      alert(`Delete failed: ${err.message}`);
    }
  };

  const handleExportRule = async (rule: ValidationRule, fmt: 'yaml' | 'json') => {
    try {
      const res = await api.exportRule(rule.id, fmt);
      setExportedRuleText({
        title: `${rule.rule_code} (${fmt.toUpperCase()})`,
        format: fmt,
        content: res.content,
      });
    } catch (err: any) {
      alert(`Export failed: ${err.message}`);
    }
  };

  const handlePreview = async () => {
    if (!previewCaseId) return;
    try {
      setPreviewing(true);
      setBuilderError(null);
      const res = await api.previewRule({
        case_id: previewCaseId,
        rule_code: draft.rule_code,
        name: draft.name,
        description: draft.description,
        severity: draft.severity,
        parameters: buildParametersFromDraft(draft),
      });
      setPreviewResult(res);
    } catch (err: any) {
      setBuilderError(err.message || 'Preview failed');
    } finally {
      setPreviewing(false);
    }
  };

  const handleSaveRule = async (e: React.FormEvent) => {
    e.preventDefault();
    setSaving(true);
    setBuilderError(null);
    try {
      if (builderTab === 'dsl') {
        const saved = await api.importRule(dslFormat, dslText, true);
        setRules((prev) => {
          const exists = prev.some((r) => r.id === saved.id);
          return exists ? prev.map((r) => (r.id === saved.id ? saved : r)) : [...prev, saved];
        });
      } else if (draft.editingId !== null) {
        const params = buildParametersFromDraft(draft);
        const updated = await api.updateRule(draft.editingId, {
          name: draft.name,
          description: draft.description,
          severity: draft.severity,
          parameters: params,
        });
        setRules((prev) => prev.map((r) => (r.id === updated.id ? updated : r)));
      } else {
        const created = await api.createRule({
          rule_code: draft.rule_code.trim().toUpperCase(),
          name: draft.name.trim(),
          description: draft.description.trim(),
          version: draft.version.trim() || '1.0',
          is_active: true,
          severity: draft.severity,
          parameters: buildParametersFromDraft(draft),
        });
        setRules((prev) => [...prev, created]);
      }
      setShowBuilder(false);
    } catch (err: any) {
      setBuilderError(err.message || 'Failed to save rule');
    } finally {
      setSaving(false);
    }
  };

  return (
    <div className="space-y-6">
      {/* Header */}
      <div className="flex flex-wrap items-center justify-between gap-4">
        <div>
          <h1 className="text-xl font-bold text-slate-900 flex items-center gap-2">
            <ShieldCheck size={22} className="text-blue-700" />
            Dynamic Policy & Validation Rule Registry
          </h1>
          <p className="text-xs text-slate-500 mt-0.5">
            Adjust built-in thresholds or author new no-code rules via UI forms, JSON, or YAML without redeploying code.
          </p>
        </div>

        {isAdmin ? (
          <div className="flex items-center gap-2">
            <button
              onClick={() => openNewBuilder('dsl')}
              className="flex items-center gap-1.5 px-3.5 py-2 text-xs font-bold bg-slate-800 hover:bg-slate-700 text-white rounded-lg shadow-sm transition"
            >
              <Upload size={14} />
              Import JSON / YAML
            </button>
            <button
              onClick={() => openNewBuilder('form')}
              className="flex items-center gap-1.5 px-3.5 py-2 text-xs font-bold bg-blue-700 hover:bg-blue-800 text-white rounded-lg shadow-sm transition"
            >
              <Plus size={15} />
              New Policy Rule (No-Code)
            </button>
          </div>
        ) : (
          <span className="px-3 py-1.5 rounded-lg bg-amber-50 border border-amber-200 text-amber-900 text-xs font-semibold">
            Read-Only Policy Reference · Admin role required to edit rules
          </span>
        )}
      </div>

      {/* Rules List */}
      <div className="bg-white rounded-xl border border-slate-200 shadow-sm overflow-hidden">
        {loading ? (
          <div className="p-12 text-center text-xs text-slate-500">Loading rules...</div>
        ) : (
          <div className="divide-y divide-slate-100">
            {rules.map((r) => (
              <div
                key={r.id}
                className="p-5 flex flex-wrap items-center justify-between gap-4 hover:bg-slate-50"
              >
                <div className="space-y-1.5 max-w-2xl">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-xs font-bold text-blue-900 bg-blue-50 px-2 py-0.5 rounded border border-blue-200">
                      {r.rule_code}
                    </span>
                    <span className="font-mono text-xs text-slate-500">v{r.version}</span>
                    <StatusBadge status={r.severity} size="sm" />
                    <span
                      className={`text-[10px] font-semibold px-2 py-0.5 rounded-full border ${
                        r.is_builtin
                          ? 'bg-slate-100 text-slate-600 border-slate-200'
                          : 'bg-violet-50 text-violet-700 border-violet-200'
                      }`}
                    >
                      {r.is_builtin ? 'Built-in Engine' : 'Custom No-Code Rule'}
                    </span>
                  </div>
                  <h3 className="text-sm font-bold text-slate-900">{r.name}</h3>
                  <p className="text-xs text-slate-600 leading-relaxed">{r.description}</p>

                  {r.parameters && Object.keys(r.parameters).length > 0 && (
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      {Object.entries(r.parameters).map(([k, v]) => (
                        <span
                          key={k}
                          className="font-mono text-[10px] bg-slate-100 text-slate-700 px-2 py-0.5 rounded border border-slate-200"
                        >
                          {k}: {typeof v === 'object' ? JSON.stringify(v) : String(v)}
                        </span>
                      ))}
                    </div>
                  )}
                </div>

                <div className="flex flex-wrap items-center gap-2.5">
                  {isAdmin && (
                    <button
                      onClick={() => openEditRule(r)}
                      className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-semibold bg-white border border-slate-200 hover:border-blue-300 text-slate-700 rounded-lg transition"
                      title="Adjust thresholds or parameters"
                    >
                      <SlidersHorizontal size={13} />
                      {r.is_builtin ? 'Thresholds' : 'Edit Rule'}
                    </button>
                  )}

                  <button
                    onClick={() => handleExportRule(r, 'yaml')}
                    className="inline-flex items-center gap-1 px-2.5 py-1.5 text-xs font-semibold bg-white border border-slate-200 hover:border-slate-300 text-slate-600 rounded-lg transition"
                    title="Export YAML"
                  >
                    <Download size={13} />
                    YAML
                  </button>

                  {isAdmin && !r.is_builtin && (
                    <button
                      onClick={() => handleDeleteRule(r)}
                      className="p-1.5 text-rose-600 hover:bg-rose-50 rounded-lg transition"
                      title="Delete custom rule"
                    >
                      <Trash2 size={15} />
                    </button>
                  )}

                  <span
                    className={`text-xs font-bold ml-1 ${
                      r.is_active ? 'text-emerald-700' : 'text-slate-400'
                    }`}
                  >
                    {r.is_active ? 'ACTIVE' : 'DISABLED'}
                  </span>
                  {isAdmin && (
                    <button
                      onClick={() => toggleRuleActive(r)}
                      className="text-slate-400 hover:text-blue-600 transition"
                      title={r.is_active ? 'Disable rule' : 'Enable rule'}
                    >
                      {r.is_active ? (
                        <ToggleRight size={32} className="text-blue-600" />
                      ) : (
                        <ToggleLeft size={32} className="text-slate-300" />
                      )}
                    </button>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Immutability Notice */}
      <div className="p-4 bg-slate-100 rounded-xl border border-slate-200 text-xs text-slate-600 flex items-start gap-2.5">
        <Info size={16} className="text-slate-500 shrink-0 mt-0.5" />
        <div>
          <span className="font-semibold text-slate-800">Versioned Audit Guarantee: </span>
          Updating thresholds or rule specs automatically increments the rule minor version and invalidates stale analysis hashes so historical findings retain their exact Rule ID and Version.
        </div>
      </div>

      {/* Export YAML/JSON Modal */}
      {exportedRuleText && (
        <div className="fixed inset-0 z-50 bg-slate-950/60 backdrop-blur-sm flex items-center justify-center p-4">
          <div className="bg-white rounded-xl shadow-xl max-w-xl w-full p-5 space-y-3">
            <div className="flex items-center justify-between">
              <h3 className="text-sm font-bold text-slate-900">
                Exported Rule Definition: {exportedRuleText.title}
              </h3>
              <button
                onClick={() => setExportedRuleText(null)}
                className="text-slate-400 hover:text-slate-600"
              >
                <X size={18} />
              </button>
            </div>
            <textarea
              readOnly
              rows={12}
              value={exportedRuleText.content}
              className="w-full font-mono text-xs p-3 bg-slate-900 text-emerald-300 rounded-lg border border-slate-700"
            />
            <div className="flex justify-end gap-2">
              <button
                onClick={() => navigator.clipboard.writeText(exportedRuleText.content)}
                className="px-3 py-1.5 text-xs font-bold bg-blue-700 text-white rounded-lg"
              >
                Copy to Clipboard
              </button>
              <button
                onClick={() => setExportedRuleText(null)}
                className="px-3 py-1.5 text-xs text-slate-600 hover:bg-slate-100 rounded-lg"
              >
                Close
              </button>
            </div>
          </div>
        </div>
      )}

      {/* No-Code / JSON / YAML Rule Builder Modal */}
      {showBuilder && (
        <div className="fixed inset-0 z-50 bg-slate-950/60 backdrop-blur-sm flex items-center justify-center p-4 overflow-y-auto">
          <div className="bg-white rounded-xl shadow-2xl max-w-3xl w-full p-6 space-y-4 my-8">
            <div className="flex items-center justify-between border-b border-slate-100 pb-3">
              <div>
                <h2 className="text-base font-bold text-slate-900 flex items-center gap-2">
                  <SlidersHorizontal size={18} className="text-blue-700" />
                  {draft.editingId !== null
                    ? `Configure Rule: ${draft.rule_code}`
                    : 'No-Code Dynamic Policy Rule Builder'}
                </h2>
                <p className="text-xs text-slate-500 mt-0.5">
                  Configure thresholds visually or paste JSON/YAML policy definitions and dry-run against a case.
                </p>
              </div>
              <button
                onClick={() => setShowBuilder(false)}
                className="text-slate-400 hover:text-slate-600"
              >
                <X size={20} />
              </button>
            </div>

            {/* Mode Switcher */}
            {!draft.isBuiltin && (
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-1 bg-slate-100 p-1 rounded-lg text-xs font-semibold">
                  <button
                    type="button"
                    onClick={() => setBuilderTab('form')}
                    className={`px-3 py-1.5 rounded-md transition ${
                      builderTab === 'form' ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-600'
                    }`}
                  >
                    Visual Form Builder
                  </button>
                  <button
                    type="button"
                    onClick={() => {
                      syncDslFromDraft(draft, dslFormat);
                      setBuilderTab('dsl');
                    }}
                    className={`flex items-center gap-1 px-3 py-1.5 rounded-md transition ${
                      builderTab === 'dsl' ? 'bg-white text-blue-700 shadow-sm' : 'text-slate-600'
                    }`}
                  >
                    <Code2 size={14} />
                    JSON / YAML Editor
                  </button>
                </div>

                {draft.editingId === null && (
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span className="text-[11px] font-semibold text-slate-500">Templates:</span>
                    {TEMPLATES.map((tpl) => (
                      <button
                        key={tpl.label}
                        type="button"
                        onClick={() => applyTemplate(tpl.draft)}
                        className="text-[11px] px-2 py-1 rounded bg-blue-50 hover:bg-blue-100 text-blue-800 border border-blue-200 font-medium transition"
                      >
                        {tpl.label}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            )}

            {builderError && (
              <div className="p-3 rounded-lg bg-rose-50 border border-rose-200 text-xs text-rose-800 flex items-center gap-2">
                <AlertTriangle size={15} className="shrink-0" />
                {builderError}
              </div>
            )}

            <form onSubmit={handleSaveRule} className="space-y-4">
              {builderTab === 'dsl' && !draft.isBuiltin ? (
                <div className="space-y-2">
                  <div className="flex items-center justify-between">
                    <label className="text-xs font-semibold text-slate-700">
                      Rule Definition ({dslFormat.toUpperCase()})
                    </label>
                    <div className="flex items-center gap-2 text-xs">
                      <button
                        type="button"
                        onClick={() => {
                          setDslFormat('yaml');
                          syncDslFromDraft(draft, 'yaml');
                        }}
                        className={`px-2 py-0.5 rounded border ${
                          dslFormat === 'yaml'
                            ? 'bg-slate-800 text-white border-slate-800'
                            : 'bg-white text-slate-600 border-slate-300'
                        }`}
                      >
                        YAML
                      </button>
                      <button
                        type="button"
                        onClick={() => {
                          setDslFormat('json');
                          syncDslFromDraft(draft, 'json');
                        }}
                        className={`px-2 py-0.5 rounded border ${
                          dslFormat === 'json'
                            ? 'bg-slate-800 text-white border-slate-800'
                            : 'bg-white text-slate-600 border-slate-300'
                        }`}
                      >
                        JSON
                      </button>
                    </div>
                  </div>
                  <textarea
                    value={dslText}
                    onChange={(e) => setDslText(e.target.value)}
                    rows={13}
                    className="w-full font-mono text-xs p-3 rounded-lg bg-slate-950 text-emerald-300 border border-slate-800 focus:ring-2 focus:ring-blue-500"
                  />
                </div>
              ) : draft.isBuiltin ? (
                <div className="space-y-3 bg-slate-50 p-4 rounded-xl border border-slate-200">
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Severity
                      </label>
                      <select
                        value={draft.severity}
                        onChange={(e) =>
                          setDraft({ ...draft, severity: e.target.value as RuleDraft['severity'] })
                        }
                        className="w-full text-xs p-2 border border-slate-300 rounded-lg bg-white"
                      >
                        {['Info', 'Low', 'Medium', 'High', 'Critical'].map((s) => (
                          <option key={s} value={s}>
                            {s}
                          </option>
                        ))}
                      </select>
                    </div>
                    {draft.rule_code === 'CROSS_DOC_VALUE_MISMATCH' && (
                      <div>
                        <label className="block text-xs font-semibold text-slate-700 mb-1">
                          Fuzzy Name Match Threshold (%)
                        </label>
                        <input
                          type="number"
                          step="1"
                          min="0"
                          max="100"
                          value={draft.builtin_params.fuzzy_match_threshold ?? 85}
                          onChange={(e) =>
                            setDraft({
                              ...draft,
                              builtin_params: {
                                ...draft.builtin_params,
                                fuzzy_match_threshold: Number(e.target.value),
                              },
                            })
                          }
                          className="w-full text-xs p-2 border border-slate-300 rounded-lg font-mono"
                        />
                      </div>
                    )}
                    {draft.rule_code === 'EVIDENCE_EXPIRED' && (
                      <div>
                        <label className="block text-xs font-semibold text-slate-700 mb-1">
                          Min Remaining Validity Days (from Review Date)
                        </label>
                        <input
                          type="number"
                          step="1"
                          value={draft.builtin_params.min_remaining_days ?? 0}
                          onChange={(e) =>
                            setDraft({
                              ...draft,
                              builtin_params: {
                                ...draft.builtin_params,
                                min_remaining_days: Number(e.target.value),
                              },
                            })
                          }
                          className="w-full text-xs p-2 border border-slate-300 rounded-lg font-mono"
                        />
                      </div>
                    )}
                    {draft.rule_code === 'LOW_CONFIDENCE_EXTRACTION' && (
                      <div>
                        <label className="block text-xs font-semibold text-slate-700 mb-1">
                          Minimum OCR Confidence Threshold (0.0 – 1.0)
                        </label>
                        <input
                          type="number"
                          step="0.05"
                          min="0"
                          max="1"
                          value={draft.builtin_params.min_confidence ?? 0.65}
                          onChange={(e) =>
                            setDraft({
                              ...draft,
                              builtin_params: {
                                ...draft.builtin_params,
                                min_confidence: Number(e.target.value),
                              },
                            })
                          }
                          className="w-full text-xs p-2 border border-slate-300 rounded-lg font-mono"
                        />
                      </div>
                    )}
                  </div>
                </div>
              ) : (
                <div className="space-y-4">
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Rule Code (UPPER_SNAKE)
                      </label>
                      <input
                        type="text"
                        required
                        disabled={draft.editingId !== null}
                        value={draft.rule_code}
                        onChange={(e) =>
                          setDraft({ ...draft, rule_code: e.target.value.toUpperCase() })
                        }
                        className="w-full text-xs p-2 border border-slate-300 rounded-lg font-mono disabled:bg-slate-100"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Rule Name
                      </label>
                      <input
                        type="text"
                        required
                        value={draft.name}
                        onChange={(e) => setDraft({ ...draft, name: e.target.value })}
                        className="w-full text-xs p-2 border border-slate-300 rounded-lg"
                      />
                    </div>
                    <div>
                      <label className="block text-xs font-semibold text-slate-700 mb-1">
                        Severity
                      </label>
                      <select
                        value={draft.severity}
                        onChange={(e) =>
                          setDraft({ ...draft, severity: e.target.value as RuleDraft['severity'] })
                        }
                        className="w-full text-xs p-2 border border-slate-300 rounded-lg bg-white"
                      >
                        {['Info', 'Low', 'Medium', 'High', 'Critical'].map((s) => (
                          <option key={s} value={s}>
                            {s}
                          </option>
                        ))}
                      </select>
                    </div>
                  </div>

                  <div>
                    <label className="block text-xs font-semibold text-slate-700 mb-1">
                      Policy Description
                    </label>
                    <input
                      type="text"
                      required
                      value={draft.description}
                      onChange={(e) => setDraft({ ...draft, description: e.target.value })}
                      className="w-full text-xs p-2 border border-slate-300 rounded-lg"
                    />
                  </div>

                  <div className="bg-slate-50 p-4 rounded-xl border border-slate-200 space-y-3">
                    <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
                      <div>
                        <label className="block text-xs font-semibold text-slate-700 mb-1">
                          Rule Logic Type
                        </label>
                        <select
                          value={draft.rule_type}
                          onChange={(e) =>
                            setDraft({ ...draft, rule_type: e.target.value as DynamicRuleType })
                          }
                          className="w-full text-xs p-2 border border-slate-300 rounded-lg bg-white"
                        >
                          <option value="ratio_threshold">
                            Ratio Threshold (e.g., Land Area / Intake Seat)
                          </option>
                          <option value="numeric_threshold">
                            Numeric Threshold (e.g., Min Land Area / Max Intake)
                          </option>
                          <option value="validity_window">
                            Validity Window (Min/Max Days or Remaining Window)
                          </option>
                          <option value="required_field">
                            Required Field / Regex Format Check
                          </option>
                        </select>
                      </div>
                      <div>
                        <label className="block text-xs font-semibold text-slate-700 mb-1">
                          Document Type Filter (Optional)
                        </label>
                        <input
                          type="text"
                          placeholder="e.g. aicte_approval (blank = all docs)"
                          value={draft.doc_type}
                          onChange={(e) => setDraft({ ...draft, doc_type: e.target.value })}
                          className="w-full text-xs p-2 border border-slate-300 rounded-lg font-mono"
                        />
                      </div>
                    </div>

                    {draft.rule_type === 'ratio_threshold' && (
                      <div className="grid grid-cols-2 sm:grid-cols-5 gap-2.5">
                        <div>
                          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                            Numerator Field
                          </label>
                          <input
                            type="text"
                            value={draft.numerator_key}
                            onChange={(e) => setDraft({ ...draft, numerator_key: e.target.value })}
                            className="w-full text-xs p-2 border border-slate-300 rounded-lg font-mono"
                          />
                        </div>
                        <div>
                          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                            Denominator Field
                          </label>
                          <input
                            type="text"
                            value={draft.denominator_key}
                            onChange={(e) =>
                              setDraft({ ...draft, denominator_key: e.target.value })
                            }
                            className="w-full text-xs p-2 border border-slate-300 rounded-lg font-mono"
                          />
                        </div>
                        <div>
                          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                            Operator
                          </label>
                          <select
                            value={draft.operator}
                            onChange={(e) =>
                              setDraft({
                                ...draft,
                                operator: e.target.value as RuleDraft['operator'],
                              })
                            }
                            className="w-full text-xs p-2 border border-slate-300 rounded-lg bg-white font-mono"
                          >
                            {['>=', '<=', '>', '<', '==', '!='].map((op) => (
                              <option key={op} value={op}>
                                {op}
                              </option>
                            ))}
                          </select>
                        </div>
                        <div>
                          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                            Threshold
                          </label>
                          <input
                            type="number"
                            step="any"
                            value={draft.threshold}
                            onChange={(e) =>
                              setDraft({ ...draft, threshold: Number(e.target.value) })
                            }
                            className="w-full text-xs p-2 border border-slate-300 rounded-lg font-mono"
                          />
                        </div>
                        <div>
                          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                            Unit Label
                          </label>
                          <input
                            type="text"
                            placeholder="acres/seat"
                            value={draft.unit_label}
                            onChange={(e) => setDraft({ ...draft, unit_label: e.target.value })}
                            className="w-full text-xs p-2 border border-slate-300 rounded-lg font-mono"
                          />
                        </div>
                      </div>
                    )}

                    {draft.rule_type === 'numeric_threshold' && (
                      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5">
                        <div>
                          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                            Field Key
                          </label>
                          <input
                            type="text"
                            value={draft.field_key}
                            onChange={(e) => setDraft({ ...draft, field_key: e.target.value })}
                            className="w-full text-xs p-2 border border-slate-300 rounded-lg font-mono"
                          />
                        </div>
                        <div>
                          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                            Operator
                          </label>
                          <select
                            value={draft.operator}
                            onChange={(e) =>
                              setDraft({
                                ...draft,
                                operator: e.target.value as RuleDraft['operator'],
                              })
                            }
                            className="w-full text-xs p-2 border border-slate-300 rounded-lg bg-white font-mono"
                          >
                            {['>=', '<=', '>', '<', '==', '!='].map((op) => (
                              <option key={op} value={op}>
                                {op}
                              </option>
                            ))}
                          </select>
                        </div>
                        <div>
                          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                            Threshold
                          </label>
                          <input
                            type="number"
                            step="any"
                            value={draft.threshold}
                            onChange={(e) =>
                              setDraft({ ...draft, threshold: Number(e.target.value) })
                            }
                            className="w-full text-xs p-2 border border-slate-300 rounded-lg font-mono"
                          />
                        </div>
                        <div>
                          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                            Unit
                          </label>
                          <input
                            type="text"
                            value={draft.unit_label}
                            onChange={(e) => setDraft({ ...draft, unit_label: e.target.value })}
                            className="w-full text-xs p-2 border border-slate-300 rounded-lg font-mono"
                          />
                        </div>
                      </div>
                    )}

                    {draft.rule_type === 'validity_window' && (
                      <div className="grid grid-cols-2 sm:grid-cols-3 gap-2.5">
                        <div>
                          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                            Min Duration (Days)
                          </label>
                          <input
                            type="number"
                            value={draft.min_days}
                            onChange={(e) => setDraft({ ...draft, min_days: e.target.value })}
                            className="w-full text-xs p-2 border border-slate-300 rounded-lg font-mono"
                          />
                        </div>
                        <div>
                          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                            Max Duration (Days)
                          </label>
                          <input
                            type="number"
                            value={draft.max_days}
                            onChange={(e) => setDraft({ ...draft, max_days: e.target.value })}
                            className="w-full text-xs p-2 border border-slate-300 rounded-lg font-mono"
                          />
                        </div>
                        <div>
                          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                            Min Remaining Days
                          </label>
                          <input
                            type="number"
                            value={draft.min_remaining_days}
                            onChange={(e) =>
                              setDraft({ ...draft, min_remaining_days: e.target.value })
                            }
                            className="w-full text-xs p-2 border border-slate-300 rounded-lg font-mono"
                          />
                        </div>
                      </div>
                    )}

                    {draft.rule_type === 'required_field' && (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
                        <div>
                          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                            Required Field Key
                          </label>
                          <input
                            type="text"
                            value={draft.field_key}
                            onChange={(e) => setDraft({ ...draft, field_key: e.target.value })}
                            className="w-full text-xs p-2 border border-slate-300 rounded-lg font-mono"
                          />
                        </div>
                        <div>
                          <label className="block text-[11px] font-semibold text-slate-600 mb-1">
                            Optional Regex Pattern
                          </label>
                          <input
                            type="text"
                            placeholder="e.g. ^[0-9]+-[0-9]+$"
                            value={draft.regex_pattern}
                            onChange={(e) => setDraft({ ...draft, regex_pattern: e.target.value })}
                            className="w-full text-xs p-2 border border-slate-300 rounded-lg font-mono"
                          />
                        </div>
                      </div>
                    )}
                  </div>
                </div>
              )}

              {/* Live Dry-Run Test Panel */}
              {cases.length > 0 && builderTab === 'form' && (
                <div className="bg-blue-50/70 border border-blue-200 rounded-xl p-3 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 text-xs">
                      <span className="font-semibold text-blue-950">Dry-Run Test on Case:</span>
                      <select
                        value={previewCaseId}
                        onChange={(e) => setPreviewCaseId(Number(e.target.value))}
                        className="text-xs p-1.5 border border-blue-200 rounded bg-white font-mono"
                      >
                        {cases.map((c) => (
                          <option key={c.id} value={c.id}>
                            {c.case_number} — {c.institution_name}
                          </option>
                        ))}
                      </select>
                    </div>
                    <button
                      type="button"
                      onClick={handlePreview}
                      disabled={previewing}
                      className="inline-flex items-center gap-1.5 px-3 py-1.5 text-xs font-bold bg-blue-700 hover:bg-blue-800 text-white rounded-lg transition disabled:opacity-50"
                    >
                      <Play size={12} fill="currentColor" />
                      {previewing ? 'Evaluating...' : 'Test Rule Now'}
                    </button>
                  </div>

                  {previewResult && (
                    <div className="bg-white rounded-lg border border-blue-100 p-2.5 text-xs">
                      {previewResult.finding_count === 0 ? (
                        <div className="flex items-center gap-1.5 text-emerald-700 font-semibold">
                          <CheckCircle2 size={14} />
                          0 findings triggered on {previewResult.case_number} (compliant with threshold).
                        </div>
                      ) : (
                        <div className="space-y-1">
                          <div className="font-bold text-amber-800">
                            Triggered {previewResult.finding_count} finding(s) on{' '}
                            {previewResult.case_number}:
                          </div>
                          {previewResult.findings.map((f, i) => (
                            <div key={i} className="text-[11px] text-slate-700 bg-amber-50/70 p-2 rounded">
                              <span className="font-semibold">{f.title}:</span> {f.explanation}
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}

              <div className="flex items-center justify-end gap-2 pt-2 border-t border-slate-100">
                <button
                  type="button"
                  onClick={() => setShowBuilder(false)}
                  className="px-4 py-2 text-xs text-slate-600 hover:bg-slate-100 rounded-lg"
                >
                  Cancel
                </button>
                <button
                  type="submit"
                  disabled={saving}
                  className="px-4 py-2 text-xs font-bold bg-blue-700 hover:bg-blue-800 text-white rounded-lg shadow-sm disabled:opacity-50"
                >
                  {saving
                    ? 'Saving...'
                    : builderTab === 'dsl'
                    ? 'Import & Activate Rule'
                    : draft.editingId !== null
                    ? 'Save Rule & Bump Version'
                    : 'Create & Activate Rule'}
                </button>
              </div>
            </form>
          </div>
        </div>
      )}
    </div>
  );
};
