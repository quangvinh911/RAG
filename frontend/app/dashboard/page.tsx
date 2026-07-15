'use client';

import React, { useEffect, useState, useRef } from 'react';
import { useAuth } from '../context/AuthContext';
import { useRouter } from 'next/navigation';
import Markdown from 'markdown-to-jsx';
import {
  FileText,
  UploadCloud,
  Trash2,
  Send,
  LogOut,
  Copy,
  Check,
  Shield,
  Clock,
  Sparkles,
  Paperclip,
  Database,
  ExternalLink
} from 'lucide-react';

interface Document {
  id: string;
  filename: string;
  minio_key: string;
  tenant_id: string;
  status: string;
  created_at: string;
}

interface Citation {
  document_id: string;
  filename: string;
  text_snippet: string;
}

interface Message {
  id: string;
  sender: 'user' | 'assistant';
  text: string;
  citations?: Citation[];
  isStreaming?: boolean;
}

export default function DashboardPage() {
  const { user, token, isLoading, logout, apiFetch } = useAuth();
  const router = useRouter();

  // Documents State
  const [documents, setDocuments] = useState<Document[]>([]);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState('');

  // Chat State
  const [messages, setMessages] = useState<Message[]>([]);
  const [inputMsg, setInputMsg] = useState('');
  const [chatLoading, setChatLoading] = useState(false);

  // Copy Tenant ID feedback state
  const [copied, setCopied] = useState(false);

  // Scroll anchor ref
  const chatEndRef = useRef<HTMLDivElement>(null);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1';
  const canManageDocuments = user?.role === 'owner' || user?.role === 'admin';

  // Guard routing
  useEffect(() => {
    if (!isLoading && !token) {
      router.replace('/login');
    }
  }, [token, isLoading, router]);

  // Fetch documents for the tenant
  const loadDocuments = async () => {
    try {
      const response = await apiFetch('/documents/');
      if (response.ok) {
        const data = await response.json();
        setDocuments(data);
      }
    } catch (e) {
      console.error("Failed to load documents", e);
    }
  };

  useEffect(() => {
    if (token) {
      loadDocuments();
      
      // Setup periodic poll to update processing document statuses (every 5 seconds)
      const interval = setInterval(() => {
        loadDocuments();
      }, 5000);
      return () => clearInterval(interval);
    }
  }, [token]);

  // Auto-scroll chat window on message stream
  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages]);

  const handleCopyTenantId = () => {
    if (user?.tenant_id) {
      navigator.clipboard.writeText(user.tenant_id);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    }
  };

  // Document Upload
  const handleFileUpload = async (e: React.ChangeEvent<HTMLInputElement>) => {
    if (!canManageDocuments) {
      setUploadError('Only workspace owners and admins can upload documents.');
      return;
    }

    const files = e.target.files;
    if (!files || files.length === 0) return;
    setUploadError('');
    setUploading(true);

    const formData = new FormData();
    formData.append('file', files[0]);

    try {
      const response = await apiFetch('/documents/upload', {
        method: 'POST',
        body: formData,
      });

      if (!response.ok) {
        const errorData = await response.json();
        throw new Error(errorData.detail || 'Upload failed');
      }

      await loadDocuments();
    } catch (err: any) {
      setUploadError(err.message || 'Error uploading file.');
    } finally {
      setUploading(false);
      if (fileInputRef.current) fileInputRef.current.value = '';
    }
  };

  // Delete Document
  const handleDeleteDoc = async (docId: string) => {
    if (!confirm('Are you sure you want to delete this document? This will remove all raw files and vectorized chunks permanently.')) {
      return;
    }
    try {
      const response = await apiFetch(`/documents/${docId}`, {
        method: 'DELETE',
      });
      if (response.ok) {
        setDocuments((prev) => prev.filter((d) => d.id !== docId));
      } else {
        alert('Failed to delete document.');
      }
    } catch (e) {
      console.error(e);
    }
  };

  // Submit query and handle SSE HTTP Stream
  const handleSendQuery = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!inputMsg.trim() || chatLoading) return;

    const userMessageText = inputMsg;
    setInputMsg('');
    setChatLoading(true);

    const userMsgId = 'u-' + Date.now();
    const assistantMsgId = 'a-' + Date.now();

    // 1. Add User Message
    const userMsg: Message = { id: userMsgId, sender: 'user', text: userMessageText };
    // 2. Add empty streaming Assistant Message
    const initialAssistantMsg: Message = { 
      id: assistantMsgId, 
      sender: 'assistant', 
      text: '', 
      citations: [], 
      isStreaming: true 
    };

    setMessages((prev) => [...prev, userMsg, initialAssistantMsg]);

    try {
      const response = await fetch(`${API_URL}/chat/query`, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          'Authorization': `Bearer ${token}`,
        },
        body: JSON.stringify({ message: userMessageText }),
      });

      if (!response.ok) {
        throw new Error('Server returned an error');
      }

      const reader = response.body?.getReader();
      const decoder = new TextDecoder('utf-8');
      if (!reader) throw new Error('Failed to create stream reader');

      let assistantText = '';
      let activeCitations: Citation[] = [];

      while (true) {
        const { value, done } = await reader.read();
        if (done) break;

        const rawText = decoder.decode(value);
        // Server outputs lines: data: {...}\n\n
        const lines = rawText.split('\n');
        
        for (const line of lines) {
          if (line.startsWith('data: ')) {
            const dataContent = line.slice(6).trim();
            if (dataContent === '[DONE]') {
              break;
            }
            try {
              const parsed = JSON.parse(dataContent);
              
              if (parsed.citations) {
                activeCitations = parsed.citations;
              }
              if (parsed.text) {
                assistantText += parsed.text;
              }

              // Update the assistant message in state in real-time
              setMessages((prev) =>
                prev.map((msg) =>
                  msg.id === assistantMsgId
                    ? { ...msg, text: assistantText, citations: activeCitations }
                    : msg
                )
              );
            } catch (err) {
              // Ignore partial parsing errors
            }
          }
        }
      }

      // Finalize message - set isStreaming to false
      setMessages((prev) =>
        prev.map((msg) =>
          msg.id === assistantMsgId ? { ...msg, isStreaming: false } : msg
        )
      );

    } catch (err) {
      console.error(err);
      setMessages((prev) =>
        prev.map((msg) =>
          msg.id === assistantMsgId
            ? { 
                ...msg, 
                text: '⚠️ An error occurred while generating a response. Please check your connection and try again.', 
                isStreaming: false 
              }
            : msg
        )
      );
    } finally {
      setChatLoading(false);
    }
  };

  if (isLoading || !user) {
    return (
      <div className="flex h-screen w-screen items-center justify-center bg-darkBg">
        <div className="h-8 w-8 animate-spin rounded-full border-4 border-indigo-500 border-t-transparent"></div>
      </div>
    );
  }

  return (
    <div className="relative flex h-screen w-screen bg-darkBg text-slate-100 overflow-hidden">
      {/* Background radial spots */}
      <div className="glow-spot top-[-100px] left-[-100px] opacity-40"></div>
      <div className="glow-spot bottom-[-100px] right-[-100px] opacity-40"></div>

      {/* SIDEBAR - Workspace & Documents Manager */}
      <aside className="relative z-10 w-80 glass-panel border-r border-white/5 flex flex-col justify-between shrink-0">
        
        {/* Workspace Brand and User Profile info */}
        <div>
          <div className="p-6 border-b border-white/5 flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-tr from-indigo-500 to-blue-500">
                <Shield className="h-4.5 w-4.5 text-white" />
              </div>
              <span className="font-bold text-md text-white tracking-wide">AuraRAG</span>
            </div>
            
            <button 
              onClick={logout}
              title="Logout"
              className="p-1.5 rounded-lg border border-white/5 bg-white/0 hover:bg-white/5 text-slate-400 hover:text-white transition-all"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>

          {/* Tenant Details */}
          <div className="p-6 border-b border-white/5 bg-slate-900/20">
            <h4 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-2">My Workspace</h4>
            <div className="flex items-center justify-between bg-white/5 rounded-xl px-3 py-2 border border-white/5">
              <span className="text-xs font-medium text-white truncate max-w-[180px]">
                {user.email.split('@')[0]}'s Workspace
              </span>
              <span className="text-[9px] bg-indigo-500/20 text-indigo-300 font-bold px-1.5 py-0.5 rounded uppercase">
                {user.role}
              </span>
            </div>
            
            <div className="mt-3">
              <label className="text-[10px] text-slate-500 font-bold uppercase tracking-wider flex items-center justify-between">
                Workspace ID
                <button 
                  onClick={handleCopyTenantId}
                  className="text-slate-400 hover:text-indigo-400 flex items-center gap-1 transition-all"
                >
                  {copied ? <Check className="h-3 w-3 text-emerald-400" /> : <Copy className="h-3 w-3" />}
                  {copied ? 'Copied' : 'Copy'}
                </button>
              </label>
              <div className="text-[10px] text-slate-400 font-mono select-all bg-black/40 px-2.5 py-1.5 rounded-lg border border-white/5 mt-1 truncate">
                {user.tenant_id}
              </div>
            </div>
          </div>

          {/* Documents Upload Section */}
          <div className="p-6">
            <div className="flex items-center justify-between mb-4">
              <h3 className="text-xs font-bold text-slate-300 uppercase tracking-wider flex items-center gap-1.5">
                <Database className="h-3.5 w-3.5 text-indigo-400" />
                Knowledge Base
              </h3>
              <span className="text-xs text-slate-500">
                {documents.length} files
              </span>
            </div>

            {/* Drag & Drop Upload Zone */}
            <div 
              onClick={() => canManageDocuments && fileInputRef.current?.click()}
              className={`border-2 border-dashed rounded-2xl p-4 text-center cursor-pointer transition-all flex flex-col items-center justify-center gap-2 ${
                uploading 
                  ? 'border-indigo-500 bg-indigo-500/5' 
                  : canManageDocuments
                    ? 'border-white/10 hover:border-indigo-500/50 hover:bg-white/5'
                    : 'border-white/5 bg-white/[0.02] cursor-not-allowed opacity-70'
              }`}
            >
              <input 
                type="file" 
                ref={fileInputRef}
                onChange={handleFileUpload}
                accept=".pdf,.docx,.txt"
                className="hidden" 
                disabled={uploading || !canManageDocuments}
              />
              
              {uploading ? (
                <div className="flex flex-col items-center gap-2">
                  <div className="h-6 w-6 animate-spin rounded-full border-2 border-indigo-500 border-t-transparent"></div>
                  <span className="text-xs text-slate-400">Processing file...</span>
                </div>
              ) : (
                <>
                  <UploadCloud className="h-6 w-6 text-slate-400 hover:text-indigo-400 transition-all" />
                  <span className="text-xs font-medium text-slate-300">
                    {canManageDocuments ? 'Upload PDF, DOCX or TXT' : 'Document upload restricted'}
                  </span>
                  <span className="text-[9px] text-slate-500">
                    {canManageDocuments ? 'Up to 15MB file size' : 'Ask an owner or admin to add sources'}
                  </span>
                </>
              )}
            </div>

            {uploadError && (
              <p className="mt-2 text-[10px] text-red-400 text-center font-medium bg-red-950/20 border border-red-900/30 p-2 rounded-lg">
                {uploadError}
              </p>
            )}

            {/* Documents List */}
            <div className="mt-6 space-y-2 overflow-y-auto max-h-[300px] pr-1">
              {documents.map((doc) => (
                <div 
                  key={doc.id}
                  className="flex items-center justify-between p-2.5 rounded-xl border border-white/5 bg-slate-900/10 hover:bg-white/5 transition-all group"
                >
                  <div className="flex items-center gap-2.5 min-w-0">
                    <FileText className="h-4 w-4 text-indigo-400 shrink-0" />
                    <div className="min-w-0">
                      <p className="text-xs font-medium text-slate-200 truncate pr-2" title={doc.filename}>
                        {doc.filename}
                      </p>
                      
                      {/* Document Status Indicator */}
                      <span className="flex items-center gap-1.5 mt-0.5">
                        {doc.status === 'pending' && (
                          <span className="flex items-center gap-1 text-[9px] text-yellow-400 font-medium animate-pulse">
                            <Clock className="h-2.5 w-2.5" /> pending
                          </span>
                        )}
                        {doc.status === 'processing' && (
                          <span className="flex items-center gap-1 text-[9px] text-blue-400 font-medium">
                            <span className="h-2 w-2 animate-spin rounded-full border border-blue-400 border-t-transparent"></span> processing
                          </span>
                        )}
                        {doc.status === 'done' && (
                          <span className="text-[9px] text-emerald-400 font-semibold uppercase tracking-wider">
                            Ready
                          </span>
                        )}
                        {doc.status === 'failed' && (
                          <span className="text-[9px] text-red-400 font-semibold uppercase tracking-wider">
                            Failed
                          </span>
                        )}
                      </span>
                    </div>
                  </div>

                  {canManageDocuments && (
                    <button 
                      onClick={() => handleDeleteDoc(doc.id)}
                      className="p-1 rounded-lg hover:bg-red-500/10 text-slate-500 hover:text-red-400 transition-all opacity-0 group-hover:opacity-100"
                      title="Delete knowledge source"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  )}
                </div>
              ))}

              {documents.length === 0 && (
                <p className="text-xs text-slate-500 text-center py-8">
                  No documents in workspace
                </p>
              )}
            </div>
          </div>
        </div>

        {/* Workspace Security footer */}
        <div className="p-4 border-t border-white/5 bg-black/20 text-center">
          <p className="text-[9px] font-semibold tracking-wider text-emerald-500 uppercase flex items-center justify-center gap-1.5">
            <span className="h-1.5 w-1.5 bg-emerald-500 rounded-full animate-pulse-glow"></span>
            Tenant Cryptographic Isolation Active
          </p>
        </div>
      </aside>

      {/* CHAT INTERFACE - RAG Stream Panel */}
      <main className="relative z-10 flex-grow flex flex-col justify-between h-full">
        {/* Chat window Header */}
        <header className="p-6 border-b border-white/5 flex items-center justify-between shrink-0 glass-panel">
          <div>
            <h2 className="text-lg font-bold text-white tracking-wide">Workspace Retrieval Chat</h2>
            <p className="text-xs text-slate-400">
              Interactive LLM retrieval strictly locked to your active documents.
            </p>
          </div>
          <div className="flex items-center gap-2 bg-indigo-500/10 border border-indigo-500/20 px-3 py-1.5 rounded-full">
            <Sparkles className="h-3.5 w-3.5 text-indigo-400 animate-pulse-glow" />
            <span className="text-xs font-semibold text-indigo-300">RAG Pipeline Active</span>
          </div>
        </header>

        {/* Conversation Stream thread */}
        <div className="flex-grow overflow-y-auto p-6 space-y-6">
          {messages.map((msg) => (
            <div 
              key={msg.id}
              className={`flex flex-col max-w-[75%] ${
                msg.sender === 'user' ? 'ml-auto items-end' : 'mr-auto items-start'
              } animate-fade-in`}
            >
              {/* Message Pill */}
              <div 
                className={`rounded-2xl px-4.5 py-3 text-sm leading-relaxed ${
                  msg.sender === 'user' 
                    ? 'bg-gradient-to-r from-indigo-600 to-blue-600 text-white rounded-br-none shadow-md shadow-indigo-600/10' 
                    : 'glass-panel text-slate-200 rounded-bl-none'
                }`}
              >
                {msg.sender === 'user' ? (
                  msg.text
                ) : (
                  <div className="prose prose-invert max-w-none text-slate-200 font-medium">
                    <Markdown>{msg.text || (msg.isStreaming ? 'Thinking...' : '')}</Markdown>
                  </div>
                )}
              </div>

              {/* Citations list for assistant messages */}
              {msg.sender === 'assistant' && msg.citations && msg.citations.length > 0 && (
                <div className="mt-2.5 flex flex-wrap gap-2">
                  {msg.citations.map((cit, idx) => (
                    <div 
                      key={idx}
                      className="group relative cursor-default"
                    >
                      <span className="flex items-center gap-1.5 bg-slate-800/40 hover:bg-slate-800/80 border border-white/5 hover:border-indigo-500/30 rounded-lg px-2.5 py-1 text-[10px] font-semibold text-slate-400 hover:text-indigo-300 transition-all">
                        <Paperclip className="h-3 w-3 shrink-0" />
                        Source {idx + 1}: {cit.filename}
                      </span>
                      
                      {/* Citation Hover text preview */}
                      <div className="absolute left-0 bottom-full mb-2 w-72 p-3 bg-slate-900 border border-white/10 rounded-xl shadow-2xl opacity-0 scale-95 origin-bottom-left group-hover:opacity-100 group-hover:scale-100 transition-all pointer-events-none z-50">
                        <p className="text-[10px] font-bold text-indigo-400 uppercase tracking-wide mb-1 flex items-center justify-between">
                          Snippet Context Match
                          <ExternalLink className="h-2.5 w-2.5" />
                        </p>
                        <p className="text-[10px] text-slate-300 italic leading-relaxed">
                          "{cit.text_snippet}"
                        </p>
                      </div>
                    </div>
                  ))}
                </div>
              )}
            </div>
          ))}

          {messages.length === 0 && (
            <div className="flex flex-col items-center justify-center h-full text-center max-w-md mx-auto space-y-4 my-12 opacity-80">
              <div className="h-12 w-12 rounded-2xl bg-indigo-500/10 border border-indigo-500/20 flex items-center justify-center">
                <FileText className="h-6 w-6 text-indigo-400" />
              </div>
              <h3 className="text-md font-bold text-white">No active messages</h3>
              <p className="text-xs text-slate-400 leading-relaxed">
                Upload your workspace files (PDF, DOCX or TXT) in the sidebar. Once vectorized, ask a question and AuraRAG will query matched contexts securely to compile your answers.
              </p>
            </div>
          )}

          <div ref={chatEndRef} />
        </div>

        {/* Input Bar Form */}
        <form 
          onSubmit={handleSendQuery}
          className="p-6 border-t border-white/5 glass-panel shrink-0"
        >
          <div className="relative flex items-center">
            <input 
              type="text"
              required
              disabled={chatLoading}
              value={inputMsg}
              onChange={(e) => setInputMsg(e.target.value)}
              placeholder="Ask anything about your workspace files..."
              className="w-full glass-input rounded-2xl pl-4 pr-14 py-4 text-sm font-medium focus:ring-0"
            />
            
            <button 
              type="submit"
              disabled={chatLoading || !inputMsg.trim()}
              className="absolute right-3 p-2.5 rounded-xl bg-gradient-to-tr from-indigo-500 to-blue-500 hover:brightness-110 text-white disabled:opacity-50 transition-all"
            >
              <Send className="h-4.5 w-4.5" />
            </button>
          </div>
        </form>
      </main>
    </div>
  );
}
