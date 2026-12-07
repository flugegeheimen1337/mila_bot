import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { useState } from "react";

import { api } from "../lib/api";
import type { MaterialCard, Page } from "../types";

export function LibraryPage() {
  const [q, setQ] = useState("");
  const library = useQuery({
    queryKey: ["library", q],
    queryFn: () => api<Page<MaterialCard>>(`/api/library?page_size=50${q ? `&q=${encodeURIComponent(q)}` : ""}`),
  });
  return (
    <main className="screen">
      <h1>Моя библиотека</h1>
      <p className="lede">Открытые материалы остаются здесь и после окончания пакета.</p>
      <div className="search">
        <input value={q} onChange={(event) => setQ(event.target.value)} placeholder="Поиск по библиотеке" aria-label="Поиск по библиотеке" />
      </div>
      {library.isLoading && <div className="skeleton" />}
      {library.data?.items.length === 0 && <div className="empty">Пока пусто. Откройте первый материал в каталоге.</div>}
      <div className="list" style={{ marginTop: 14 }}>
        {library.data?.items.map((item) => (
          <Link key={item.id} to={`/material/${item.id}`} className="row">
            {item.cover_url ? <img className="thumb" src={item.cover_url} alt="" /> : <div className="thumb" />}
            <span>
              <strong>{item.title}</strong>
              <small style={{ display: "block" }}>{item.category?.title}</small>
            </span>
            <span>›</span>
          </Link>
        ))}
      </div>
    </main>
  );
}
