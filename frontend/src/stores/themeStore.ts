import { create } from "zustand";
import type { ThemeMode } from "../types/api";

const THEME_STORAGE_KEY = "rag_intelligence_theme";

function resolveEffectiveTheme(mode: ThemeMode): "dark" | "light" {
  if (mode === "system") {
    if (typeof window !== "undefined" && typeof window.matchMedia === "function") {
      return window.matchMedia("(prefers-color-scheme: light)").matches ? "light" : "dark";
    }
    return "dark";
  }
  return mode;
}

function applyThemeToDom(mode: ThemeMode): "dark" | "light" {
  const effective = resolveEffectiveTheme(mode);
  if (typeof document !== "undefined") {
    document.documentElement.setAttribute("data-theme", effective);
  }
  return effective;
}

function readInitialTheme(): ThemeMode {
  try {
    const saved = window.localStorage.getItem(THEME_STORAGE_KEY);
    if (saved === "dark" || saved === "light" || saved === "system") {
      return saved;
    }
  } catch {
    // Ignore storage errors.
  }
  return "dark";
}

interface ThemeState {
  mode: ThemeMode;
  effective: "dark" | "light";
  setMode: (mode: ThemeMode) => void;
  toggle: () => void;
  init: () => void;
}

export const useThemeStore = create<ThemeState>((set, get) => ({
  mode: "dark",
  effective: "dark",

  setMode: (mode) => {
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, mode);
    } catch {
      // Ignore storage errors.
    }
    const effective = applyThemeToDom(mode);
    set({ mode, effective });
  },

  toggle: () => {
    const next: ThemeMode = get().effective === "dark" ? "light" : "dark";
    get().setMode(next);
  },

  init: () => {
    const mode = readInitialTheme();
    const effective = applyThemeToDom(mode);
    set({ mode, effective });
  },
}));
