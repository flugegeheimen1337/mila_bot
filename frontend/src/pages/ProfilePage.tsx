import { Link, useParams } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";

import { useAuth, useTheme } from "../auth";
import { documentTitle, useI18n } from "../i18n";
import { api } from "../lib/api";
import { creditsLabel, formatDate, formatMoney } from "../lib/format";
import { pickText } from "../lib/text";
import type { Order } from "../types";

export function ProfilePage() {
  const section = useParams().section;
  const { me, settings, logout } = useAuth();
  const { t, lang } = useI18n();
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
              <h1>{me.first_name} {me.last_name}</h1>
              <div className="muted">{me.username ? `@${me.username}` : t.professional}</div>
            </div>
          </div>
          <Link to="/packages" className="balance">
            <span>{t.balance}</span>
            <strong>{creditsLabel(me.balance, lang)}</strong>
            <p>{t.balanceHint}</p>
          </Link>
          <div className="menu" style={{ marginTop: 16 }}>
            <Link to="/library">{t.myLibrary} <span>{me.library_count}</span></Link>
            <Link to="/profile/orders">{t.orders}</Link>
            <Link to="/profile/packages">{t.packageTerms}</Link>
            <Link to="/profile/favorites">{t.favorites}</Link>
            <Link to="/profile/settings">{t.accountSettings}</Link>
            <Link to="/profile/support">{t.help}</Link>
          </div>
        </>
      )}
      {section === "orders" && <Orders />}
      {section === "packages" && (
        <section>
          <h1>{t.packages}</h1>
          <div className="list">
            {me.packages.map((item) => (
              <div key={item.id} className="callout">
                <strong>{item.title}</strong>
                <p>{creditsLabel(item.credits_remaining, lang)} {t.of} {item.credits_total}</p>
                <p className="muted">{t.until} {formatDate(item.expires_at, settings?.display_timezone, lang)} · {item.status}</p>
              </div>
            ))}
            {me.packages.length === 0 && <div className="empty">{t.noPackages}</div>}
          </div>
        </section>
      )}
      {section === "favorites" && <Favorites />}
      {section === "settings" && (
        <Settings theme={theme} setTheme={setTheme} onLogout={logout} />
      )}
      {section === "support" && (
        <section>
          <h1>{t.support}</h1>
          <div className="callout">
            <p>{settings?.support_contact || t.supportMissing}</p>
            {settings?.support_url && <a href={settings.support_url}>{t.write}</a>}
            <div className="menu" style={{ marginTop: 12 }}>
              {settings?.documents.map((doc) => (
                <Link key={doc.code} to={`/legal/${doc.code}`}>{documentTitle(doc.title, lang)}</Link>
              ))}
            </div>
          </div>
        </section>
      )}
    </main>
  );
}

function Orders() {
  const { t } = useI18n();
  const orders = useQuery({ queryKey: ["orders"], queryFn: () => api<{ items: Order[] }>("/api/orders") });
  return (
    <section>
      <h1>{t.orders}</h1>
      <div className="list">
        {orders.data?.items.map((item) => (
          <div key={item.id} className="callout">
            <strong>{item.title}</strong>
            <p>{formatMoney(item.amount_minor, item.currency)} · {item.status}</p>
            <p className="muted">{item.provider}</p>
          </div>
        ))}
        {orders.data?.items.length === 0 && <div className="empty">{t.noOrders}</div>}
      </div>
    </section>
  );
}

function Favorites() {
  const { t, lang } = useI18n();
  const favorites = useQuery({
    queryKey: ["favorites"],
    queryFn: () => api<{ items: { id: string; title: string; title_en?: string }[] }>("/api/favorites"),
  });
  return (
    <section>
      <h1>{t.favorites}</h1>
      <div className="list">
        {favorites.data?.items.map((item) => (
          <Link key={item.id} to={`/material/${item.id}`} className="row"><span /><strong>{pickText(lang, item.title, item.title_en)}</strong><span>›</span></Link>
        ))}
        {favorites.data?.items.length === 0 && <div className="empty">{t.favoritesEmpty}</div>}
      </div>
    </section>
  );
}

function Settings({ theme, setTheme, onLogout }: { theme: string; setTheme: (value: string) => void; onLogout: () => Promise<void> }) {
  const { me, refresh } = useAuth();
  const { t } = useI18n();
  const save = useMutation({
    mutationFn: (body: Record<string, boolean>) => api("/api/me", { method: "PATCH", body: JSON.stringify(body) }),
    onSuccess: () => refresh(),
  });
  if (!me) return null;
  return (
    <section>
      <h1>{t.settings}</h1>
      <div className="callout">
        <label><input type="checkbox" checked={me.notifications.expiry} onChange={(event) => save.mutate({ notify_expiry: event.target.checked })} /> {t.notifyExpiry}</label>
        <label><input type="checkbox" checked={me.notifications.new_materials} onChange={(event) => save.mutate({ notify_new_materials: event.target.checked })} /> {t.notifyNew}</label>
        <label><input type="checkbox" checked={me.notifications.burn} onChange={(event) => save.mutate({ notify_burn: event.target.checked })} /> {t.notifyBurn}</label>
        <p className="muted">{t.notifyPay}</p>
        <button className="btn" onClick={() => setTheme(theme === "dark" ? "light" : "dark")}>
          {theme === "dark" ? t.lightTheme : t.darkTheme}
        </button>
        <button className="btn-ghost" onClick={() => onLogout()}>{t.logout}</button>
      </div>
    </section>
  );
}
