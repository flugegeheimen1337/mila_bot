import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";

import { useAuth } from "../auth";
import { api } from "../lib/api";
import { creditsLabel, formatDate } from "../lib/format";
import type { MaterialCard, Page } from "../types";

export function HomePage() {
  const { me, settings } = useAuth();
  const materials = useQuery({
    queryKey: ["materials", "home"],
    queryFn: () => api<Page<MaterialCard>>("/api/materials?page_size=8"),
  });
  const active = me?.packages.filter((item) => item.status === "active" && item.credits_remaining > 0)[0];
  return (
    <main className="screen">
      <div className={`home-grid ${materials.data?.items.length ? "" : "single"}`}>
        <section>
          <h1>
            Добро пожаловать
            <span className="title-brand">в {settings?.app_name || "BAAV CASEBOOK"}</span>
          </h1>
          <p className="lede">{settings?.app_subtitle}</p>
          <form className="search" action="/catalog">
            <SearchIcon />
            <input name="q" placeholder="Поиск по материалам" aria-label="Поиск по материалам" />
          </form>
          <Link to="/packages" className="balance">
            <span>Баланс</span>
            <strong>{creditsLabel(me?.balance || 0)}</strong>
            <p>Доступно для открытия материалов</p>
          </Link>
          <Link to="/catalog" className="hint">
            Чтобы выбрать кейс, перейдите в каталог <span>→</span>
          </Link>
          {active && (
            <div className="package-card">
              <div className="mark">▣</div>
              <div>
                <strong>Пакет активен</strong>
                <div className="muted">до {formatDate(active.expires_at, settings?.display_timezone)}</div>
              </div>
              <b>{creditsLabel(active.credits_remaining)}</b>
            </div>
          )}
        </section>
        {(materials.isLoading || (materials.data?.items.length ?? 0) > 0) && <section>
          <div className="section-head">
            <h2>Популярные темы</h2>
            <Link to="/catalog">Смотреть все</Link>
          </div>
          {materials.isLoading && <div className="skeleton" />}
          <div className="h-scroll">
            {materials.data?.items.map((item) => (
              <Link key={item.id} to={`/material/${item.id}`} className="h-card">
                {item.cover_url ? <img src={item.cover_url} alt="" /> : <div className="cover" />}
                <div>
                  <strong>{item.title}</strong>
                  <span className="muted">{item.category?.title}</span>
                </div>
              </Link>
            ))}
          </div>
        </section>}
      </div>
    </main>
  );
}

function SearchIcon() {
  return <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"><circle cx="11" cy="11" r="7" /><path d="m20 20-3.5-3.5" /></svg>;
}
