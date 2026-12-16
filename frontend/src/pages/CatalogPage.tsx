import { Link, useParams, useSearchParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useI18n } from "../i18n";
import { api } from "../lib/api";
import type { Category, MaterialCard, Page } from "../types";

export function CatalogPage() {
  const { t } = useI18n();
  const { slug } = useParams();
  const [params, setParams] = useSearchParams();
  const initial = params.get("q") || "";
  const [q, setQ] = useState(initial);
  const categories = useQuery({
    queryKey: ["categories"],
    queryFn: () => api<{ items: Category[] }>("/api/categories"),
  });
  const materials = useQuery({
    queryKey: ["materials", slug || "all", q],
    queryFn: () => {
      const search = new URLSearchParams();
      if (q) search.set("q", q);
      if (slug) search.set("category", slug);
      search.set("page_size", "30");
      return api<Page<MaterialCard>>(`/api/materials?${search.toString()}`);
    },
  });
  const roots = (categories.data?.items || []).filter((item) => !item.parent_id);
  const showingMaterials = Boolean(slug || q);

  return (
    <main className="screen">
      <h1>{t.catalog}</h1>
      <form
        className="search"
        onSubmit={(event) => {
          event.preventDefault();
          setParams(q ? { q } : {});
        }}
      >
        <input value={q} onChange={(event) => setQ(event.target.value)} placeholder={t.searchCatalog} aria-label={t.searchCatalog} />
      </form>
      <div className="chips">
        <Link className={`chip ${slug ? "" : "active"}`} to="/catalog">{t.allTopics}</Link>
        {roots.map((item) => (
          <Link key={item.id} className={`chip ${slug === item.slug ? "active" : ""}`} to={`/catalog/${item.slug}`}>
            {item.title}
          </Link>
        ))}
      </div>
      {materials.isLoading && <div className="skeleton" />}
      {!showingMaterials && (
        <div className="list">
          {roots.map((item) => (
            <Link key={item.id} to={`/catalog/${item.slug}`} className="row">
              <div className="thumb thumb-mark" aria-hidden="true">{item.title.trim().slice(0, 1)}</div>
              <span>
                <strong>{item.title}</strong>
                <small style={{ display: "block" }}>{item.description}</small>
              </span>
              <span>›</span>
            </Link>
          ))}
        </div>
      )}
      {showingMaterials && (
        <div className="list">
          {materials.data?.items.length === 0 && <div className="empty">{t.nothingFound}</div>}
          {materials.data?.items.map((item) => (
            <Link key={item.id} to={`/material/${item.id}`} className="row">
              {item.cover_url ? <img className="thumb" src={item.cover_url} alt="" /> : <div className="thumb thumb-mark" aria-hidden="true">{item.title.trim().slice(0, 1)}</div>}
              <span>
                <strong>{item.title}</strong>
                <small style={{ display: "block" }}>{item.has_access ? t.inLibrary : item.category?.title}</small>
              </span>
              <span>›</span>
            </Link>
          ))}
        </div>
      )}
    </main>
  );
}
