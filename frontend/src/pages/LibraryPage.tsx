import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { useI18n } from "../i18n";
import { api } from "../lib/api";
import { pickText } from "../lib/text";
import type { MaterialCard, Page } from "../types";

export function LibraryPage() {
  const { t, lang } = useI18n();
  const [q, setQ] = useState("");
  const library = useQuery({
    queryKey: ["library", q],
    queryFn: () => api<Page<MaterialCard>>(`/api/library?page_size=50${q ? `&q=${encodeURIComponent(q)}` : ""}`),
  });
  return (
    <main className="screen">
      <h1>{t.myLibrary}</h1>
      <p className="lede">{t.libraryLede}</p>
      <div className="search">
        <input value={q} onChange={(event) => setQ(event.target.value)} placeholder={t.searchLibrary} aria-label={t.searchLibrary} />
      </div>
      {library.isLoading && <div className="skeleton" />}
      {library.data?.items.length === 0 && <div className="empty">{t.libraryEmpty}</div>}
      <div className="list" style={{ marginTop: 14 }}>
        {library.data?.items.map((item) => (
          <Link key={item.id} to={`/material/${item.id}`} className="row">
            {item.cover_url ? <img className="thumb" src={item.cover_url} alt="" /> : <div className="thumb" />}
            <span>
              <strong>{pickText(lang, item.title, item.title_en)}</strong>
              <small style={{ display: "block" }}>{item.category ? pickText(lang, item.category.title, item.category.title_en) : ""}</small>
            </span>
            <span>›</span>
          </Link>
        ))}
      </div>
    </main>
  );
}
