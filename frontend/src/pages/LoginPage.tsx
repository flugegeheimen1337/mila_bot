import { useEffect } from "react";
import { useNavigate } from "react-router-dom";

import { useAuth } from "../auth";

export function LoginPage() {
  const { settings, loginDev, loginWidget, me } = useAuth();
  const navigate = useNavigate();
  useEffect(() => {
    if (me) navigate("/", { replace: true });
  }, [me, navigate]);
  useEffect(() => {
    if (!settings?.bot_username) return;
    window.onTelegramAuth = (user) => {
      loginWidget(user).then(() => navigate("/"));
    };
    const script = document.createElement("script");
    script.async = true;
    script.src = "https://telegram.org/js/telegram-widget.js?22";
    script.setAttribute("data-telegram-login", settings.bot_username);
    script.setAttribute("data-size", "large");
    script.setAttribute("data-userpic", "false");
    script.setAttribute("data-onauth", "onTelegramAuth(user)");
    script.setAttribute("data-request-access", "write");
    const slot = document.getElementById("telegram-login");
    slot?.replaceChildren(script);
  }, [loginWidget, navigate, settings?.bot_username]);

  return (
    <main className="screen" style={{ maxWidth: 460, margin: "0 auto", paddingTop: 72 }}>
      <div className="wordmark" style={{ color: "#502638" }}>BAAV <span>CASEBOOK</span></div>
      <h1>Вход</h1>
      <p className="lede">Один аккаунт для сайта и Telegram Mini App. Авторизация проходит через Telegram.</p>
      <div id="telegram-login" />
      {settings?.features.dev_login && (
        <button className="btn-primary" style={{ marginTop: 18 }} onClick={() => loginDev().then(() => navigate("/"))}>
          Демо-вход
        </button>
      )}
    </main>
  );
}
