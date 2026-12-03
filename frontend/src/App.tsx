import React, { useEffect, useState } from 'react';
import { api } from './api/client';
import { DashboardPage } from './pages/DashboardPage';
import { CasesPage } from './pages/CasesPage';
import { CaseWorkspacePage } from './pages/CaseWorkspacePage';
import { BenchmarkLab } from './components/BenchmarkLab';
import { RulesPage } from './pages/RulesPage';
import { WhatIfSimulatorPage } from './pages/WhatIfSimulatorPage';
import {
  ShieldCheck,
  LayoutDashboard,
  FolderOpen,
  BarChart2,
  Sliders,
  User,
  ExternalLink,
  GitCompareArrows,
} from 'lucide-react';

export function App() {
  const [currentNav, setCurrentNav] = useState<'dashboard' | 'cases' | 'workspace' | 'benchmarks' | 'rules' | 'whatif'>('dashboard');
  const [selectedCaseId, setSelectedCaseId] = useState<number | null>(1);
  const [currentRole, setCurrentRole] = useState<'admin' | 'reviewer'>('reviewer');
  const [currentUserId, setCurrentUserId] = useState<number | null>(null);
  const [authReady, setAuthReady] = useState(false);

  const authenticatePersona = async (role: 'admin' | 'reviewer') => {
    try {
      const authRes =
        role === 'admin'
          ? await api.login('admin@veritrace.gov.in', 'admin123')
          : await api.login('officer@veritrace.gov.in', 'officer123');
      setCurrentUserId(authRes.user_id);
      setCurrentRole(role);
    } catch {
      setCurrentRole(role);
    } finally {
      setAuthReady(true);
    }
  };

  useEffect(() => {
    void authenticatePersona('reviewer');
  }, []);

  const handleRoleChange = (role: 'admin' | 'reviewer') => {
    setAuthReady(false);
    void authenticatePersona(role);
  };

  const handleSelectCase = (id: number) => {
    setSelectedCaseId(id);
    setCurrentNav('workspace');
  };

  return (
    <div className="min-h-screen bg-slate-100 flex flex-col text-slate-900 font-sans">
      {/* Top Government-Grade Navy Header */}
      <header className="bg-slate-950 text-white border-b border-slate-800 sticky top-0 z-50 shadow-md">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8">
          <div className="flex items-center justify-between h-16">
            {/* Logo / Brand */}
            <div className="flex items-center gap-3">
              <div className="w-9 h-9 rounded-lg bg-blue-600 flex items-center justify-center shadow-lg text-white font-black text-lg tracking-wider">
                VT
              </div>
              <div>
                <div className="flex items-center gap-2">
                  <span className="font-extrabold text-base tracking-tight text-white">
                    VeriTrace
                  </span>
                  <span className="text-[10px] font-mono uppercase bg-blue-900 text-blue-200 px-1.5 py-0.5 rounded border border-blue-700">
                    SIH 2026 · PS 26261
                  </span>
                </div>
                <span className="text-[11px] text-slate-400 block -mt-0.5">
                  AI-Powered Application Validation Decision-Support
                </span>
              </div>
            </div>

            {/* Navigation Tabs */}
            <nav className="hidden md:flex items-center gap-1 text-xs font-semibold">
              <button
                onClick={() => setCurrentNav('dashboard')}
                className={`flex items-center gap-1.5 px-3 py-2 rounded-lg transition ${
                  currentNav === 'dashboard'
                    ? 'bg-slate-800 text-white'
                    : 'text-slate-300 hover:text-white hover:bg-slate-900'
                }`}
              >
                <LayoutDashboard size={15} />
                {currentRole === 'admin' ? 'Governance Dashboard' : 'My Overview'}
              </button>

              <button
                onClick={() => setCurrentNav('cases')}
                className={`flex items-center gap-1.5 px-3 py-2 rounded-lg transition ${
                  currentNav === 'cases' || currentNav === 'workspace'
                    ? 'bg-slate-800 text-white'
                    : 'text-slate-300 hover:text-white hover:bg-slate-900'
                }`}
              >
                <FolderOpen size={15} />
                {currentRole === 'admin' ? 'All Cases & Assignment' : 'My Assigned Queue'}
              </button>

              {currentRole === 'admin' && (
                <button
                  onClick={() => setCurrentNav('benchmarks')}
                  className={`flex items-center gap-1.5 px-3 py-2 rounded-lg transition ${
                    currentNav === 'benchmarks'
                      ? 'bg-slate-800 text-white'
                      : 'text-slate-300 hover:text-white hover:bg-slate-900'
                  }`}
                >
                  <BarChart2 size={15} />
                  Honest Benchmark Lab
                </button>
              )}

              <button
                onClick={() => setCurrentNav('rules')}
                className={`flex items-center gap-1.5 px-3 py-2 rounded-lg transition ${
                  currentNav === 'rules'
                    ? 'bg-slate-800 text-white'
                    : 'text-slate-300 hover:text-white hover:bg-slate-900'
                }`}
              >
                <Sliders size={15} />
                {currentRole === 'admin' ? 'Rule Builder' : 'Policy Rules (View)'}
              </button>

              <button
                onClick={() => setCurrentNav('whatif')}
                className={`flex items-center gap-1.5 px-3 py-2 rounded-lg transition ${
                  currentNav === 'whatif'
                    ? 'bg-slate-800 text-white'
                    : 'text-slate-300 hover:text-white hover:bg-slate-900'
                }`}
              >
                <GitCompareArrows size={15} />
                What-if Simulator
              </button>
            </nav>

            {/* User Role Switcher for Live Demo convenience */}
            <div className="flex items-center gap-3">
              <div className="text-right hidden sm:block">
                <span className="text-[10px] text-slate-400 block">
                  {currentRole === 'admin' ? 'ADMIN GOVERNANCE VIEW' : 'REVIEWER QUEUE VIEW'}
                </span>
                <span className="text-xs font-bold text-slate-200 flex items-center justify-end gap-1.5">
                  <span
                    className={`w-2 h-2 rounded-full ${
                      currentRole === 'admin' ? 'bg-indigo-400' : 'bg-emerald-400'
                    }`}
                  />
                  {currentRole === 'admin' ? 'Chief Scrutiny Officer' : 'Verification Reviewer'}
                </span>
              </div>

              <select
                value={currentRole}
                onChange={(e) => handleRoleChange(e.target.value as 'admin' | 'reviewer')}
                className={`border text-xs rounded-lg px-2.5 py-1.5 focus:outline-none focus:ring-1 focus:ring-blue-500 font-mono ${
                  currentRole === 'admin'
                    ? 'bg-indigo-950 border-indigo-700 text-indigo-100'
                    : 'bg-slate-900 border-emerald-700 text-emerald-100'
                }`}
                title="Switch demo persona"
              >
                <option value="reviewer">Reviewer Role</option>
                <option value="admin">Admin Role</option>
              </select>
            </div>
          </div>
        </div>
      </header>

      {/* Main Content Area */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-6">
        {!authReady ? (
          <div className="p-12 text-center text-xs text-slate-500">
            Switching workspace session...
          </div>
        ) : (
          <>
            {currentNav === 'dashboard' && (
              <DashboardPage
                currentRole={currentRole}
                onSelectCase={handleSelectCase}
                onNavigateToCases={() => setCurrentNav('cases')}
                onNavigateToBenchmark={() => setCurrentNav('benchmarks')}
                onNavigateToSimulator={() => setCurrentNav('whatif')}
              />
            )}

            {currentNav === 'cases' && (
              <CasesPage
                currentRole={currentRole}
                currentUserId={currentUserId}
                onSelectCase={handleSelectCase}
              />
            )}

            {currentNav === 'workspace' && selectedCaseId && (
              <CaseWorkspacePage
                caseId={selectedCaseId}
                onBack={() => setCurrentNav('cases')}
              />
            )}

            {currentNav === 'benchmarks' && <BenchmarkLab />}

            {currentNav === 'rules' && <RulesPage currentRole={currentRole} />}

            {currentNav === 'whatif' && <WhatIfSimulatorPage />}
          </>
        )}
      </main>

      {/* Footer */}
      <footer className="bg-white border-t border-slate-200 py-4 text-center text-xs text-slate-500">
        <div className="max-w-7xl mx-auto px-4 flex flex-wrap items-center justify-between gap-2">
          <span>VeriTrace: AI-Assisted Application Validation Platform · SIH 2026</span>
          <span className="font-mono text-[11px] bg-slate-100 px-2 py-0.5 rounded border border-slate-200">
            Truth-State Architecture: Deterministic Rules · Anchored Claims · Immutable Audit Log
          </span>
        </div>
      </footer>
    </div>
  );
}

export default App;
