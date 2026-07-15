'use client';

import React, { createContext, useContext, useState, useEffect } from 'react';
import { useRouter } from 'next/navigation';

interface User {
  id: string;
  email: string;
  tenant_id: string;
  role: string;
  created_at: string;
}

interface AuthContextType {
  token: string | null;
  user: User | null;
  isLoading: boolean;
  login: (accessToken: string, refreshToken: string, userData: User) => void;
  logout: () => void;
  apiFetch: (url: string, options?: RequestInit) => Promise<Response>;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [token, setToken] = useState<string | null>(null);
  const [refreshToken, setRefreshToken] = useState<string | null>(null);
  const [user, setUser] = useState<User | null>(null);
  const [isLoading, setIsLoading] = useState(true);
  const router = useRouter();

  const API_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api/v1';

  useEffect(() => {
    // Restore auth state from localStorage
    const savedToken = localStorage.getItem('rag_token');
    const savedRefresh = localStorage.getItem('rag_refresh_token');
    const savedUser = localStorage.getItem('rag_user');

    if (savedToken && savedRefresh && savedUser) {
      try {
        setToken(savedToken);
        setRefreshToken(savedRefresh);
        setUser(JSON.parse(savedUser));
      } catch (e) {
        localStorage.clear();
      }
    }
    setIsLoading(false);
  }, []);

  const login = (accessToken: string, newRefreshToken: string, userData: User) => {
    setToken(accessToken);
    setRefreshToken(newRefreshToken);
    setUser(userData);
    localStorage.setItem('rag_token', accessToken);
    localStorage.setItem('rag_refresh_token', newRefreshToken);
    localStorage.setItem('rag_user', JSON.stringify(userData));
    router.push('/dashboard');
  };

  const logout = () => {
    setToken(null);
    setRefreshToken(null);
    setUser(null);
    localStorage.clear();
    router.push('/login');
  };

  // Secure API wrapper that automatically appends JWT Authorization header,
  // and handles token refreshing if token expires (401 Unauthorized response).
  const apiFetch = async (endpoint: string, options: RequestInit = {}): Promise<Response> => {
    let activeToken = token;
    
    // Set headers
    const headers = new Headers(options.headers || {});
    if (activeToken) {
      headers.set('Authorization', `Bearer ${activeToken}`);
    }

    const fetchUrl = endpoint.startsWith('http') ? endpoint : `${API_URL}${endpoint}`;
    
    let response = await fetch(fetchUrl, {
      ...options,
      headers,
    });

    // Handle token refresh on 401
    if (response.status === 401 && refreshToken) {
      try {
        const refreshResponse = await fetch(`${API_URL}/auth/refresh`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ refresh_token: refreshToken }),
        });

        if (refreshResponse.ok) {
          const data = await refreshResponse.json();
          // Save new tokens
          setToken(data.access_token);
          setRefreshToken(data.refresh_token);
          localStorage.setItem('rag_token', data.access_token);
          localStorage.setItem('rag_refresh_token', data.refresh_token);

          // Retry request with new token
          headers.set('Authorization', `Bearer ${data.access_token}`);
          response = await fetch(fetchUrl, {
            ...options,
            headers,
          });
        } else {
          // Refresh token expired or invalid
          logout();
        }
      } catch (err) {
        logout();
      }
    }

    return response;
  };

  return (
    <AuthContext.Provider value={{ token, user, isLoading, login, logout, apiFetch }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
