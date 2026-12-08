import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";

import { useAuth, useTheme } from "../auth";
import { api } from "../lib/api";
import { creditsLabel, formatDate, formatMoney } from "../lib/format";
import type { Order } from "../types";

export function ProfilePage() {
  const section = useParams().section;
  const { me, settings, logout } = useAuth();
  const { theme, setTheme } = useTheme();
  if (!me) return null;
  const initials = `${me.first_name?.[0] || ""}${me.last_name?.[0] || ""}`.toUpperCase();
  return (
    <main className="screen">
      {!section && (
        <>
          <div className="profile-head">
            {me.photo_url ? <img className="avatar" src={me.photo_url} alt="" /> : <div className="avatar-fallback">{initials || "AB"}</div>}
            <div>
              <h1 style={{ fontSize: 28 }}>{me.first_name} {me.last_name}</h1>
              <div className="muted">{me.username ? `@${me.username}` : "Профессиональный аккаунт"}</div>
            </div>
          </div>
          <Link to="/packages" className="balance">
            <span>Баланс</span>
            <strong>{creditsLabel(me.balance)}</strong>
            <p>Доступно для открытия материалов</p>
          </Link>
          <div className="menu" style={{ marginTop: 16 }}>
            <Link to="/library">Моя библиотека <span>{me.library_count}</span></Link>
            <Link to="/profile/orders">История покупок</Link>
            <Link to="/profile/packages">Срок действия пакетов</Link>
            <Link to="/profile/favorites">Избранное</Link>
            <Link to="/profile/settings">Настройки аккаунта</Link>
            <Link to="/profile/support">Помощь и поддержка</Link>
          </div>
        </>
      )}
      {section === "orders" && <Orders />}
      {section === "packages" && (
        <section>
          <h1>Пакеты</h1>
          <div className="list">
            {me.packages.map((item) => (
              <div key={item.id} className="callout">
                <strong>{item.title}</strong>
                <p>{creditsLabel(item.credits_remaining)} из {item.credits_total}</p>
                <p className="muted">до {formatDate(item.expires_at, settings?.display_timezone)} · {item.status}</p>
              </div>
            ))}
            {me.packages.length === 0 && <div className="empty">Активных пакетов нет.</div>}
          </div>
        </section>
      )}
      {section === "favorites" && <Favorites />}
      {section === "settings" && (
        <Settings theme={theme} setTheme={setTheme} onLogout={logout} />
      )}
      {section === "support" && (
        <section>
          <h1>Поддержка</h1>
          <div className="callout">
            <p>{settings?.support_contact || "Контакт поддержки появится здесь после настройки."}</p>
            {settings?.support_url && <a href={settings.support_url}>Написать</a>}
            <div className="menu" style={{ marginTop: 12 }}>
              {settings?.documents.map((doc) => (
                <Link key={doc.code} to={`/legal/${doc.code}`}>{doc.title}</Link>
              ))}
            </div>
          </div>
        </section>
      )}
    </main>
  );
}

function Orders() {
  const orders = useQuery({ queryKey: ["orders"], queryFn: () => api<{ items: Order[] }>("/api/orders") });
  return (
    <section>
      <h1>История покупок</h1>
      <div className="list">
        {orders.data?.items.map((item) => (
          <div key={item.id} className="callout">
            <strong>{item.title}</strong>
            <p>{formatMoney(item.amount_minor, item.currency)} · {item.status}</p>
            <p className="muted">{item.provider}</p>
          </div>
        ))}
        {orders.data?.items.length === 0 && <div className="empty">Покупок пока нет.</div>}
      </div>
    </section>
  );
}

function Favorites() {
  const favorites = useQuery({
    queryKey: ["favorites"],
    queryFn: () => api<{ items: { id: string; title: string }[] }>("/api/favorites"),
  });
  return (
    <section>
      <h1>Избранное</h1>
      <div className="list">
        {favorites.data?.items.map((item) => (
          <Link key={item.id} to={`/material/${item.id}`} className="row"><span /><strong>{item.title}</strong><span>›</span></Link>
        ))}
        {favorites.data?.items.length === 0 && <div className="empty">Отмечайте материалы, чтобы вернуться к ним.</div>}
      </div>
    </section>
  );
}

function Settings({ theme, setTheme, onLogout }: { theme: string; setTheme: (value: string) => void; onLogout: () => Promise<void> }) {
  const { me, refresh } = useAuth();
  const save = useMutation({
    mutationFn: (body: Record<string, boolean>) => api("/api/me", { method: "PATCH", body: JSON.stringify(body) }),
    onSuccess: () => refresh(),
  });
  if (!me) return null;
  return (
    <section>
      <h1>Настройки</h1>
      <div className="callout">
        <label><input type="checkbox" checked={me.notifications.expiry} onChange={(event) => save.mutate({ notify_expiry: event.target.checked })} /> Напоминания о сроке пакета</label>
        <label><input type="checkbox" checked={me.notifications.new_materials} onChange={(event) => save.mutate({ notify_new_materials: event.target.checked })} /> Новые материалы</label>
        <label><input type="checkbox" checked={me.notifications.burn} onChange={(event) => save.mutate({ notify_burn: event.target.checked })} /> Сообщение о сгорании остатка</label>
        <p className="muted">Сообщение об оплате отправляется всегда: это служебное уведомление.</p>
        <button className="btn" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
          {theme === "dark" ? "Светлая тема" : "Тёмная тема"}
        </button>
        <button className="btn-ghost" onClick={() => onLogout()}>Выйти</button>
      </div>
    </section>
  );
}
