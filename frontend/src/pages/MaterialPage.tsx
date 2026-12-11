import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { useAuth } from "../auth";
import { ApiError, api } from "../lib/api";
import { creditsLabel } from "../lib/format";
import type { MaterialDetail } from "../types";

function splitSections(html: string) {
  const matches = Array.from(html.matchAll(/<h2>([\s\S]*?)<\/h2>/gi));
  return matches.map((match, index) => {
    const start = match.index! + match[0].length;
    const end = matches[index + 1]?.index ?? html.length;
    const title = match[1].replace(/<[^>]+>/g, "").trim();
    return { id: `section-${index}`, title, html: html.slice(start, end).trim() };
  });
}

export function MaterialPage() {
  const { id } = useParams();
  const { me, refresh } = useAuth();
  const navigate = useNavigate();
  const client = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const [error, setError] = useState("");
  const [photo, setPhoto] = useState<string | null>(null);
  const [tab, setTab] = useState("about");
  useEffect(() => setTab("about"), [id]);
  const material = useQuery({
    queryKey: ["material", id],
    queryFn: () => api<MaterialDetail>(`/api/materials/${id}`),
  });
  const open = useMutation({
    mutationFn: () => api<{ balance: number }>(`/api/materials/${id}/open`, { method: "POST" }),
    onSuccess: async () => {
      setConfirm(false);
      await refresh();
      await client.invalidateQueries({ queryKey: ["material", id] });
    },
    onError: (reason) => {
      setConfirm(false);
      if (reason instanceof ApiError && reason.code === "insufficient_balance") {
        navigate("/packages");
        return;
      }
      setError(reason instanceof Error ? reason.message : "Не удалось открыть материал");
    },
  });
  const favorite = useMutation({
    mutationFn: () =>
      api(material.data?.favorite ? `/api/favorites/${id}` : `/api/favorites/${id}`, {
        method: material.data?.favorite ? "DELETE" : "POST",
      }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["material", id] }),
  });

  if (material.isLoading) return <main className="screen"><div className="skeleton" style={{ height: 280 }} /></main>;
  if (material.isError || !material.data) return <main className="screen"><div className="error-box">Материал недоступен.</div></main>;
  const item = material.data;
  const sections = splitSections(item.body_html || "");
  const active = sections.find((section) => section.id === tab);

  return (
    <main className="screen">
      <div className="hero">
        {item.cover_url ? <img src={item.cover_url} alt="" /> : <div className="cover" style={{ height: 280 }} />}
        {item.has_access && <span className="badge">Материал открыт</span>}
      </div>
      <h1>{item.title}</h1>
      <p className="muted">{item.category?.title}</p>
      {item.content_outline && <p className="lede">{item.content_outline}</p>}
      {item.has_access && (
        <div className="chips material-tabs">
          <button type="button" className={tab === "about" ? "chip active" : "chip"} onClick={() => setTab("about")}>Описание</button>
          {sections.map((section) => (
            <button key={section.id} type="button" className={tab === section.id ? "chip active" : "chip"} onClick={() => setTab(section.id)}>
              {section.title}
            </button>
          ))}
        </div>
      )}
      {(tab === "about" || !item.has_access) && (
        <section className="callout">
          <h2 style={{ marginTop: 0 }}>О материале</h2>
          <p>{item.summary}</p>
        </section>
      )}
      {item.has_access && active && (
        <article className="article" dangerouslySetInnerHTML={{ __html: active.html }} />
      )}
      {item.has_access && item.gallery.length > 0 && !item.body_html?.includes("<img") && (
        <div className="gallery" style={{ marginTop: 16 }}>
          {item.gallery.map((file) =>
            file.kind === "video" ? (
              <video key={file.id} src={file.url} controls style={{ width: "100%", borderRadius: 16 }} />
            ) : (
              <button key={file.id} onClick={() => setPhoto(file.url)} style={{ border: 0, padding: 0, background: "transparent" }}>
                <img src={file.thumb_url || file.url} alt={file.caption} />
              </button>
            ),
          )}
        </div>
      )}
      {!item.has_access && (
        <div className="sticky-action">
          <button className="btn-primary" onClick={() => setConfirm(true)}>Открыть за 1 разбор</button>
          <p className="muted" style={{ textAlign: "center" }}>Внутри: текст разбора и {item.gallery_count} фото</p>
        </div>
      )}
      {item.has_access && (
        <button className="btn-ghost" onClick={() => favorite.mutate()}>{item.favorite ? "Убрать из избранного" : "В избранное"}</button>
      )}
      {error && <p className="error-box">{error}</p>}
      {confirm && (
        <div className="sheet" onClick={() => setConfirm(false)}>
          <div className="panel" onClick={(event) => event.stopPropagation()}>
            <h2>Открыть материал?</h2>
            <p>Спишется 1 разбор. Останется {creditsLabel(Math.max((me?.balance || 0) - 1, 0))}. Повторное открытие бесплатное.</p>
            <button className="btn-primary" disabled={open.isPending} onClick={() => open.mutate()}>
              {open.isPending ? "Открываем..." : "Подтвердить"}
            </button>
            <button className="btn-ghost" onClick={() => setConfirm(false)}>Отмена</button>
            {(me?.balance || 0) < 1 && <Link to="/packages">Купить пакет</Link>}
          </div>
        </div>
      )}
      {photo && (
        <div className="lightbox">
          <button className="btn-ghost" style={{ color: "white" }} onClick={() => setPhoto(null)}>Закрыть</button>
          <img src={photo} alt="" />
        </div>
      )}
    </main>
  );
}
