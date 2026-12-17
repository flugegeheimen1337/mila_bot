import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";

import { useAuth } from "../auth";
import { useI18n } from "../i18n";
import { api } from "../lib/api";
import { creditsLabel, formatDate } from "../lib/format";
import { pickText } from "../lib/text";
import type { MaterialCard, Page } from "../types";

export function HomePage() {
  const { me, settings } = useAuth();
  const { t, lang } = useI18n();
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
            {t.welcome}
            <span className="title-brand">{t.welcomeTo} {settings?.app_name || "BAAV CASEBOOK"}</span>
          </h1>
          <p className="lede">{lang === "en" ? t.subtitle : settings?.app_subtitle}</p>
          <form className="search" action="/catalog">
            <SearchIcon />
            <input name="q" placeholder={t.searchMaterials} aria-label={t.searchMaterials} />
          </form>
          <Link to="/packages" className="balance">
            <span>{t.balance}</span>
            <strong>{creditsLabel(me?.balance || 0, lang)}</strong>
            <p>{t.balanceHint}</p>
          </Link>
          <Link to="/catalog" className="hint">
            {t.pickCase} <span>→</span>
          </Link>
          {active && (
            <div className="package-card">
              <div className="mark">▣</div>
              <div>
                <strong>{t.packageActive}</strong>
                <div className="muted">{t.until} {formatDate(active.expires_at, settings?.display_timezone, lang)}</div>
              </div>
              <b>{creditsLabel(active.credits_remaining, lang)}</b>
            </div>
          )}
        </section>
        {(materials.isLoading || (materials.data?.items.length ?? 0) > 0) && <section>
          <div className="section-head">
            <h2>{t.popular}</h2>
            <Link to="/catalog">{t.seeAll}</Link>
          </div>
          {materials.isLoading && <div className="skeleton" />}
          <div className="h-scroll">
            {materials.data?.items.map((item) => (
              <Link key={item.id} to={`/material/${item.id}`} className="h-card">
                {item.cover_url ? <img src={item.cover_url} alt="" /> : <div className="cover" />}
                <div>
                  <strong>{pickText(lang, item.title, item.title_en)}</strong>
                  <span className="muted">{item.category ? pickText(lang, item.category.title, item.category.title_en) : ""}</span>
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
