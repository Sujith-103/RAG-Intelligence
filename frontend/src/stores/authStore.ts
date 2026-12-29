import { create } from "zustand";
import { api, configureAuthRefresh } from "../services/api";
import type { TokenResponse, UserProfile } from "../types/api";

const STORAGE_KEY = "rag_intelligence_session";

interface StoredSession {
  accessToken: string;
  refreshToken: string;
}

function readStoredSession(): StoredSession | null {
  try {
    const raw = window.sessionStorage.getItem(STORAGE_KEY);
    if (!raw) return null;
    const parsed = JSON.parse(raw) as Partial<StoredSession>;
    if (typeof parsed.accessToken === "string" && typeof parsed.refreshToken === "string") {
      return { accessToken: parsed.accessToken, refreshToken: parsed.refreshToken };
    }
    return null;
  } catch {
    return null;
  }
}

function writeStoredSession(session: StoredSession | null): void {
  try {
    if (!session) {
      window.sessionStorage.removeItem(STORAGE_KEY);
    } else {
      window.sessionStorage.setItem(STORAGE_KEY, JSON.stringify(session));
    }
  } catch {
    // Ignore storage access errors in restricted contexts.
  }
}

interface AuthState {
  user: UserProfile | null;
  accessToken: string | null;
  refreshToken: string | null;
  initialized: boolean;
  setSession: (payload: TokenResponse) => void;
  setUser: (user: UserProfile) => void;
  clearSession: () => void;
  hydrate: () => Promise<void>;
  logout: () => Promise<void>;
}

export const useAuthStore = create<AuthState>((set, get) => ({
  user: null,
  accessToken: null,
  refreshToken: null,
  initialized: false,

  setSession: (payload) => {
    writeStoredSession({
      accessToken: payload.access_token,
      refreshToken: payload.refresh_token,
    });
    set({
      user: payload.user,
      accessToken: payload.access_token,
      refreshToken: payload.refresh_token,
      initialized: true,
    });
  },

  setUser: (user) => set({ user }),

  clearSession: () => {
    writeStoredSession(null);
    set({
      user: null,
      accessToken: null,
      refreshToken: null,
      initialized: true,
    });
  },

  hydrate: async () => {
    const stored = readStoredSession();
    if (!stored) {
      set({ initialized: true });
      return;
    }

    try {
      const user = await api.getMe(stored.accessToken);
      set({
        user,
        accessToken: stored.accessToken,
        refreshToken: stored.refreshToken,
        initialized: true,
      });
    } catch {
      try {
        const refreshed = await api.refresh(stored.refreshToken);
        get().setSession(refreshed);
      } catch {
        get().clearSession();
      }
    }
  },

  logout: async () => {
    const { accessToken, refreshToken } = get();
    if (accessToken) {
      try {
        await api.logout(accessToken, refreshToken);
      } catch {
        // Clear local state even if backend token revocation fails or server is offline.
      }
    }
    get().clearSession();
  },
}));

configureAuthRefresh({
  getRefreshToken: () => useAuthStore.getState().refreshToken,
  onSessionRefreshed: (payload) => useAuthStore.getState().setSession(payload),
  onAuthExpired: () => useAuthStore.getState().clearSession(),
});
