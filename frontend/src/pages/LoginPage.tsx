import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";

import { useAuth } from "../auth";
import { api, saveToken } from "../lib/api";

type LinkResponse = { code: string; url: string };
type PollResponse = { status: string; token?: string };

export function LoginPage() {
  const { loginDev, me, settings } = useAuth();
  const navigate = useNavigate();
  const [link, setLink] = useState<LinkResponse | null>(null);
  const [message, setMessage] = useState("Готовим вход...");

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
        setMessage("Откройте бота и нажмите «Запустить». Эта страница войдёт сама.");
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
            setMessage(reason instanceof Error ? reason.message : "Не удалось проверить вход");
            return;
          }
          timer = window.setTimeout(tick, 2000);
        };
        timer = window.setTimeout(tick, 2000);
      } catch (reason) {
        if (!stop) setMessage(reason instanceof Error ? reason.message : "Не удалось начать вход");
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
      <div className="wordmark" style={{ color: "#502638" }}>BAAV <span>CASEBOOK</span></div>
      <h1>Вход</h1>
      <p className="lede">Один аккаунт для сайта и Telegram Mini App. Браузер подтверждает вход через бота.</p>
      {link && (
        <a className="btn-primary" href={link.url} target="_blank" rel="noreferrer">
          Открыть Telegram
        </a>
      )}
      <p className="muted" style={{ marginTop: 16 }}>{message}</p>
      {settings?.features.dev_login && (
        <button className="btn-ghost" style={{ marginTop: 18 }} onClick={() => loginDev().then(() => navigate("/"))}>
          Демо-вход
        </button>
      )}
    </main>
  );
}
