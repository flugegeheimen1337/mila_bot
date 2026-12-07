import { useMutation, useQuery } from "@tanstack/react-query";
import { Link, useParams, useSearchParams } from "react-router-dom";

import { useAuth } from "../auth";
import { api } from "../lib/api";
import type { Order } from "../types";

export function MockPayPage() {
  const { paymentId } = useParams();
  const { refresh } = useAuth();
  const pay = useMutation({
    mutationFn: () => api<{ status: string }>(`/api/payments/mock/${paymentId}/confirm`, { method: "POST" }),
    onSuccess: () => refresh(),
  });
  return (
    <main className="screen">
      <h1>Тестовая оплата</h1>
      <p className="lede">Это локальный провайдер. Деньги не списываются. В production этот экран недоступен.</p>
      <button className="btn-primary" disabled={pay.isPending} onClick={() => pay.mutate()}>
        {pay.isPending ? "Проверяем..." : "Подтвердить тестовую оплату"}
      </button>
      {pay.isSuccess && <p className="callout">Пакет начислен. <Link to="/">На главную</Link></p>}
      {pay.isError && <p className="error-box">{pay.error instanceof Error ? pay.error.message : "Ошибка"}</p>}
    </main>
  );
}

export function PayReturnPage() {
  const [params] = useSearchParams();
  const orderId = params.get("order_id");
  const { refresh } = useAuth();
  const sync = useQuery({
    queryKey: ["yookassa-sync", orderId],
    enabled: Boolean(orderId),
    queryFn: async () => {
      const result = await api<{ status: string }>(`/api/payments/yookassa/sync?order_id=${orderId}`, { method: "POST" });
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
      <h1>Проверяем оплату</h1>
      <p className="lede">Статус берётся у ЮKassa, а не из адреса страницы.</p>
      {sync.isLoading && <div className="skeleton" />}
      {sync.data && <div className="callout">Статус проверки: {sync.data.status}. Заказ: {order.data?.status || "..."}</div>}
      <Link className="btn-primary" to="/profile/packages">К пакетам</Link>
    </main>
  );
}
