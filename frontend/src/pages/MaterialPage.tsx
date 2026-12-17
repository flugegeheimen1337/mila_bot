import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";

import { useAuth } from "../auth";
import { useI18n } from "../i18n";
import { ApiError, api } from "../lib/api";
import { creditsLabel } from "../lib/format";
import { pickText } from "../lib/text";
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
  const { t, lang } = useI18n();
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
      setError(reason instanceof Error ? reason.message : t.openFailed);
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
  if (material.isError || !material.data) return <main className="screen"><div className="error-box">{t.materialUnavailable}</div></main>;
  const item = material.data;
  const title = pickText(lang, item.title, item.title_en);
  const summary = pickText(lang, item.summary, item.summary_en);
  const outline = pickText(lang, item.content_outline, item.content_outline_en);
  const body = pickText(lang, item.body_html, item.body_html_en);
  const categoryTitle = item.category ? pickText(lang, item.category.title, item.category.title_en) : "";
  const showingRussian = lang === "en" && (!item.title_en.trim() || !item.summary_en.trim() || (item.has_access && !item.body_html_en?.trim()));
  const sections = splitSections(body);
  const active = sections.find((section) => section.id === tab);

  return (
    <main className="screen">
      <div className="hero">
        {item.cover_url ? <img src={item.cover_url} alt="" /> : <div className="cover" style={{ height: 280 }} />}
        {item.has_access && <span className="badge">{t.materialOpen}</span>}
      </div>
      <h1>{title}</h1>
      <p className="muted">{categoryTitle}</p>
      {showingRussian && <p className="muted">{t.cardOriginal}</p>}
      {outline && <p className="lede">{outline}</p>}
      {item.has_access && (
        <div className="chips material-tabs">
          <button type="button" className={tab === "about" ? "chip active" : "chip"} onClick={() => setTab("about")}>{t.about}</button>
          {sections.map((section) => (
            <button key={section.id} type="button" className={tab === section.id ? "chip active" : "chip"} onClick={() => setTab(section.id)}>
              {section.title}
            </button>
          ))}
        </div>
      )}
      {(tab === "about" || !item.has_access) && (
        <section className="callout">
          <h2 style={{ marginTop: 0 }}>{t.aboutMaterial}</h2>
          <p>{summary}</p>
        </section>
      )}
      {item.has_access && active && (
        <article className="article" dangerouslySetInnerHTML={{ __html: active.html }} />
      )}
      {item.has_access && item.gallery.length > 0 && !body.includes("<img") && (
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
          <button className="btn-primary" onClick={() => setConfirm(true)}>{t.openForOne}</button>
          <p className="muted" style={{ textAlign: "center" }}>{t.inside} {item.gallery_count} {t.photos}</p>
        </div>
      )}
      {item.has_access && (
        <button className="btn-ghost" onClick={() => favorite.mutate()}>{item.favorite ? t.removeFavorite : t.addFavorite}</button>
      )}
      {error && <p className="error-box">{error}</p>}
      {confirm && (
        <div className="sheet" onClick={() => setConfirm(false)}>
          <div className="panel" onClick={(event) => event.stopPropagation()}>
            <h2>{t.openQuestion}</h2>
            <p>{t.spend} {creditsLabel(Math.max((me?.balance || 0) - 1, 0), lang)}. {t.reopenFree}</p>
            <button className="btn-primary" disabled={open.isPending} onClick={() => open.mutate()}>
              {open.isPending ? t.opening : t.confirm}
            </button>
            <button className="btn-ghost" onClick={() => setConfirm(false)}>{t.cancel}</button>
            {(me?.balance || 0) < 1 && <Link to="/packages">{t.buyPackage}</Link>}
          </div>
        </div>
      )}
      {photo && (
        <div className="lightbox">
          <button className="btn-ghost" style={{ color: "white" }} onClick={() => setPhoto(null)}>{t.close}</button>
          <img src={photo} alt="" />
        </div>
      )}
    </main>
  );
}
