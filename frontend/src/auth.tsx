import { createContext, useContext, useEffect, useMemo, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";

import { api, clearToken, getToken, saveToken } from "./lib/api";
import type { Me, PublicSettings } from "./types";

type AuthValue = {
  settings?: PublicSettings;
  me?: Me;
  ready: boolean;
  refresh: () => Promise<void>;
  loginDev: () => Promise<void>;
  loginWidget: (user: Record<string, string | number>) => Promise<void>;
  logout: () => Promise<void>;
};

const AuthContext = createContext<AuthValue | null>(null);

function applyColors(colors: Record<string, string> | undefined, theme: string) {
  const root = document.documentElement;
  const dark = theme === "dark";
  const palette = dark
    ? {
        bg: "#1C1518",
        card: "#2A2126",
        accent: "#E7C2CE",
        accent_soft: "#314044",
        text: "#F7F4EF",
        muted: "#C4B8BE",
      }
    : colors;
  if (!palette) return;
  root.style.setProperty("--bg", palette.bg);
  root.style.setProperty("--card", palette.card);
  root.style.setProperty("--accent", palette.accent);
  root.style.setProperty("--accent-soft", palette.accent_soft);
  root.style.setProperty("--text", palette.text);
  root.style.setProperty("--muted", palette.muted);
  document.querySelector('meta[name="theme-color"]')?.setAttribute("content", dark ? "#1C1518" : "#502638");
}

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const client = useQueryClient();
  const [token, setToken] = useState<string | null>(() => getToken());
  const [theme, setTheme] = useState(() => localStorage.getItem("baav_theme") || "light");
  const settings = useQuery({
    queryKey: ["settings"],
    queryFn: () => api<PublicSettings>("/api/settings/public"),
  });
  const me = useQuery({
    queryKey: ["me"],
    queryFn: () => api<Me>("/api/me"),
    enabled: Boolean(token),
    retry: false,
  });

  useEffect(() => {
    applyColors(settings.data?.colors, theme);
  }, [settings.data, theme]);

  useEffect(() => {
    const webApp = window.Telegram?.WebApp;
    if (!webApp) return;
    webApp.ready();
    webApp.expand();
    if (webApp.colorScheme === "dark" && !localStorage.getItem("baav_theme")) {
      setTheme("dark");
      document.documentElement.dataset.theme = "dark";
    }
    const init = webApp.initData;
    if (!init || getToken()) return;
    api<{ token: string }>("/api/auth/telegram", {
      method: "POST",
      body: JSON.stringify({ init_data: init }),
    })
      .then((result) => {
        saveToken(result.token);
        setToken(result.token);
      })
      .catch(() => undefined);
  }, []);

  useEffect(() => {
    document.documentElement.dataset.theme = theme;
    localStorage.setItem("baav_theme", theme);
  }, [theme]);

  const value = useMemo<AuthValue>(
    () => ({
      settings: settings.data,
      me: me.data,
      ready: settings.isFetched && (!token || me.isFetched),
      refresh: async () => {
        await client.invalidateQueries({ queryKey: ["me"] });
      },
      loginDev: async () => {
        const result = await api<{ token: string }>("/api/auth/dev-login", { method: "POST", body: "{}" });
        saveToken(result.token);
        setToken(result.token);
      },
      loginWidget: async (user) => {
        const result = await api<{ token: string }>("/api/auth/telegram-login", {
          method: "POST",
          body: JSON.stringify(user),
        });
        saveToken(result.token);
        setToken(result.token);
      },
      logout: async () => {
        await api("/api/auth/logout", { method: "POST" }).catch(() => undefined);
        clearToken();
        setToken(null);
        client.removeQueries({ queryKey: ["me"] });
      },
    }),
    [client, me.data, me.isFetched, settings.data, settings.isFetched, token],
  );

  return (
    <AuthContext.Provider value={value}>
      <ThemeContext.Provider value={{ theme, setTheme }}>{children}</ThemeContext.Provider>
    </AuthContext.Provider>
  );
}

const ThemeContext = createContext<{ theme: string; setTheme: (value: string) => void }>({
  theme: "light",
  setTheme: () => undefined,
});

export function useAuth() {
  const value = useContext(AuthContext);
  if (!value) throw new Error("AuthProvider is missing");
  return value;
}

export function useTheme() {
  return useContext(ThemeContext);
}
