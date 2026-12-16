import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { useAuth } from "../auth";
import { LanguageButton, useI18n } from "../i18n";
import { api, saveToken } from "../lib/api";

type LinkResponse = { code: string; url: string };
type PollResponse = { status: string; token?: string };

export function LoginPage() {
  const { loginDev, me, settings } = useAuth();
  const { t } = useI18n();
  const navigate = useNavigate();
  const [link, setLink] = useState<LinkResponse | null>(null);
  const [phase, setPhase] = useState<"preparing" | "ready" | "error">("preparing");
  const [errorText, setErrorText] = useState("");
  const message = phase === "ready" ? t.openBot : phase === "error" ? errorText : t.preparingLogin;

  useEffect(() => {
    if (me) navigate("/", { replace: true });
  }, [me, navigate]);

  useEffect(() => {
    let stop = false;
    let timer = 0;
    const start = async () => {
      try {
        const created = await api<LinkResponse>("/api/auth/bot-link", { method: "POST", body: "{}" });
        if (stop) return;
        setLink(created);
        setPhase("ready");
        const tick = async () => {
          if (stop) return;
          try {
            const result = await api<PollResponse>("/api/auth/bot-link/poll", {
              method: "POST",
              body: JSON.stringify({ code: created.code }),
            });
            if (result.status === "ok" && result.token) {
              saveToken(result.token);
              window.location.assign("/");
              return;
            }
          } catch (reason) {
            setErrorText(reason instanceof Error ? reason.message : t.loginCheckFailed);
            setPhase("error");
            return;
          }
          timer = window.setTimeout(tick, 2000);
        };
        timer = window.setTimeout(tick, 2000);
      } catch (reason) {
        if (!stop) {
          setErrorText(reason instanceof Error ? reason.message : t.loginStartFailed);
          setPhase("error");
        }
      }
    };
    void start();
    return () => {
      stop = true;
      window.clearTimeout(timer);
    };
  }, []);

  return (
    <main className="screen" style={{ maxWidth: 460, margin: "0 auto", paddingTop: 72 }}>
      <div style={{ display: "flex", justifyContent: "flex-end" }}><LanguageButton /></div>
      <div className="wordmark brand">BAAV <span>CASEBOOK</span></div>
      <h1>{t.login}</h1>
      <p className="lede">{t.loginLede}</p>
      {link && (
        <a className="btn-primary" href={link.url} target="_blank" rel="noreferrer">
          {t.openTelegram}
        </a>
      )}
      <p className="muted" style={{ marginTop: 16 }}>{message}</p>
      {settings?.features.dev_login && (
        <button className="btn-ghost" style={{ marginTop: 18 }} onClick={() => loginDev().then(() => navigate("/"))}>
          {t.demo}
        </button>
      )}
    </main>
  );
}
