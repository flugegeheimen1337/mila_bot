import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { useAuth } from "../auth";
import { useI18n } from "../i18n";
import { api } from "../lib/api";
import type { Order } from "../types";

export function MockPayPage() {
  const { paymentId } = useParams();
  const { refresh } = useAuth();
  const { t } = useI18n();
  const pay = useMutation({
    mutationFn: () => api<{ status: string }>(`/api/payments/mock/${paymentId}/confirm`, { method: "POST" }),
    onSuccess: () => refresh(),
  });
  return (
    <main className="screen">
      <h1>{t.mockPay}</h1>
      <p className="lede">{t.mockLede}</p>
      <button className="btn-primary" disabled={pay.isPending} onClick={() => pay.mutate()}>
        {pay.isPending ? t.checking : t.confirmMock}
      </button>
      {pay.isSuccess && <p className="callout">{t.credited} <Link to="/">{t.homeLink}</Link></p>}
      {pay.isError && <p className="error-box">{pay.error instanceof Error ? pay.error.message : t.error}</p>}
    </main>
  );
}

export function PayReturnPage() {
  const [params] = useSearchParams();
  const orderId = params.get("order_id");
  const { refresh } = useAuth();
  const { t } = useI18n();
  const sync = useQuery({
    queryKey: ["yookassa-sync", orderId],
    enabled: Boolean(orderId),
    queryFn: async () => {
      const current = await api<Order>(`/api/orders/${orderId}`);
      const path = current.provider === "payhot" ? "/api/payments/payhot/sync" : "/api/payments/yookassa/sync";
      const result = await api<{ status: string }>(`${path}?order_id=${orderId}`, { method: "POST" });
      await refresh();
      return result;
    },
  });
  const order = useQuery({
    queryKey: ["order", orderId],
    enabled: Boolean(orderId),
    queryFn: () => api<Order>(`/api/orders/${orderId}`),
  });
  return (
    <main className="screen">
      <h1>{t.checkingPay}</h1>
      <p className="lede">{t.checkingLede}</p>
      {sync.isLoading && <div className="skeleton" />}
      {sync.data && <div className="callout">{t.checkStatus}: {sync.data.status}. {t.order}: {order.data?.status || "..."}</div>}
      <Link className="btn-primary" to="/profile/packages">{t.toPackages}</Link>
    </main>
  );
}
