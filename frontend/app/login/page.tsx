'use client';

import React, { useState } from 'react';
import { useAuth } from '../context/AuthContext';
import { Shield, Sparkles, LogIn, UserPlus } from 'lucide-react';

export default function LoginPage() {
  const { login } = useAuth();
  const [isRegisterMode, setIsRegisterMode] = useState(false);
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [workspaceName, setWorkspaceName] = useState('');
  const [joinWorkspaceId, setJoinWorkspaceId] = useState('');
  const [role, setRole] = useState('member');
  const [errorMsg, setErrorMsg] = useState('');
  const [loading, setLoading] = useState(false);

  const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1';

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    setErrorMsg('');
    setLoading(true);

    const endpoint = isRegisterMode ? '/auth/register' : '/auth/login';
    const payload = isRegisterMode
      ? {
          email,
          password,
          tenant_name: workspaceName || null,
          tenant_id: joinWorkspaceId || null,
          role,
        }
      : { email, password };

    try {
      const response = await fetch(`${API_URL}${endpoint}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      });

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || 'Authentication failed. Please verify fields.');
      }

      // Successful login/register
      login(data.access_token, data.refresh_token, data.user);
    } catch (err: any) {
      setErrorMsg(err.message || 'An unexpected error occurred.');
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="relative flex min-h-screen items-center justify-center bg-darkBg px-4 py-12">
      {/* Background Neon Glowing Spotlights */}
      <div className="glow-spot top-1/4 left-1/4"></div>
      <div className="glow-spot bottom-1/4 right-1/4"></div>

      <div className="relative z-10 w-full max-w-md animate-fade-in">
        {/* Logo and branding Header */}
        <div className="mb-8 text-center">
          <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-2xl bg-gradient-to-tr from-indigo-500 to-blue-500 shadow-lg shadow-indigo-500/20">
            <Shield className="h-6 w-6 text-white" />
          </div>
          <h1 className="text-3xl font-bold tracking-tight text-white">AuraRAG</h1>
          <p className="mt-2 text-sm text-slate-400">
            Secure, tenant-isolated corporate search engine
          </p>
        </div>

        {/* Auth form Panel */}
        <div className="glass-panel rounded-3xl p-8 shadow-2xl">
          <div className="mb-6 flex border-b border-white/5 pb-4">
            <button
              onClick={() => {
                setIsRegisterMode(false);
                setErrorMsg('');
              }}
              className={`flex-1 pb-2 text-center text-sm font-semibold transition-all ${
                !isRegisterMode
                  ? 'border-b-2 border-indigo-500 text-white'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <span className="flex items-center justify-center gap-2">
                <LogIn className="h-4 w-4" /> Sign In
              </span>
            </button>
            <button
              onClick={() => {
                setIsRegisterMode(true);
                setErrorMsg('');
              }}
              className={`flex-1 pb-2 text-center text-sm font-semibold transition-all ${
                isRegisterMode
                  ? 'border-b-2 border-indigo-500 text-white'
                  : 'text-slate-400 hover:text-slate-200'
              }`}
            >
              <span className="flex items-center justify-center gap-2">
                <UserPlus className="h-4 w-4" /> New Workspace
              </span>
            </button>
          </div>

          <form onSubmit={handleSubmit} className="space-y-4">
            {errorMsg && (
              <div className="rounded-lg border border-red-500/10 bg-red-500/5 p-3 text-xs text-red-400">
                {errorMsg}
              </div>
            )}

            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400">
                Email Address
              </label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@company.com"
                className="glass-input mt-1.5 w-full rounded-xl px-4 py-3 text-sm focus:ring-0"
              />
            </div>

            <div>
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-400">
                Password
              </label>
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="••••••••"
                className="glass-input mt-1.5 w-full rounded-xl px-4 py-3 text-sm focus:ring-0"
              />
            </div>

            {isRegisterMode && (
              <>
                <div className="border-t border-white/5 my-4 pt-4">
                  <h3 className="text-xs font-bold text-slate-400 uppercase mb-3 tracking-wider flex items-center gap-1.5">
                    <Sparkles className="h-3.5 w-3.5 text-indigo-400 animate-pulse-glow" /> 
                    Workspace Setup
                  </h3>
                  
                  <div className="space-y-3">
                    <div>
                      <label className="block text-xs text-slate-400 font-medium">
                        Create New Workspace (Name)
                      </label>
                      <input
                        type="text"
                        value={workspaceName}
                        onChange={(e) => {
                          setWorkspaceName(e.target.value);
                          setJoinWorkspaceId(''); // Clear join ID
                        }}
                        placeholder="Acme Corp, Engineering Team, etc."
                        className="glass-input mt-1.5 w-full rounded-xl px-4 py-3 text-sm focus:ring-0"
                      />
                    </div>
                    
                    <div className="flex items-center my-2">
                      <div className="flex-grow border-t border-white/5"></div>
                      <span className="px-3 text-[10px] text-slate-500 font-bold uppercase tracking-wider">Or</span>
                      <div className="flex-grow border-t border-white/5"></div>
                    </div>

                    <div>
                      <label className="block text-xs text-slate-400 font-medium">
                        Join Existing Workspace (Tenant ID)
                      </label>
                      <input
                        type="text"
                        value={joinWorkspaceId}
                        onChange={(e) => {
                          setJoinWorkspaceId(e.target.value);
                          setWorkspaceName(''); // Clear creation name
                        }}
                        placeholder="uuid-format-tenant-id"
                        className="glass-input mt-1.5 w-full rounded-xl px-4 py-3 text-sm focus:ring-0"
                      />
                    </div>

                    <div>
                      <label className="block text-xs text-slate-400 font-medium">
                        Your Org Role
                      </label>
                      <select
                        value={role}
                        onChange={(e) => setRole(e.target.value)}
                        className="glass-input mt-1.5 w-full rounded-xl px-4 py-3 text-sm focus:ring-0"
                      >
                        <option value="member" className="bg-slate-900">Member</option>
                        <option value="admin" className="bg-slate-900">Administrator</option>
                        <option value="owner" className="bg-slate-900">Owner</option>
                      </select>
                    </div>
                  </div>
                </div>
              </>
            )}

            <button
              type="submit"
              disabled={loading}
              className="mt-6 flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-500 to-blue-500 py-3 text-sm font-semibold text-white shadow-lg shadow-indigo-500/20 transition-all hover:brightness-110 disabled:brightness-75"
            >
              {loading ? (
                <div className="h-4 w-4 animate-spin rounded-full border-2 border-white border-t-transparent"></div>
              ) : isRegisterMode ? (
                'Create Workspace'
              ) : (
                'Sign In to Space'
              )}
            </button>
          </form>
        </div>
      </div>
    </div>
  );
}
