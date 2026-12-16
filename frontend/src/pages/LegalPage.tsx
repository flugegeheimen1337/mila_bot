import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router-dom";

import { documentTitle, useI18n } from "../i18n";
import { api } from "../lib/api";

export function LegalPage() {
  const { t, lang } = useI18n();
  const { code = "" } = useParams();
  const doc = useQuery({
    queryKey: ["legal", code],
    queryFn: () => api<{ title: string; html: string }>(`/api/legal/${code}`),
  });
  return (
    <main className="screen">
      <h1>{doc.data?.title ? documentTitle(doc.data.title, lang) : t.document}</h1>
      {lang === "en" && <p className="muted">{t.legalOriginal}</p>}
      <article className="article" dangerouslySetInnerHTML={{ __html: doc.data?.html || "" }} />
    </main>
  );
}
