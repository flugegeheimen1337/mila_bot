import { useQuery } from "@tanstack/react-query";
import { useParams } from "react-router-dom";

import { api } from "../lib/api";

export function LegalPage() {
  const { code = "" } = useParams();
  const doc = useQuery({
    queryKey: ["legal", code],
    queryFn: () => api<{ title: string; html: string }>(`/api/legal/${code}`),
  });
  return (
    <main className="screen">
      <h1>{doc.data?.title || "Документ"}</h1>
      <article className="article" dangerouslySetInnerHTML={{ __html: doc.data?.html || "" }} />
    </main>
  );
}
