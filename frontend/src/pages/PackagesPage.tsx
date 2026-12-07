import { useMutation, useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";

import { useAuth } from "../auth";
import { ApiError, api } from "../lib/api";
import { creditsLabel, formatMoney, monthsLabel } from "../lib/format";
import type { Offer, Order } from "../types";

export function PackagesPage() {
  const { settings, me, refresh } = useAuth();
  const navigate = useNavigate();
  const offers = useQuery({
    queryKey: ["packages"],
    queryFn: () => api<{ items: Offer[] }>("/api/packages"),
  });
  const recommended = offers.data?.items.find((item) => item.is_recommended)?.id;
  const [selected, setSelected] = useState<string | null>(null);
  const [email, setEmail] = useState(me?.email || "");
  const [message, setMessage] = useState("");
  const current = offers.data?.items.find((item) => item.id === (selected || recommended)) || offers.data?.items[0];
  const insideTelegram = Boolean(window.Telegram?.WebApp?.initData);
  const methods = useMemo(() => {
    const features = settings?.features;
    const list: { id: string; provider: "stars" | "yookassa" | "mock"; method?: "bank_card" | "sbp"; label: string }[] = [];
    if (insideTelegram && features?.stars) list.push({ id: "stars", provider: "stars", label: "Telegram Stars" });
    if (!insideTelegram && features?.yookassa) {
      list.push({ id: "card", provider: "yookassa", method: "bank_card", label: "Банковская карта" });
      list.push({ id: "sbp", provider: "yookassa", method: "sbp", label: "СБП" });
    }
    if (features?.mock_payments) list.push({ id: "mock", provider: "mock", label: "Тестовая оплата" });
    return list;
  }, [insideTelegram, settings]);
  const [method, setMethod] = useState(methods[0]?.id || "");
  const chosen = methods.find((item) => item.id === method) || methods[0];

  const buy = useMutation({
    mutationFn: async () => {
      if (!current || !chosen) throw new ApiError(409, "unavailable", "Оплата сейчас недоступна");
      return api<Order>("/api/orders", {
        method: "POST",
        body: JSON.stringify({
          package_id: current.id,
          provider: chosen.provider,
          method: chosen.method,
          email: email || undefined,
        }),
      });
    },
    onSuccess: async (order) => {
      if (order.provider === "mock" && order.payment_id) {
        navigate(`/pay/mock/${order.payment_id}`);
        return;
      }
      if (order.provider === "stars" && order.confirmation_url && window.Telegram?.WebApp?.openInvoice) {
        window.Telegram.WebApp.openInvoice(order.confirmation_url, () => {
          refresh();
          setMessage("Если оплата прошла, баланс обновится в течение нескольких секунд.");
        });
        return;
      }
      if (order.confirmation_url) {
        window.location.href = order.confirmation_url;
        return;
      }
      setMessage("Счёт создан, но ссылка на оплату не получена.");
    },
    onError: (reason) => setMessage(reason instanceof Error ? reason.message : "Не удалось создать заказ"),
  });

  const price = current
    ? chosen?.provider === "stars"
      ? formatMoney(current.price_xtr, "XTR")
      : formatMoney(current.price_rub_kopecks, "RUB")
    : "";

  return (
    <main className="screen">
      <h1>Выберите пакет разборов</h1>
      <p className="lede">Откройте нужные материалы и получайте экспертные знания в удобном формате. Пакет не продлевается автоматически.</p>
      <div className="list">
        {offers.data?.items.map((item) => (
          <button
            key={item.id}
            className={`offer ${current?.id === item.id ? "selected" : ""}`}
            onClick={() => setSelected(item.id)}
          >
            <span>{current?.id === item.id ? "●" : "○"}</span>
            <span>
              <strong>{creditsLabel(item.credits)}</strong>
              <small className="muted" style={{ display: "block" }}>Доступ на {monthsLabel(item.duration_months)}</small>
              {item.is_recommended && <span className="recommend">Рекомендуем</span>}
            </span>
            <span className="price">{chosen?.provider === "stars" ? formatMoney(item.price_xtr, "XTR") : formatMoney(item.price_rub_kopecks, "RUB")}</span>
          </button>
        ))}
      </div>
      <h2>Способ оплаты</h2>
      <div className="pay-methods">
        {methods.length === 0 && <div className="empty">Оплата временно недоступна.</div>}
        {methods.map((item) => (
          <button key={item.id} className={`offer ${chosen?.id === item.id ? "selected" : ""}`} onClick={() => setMethod(item.id)}>
            <span>{chosen?.id === item.id ? "●" : "○"}</span>
            <span>{item.label}</span>
            <span />
          </button>
        ))}
      </div>
      {chosen?.provider === "yookassa" && (
        <label className="search" style={{ marginTop: 12 }}>
          <input value={email} onChange={(event) => setEmail(event.target.value)} placeholder="Email для чека" aria-label="Email для чека" />
        </label>
      )}
      {chosen?.provider === "mock" && <p className="muted">Тестовая оплата доступна только в среде разработки и не списывает деньги.</p>}
      <div className="sticky-action">
        <button className="btn-primary" disabled={!current || !chosen || buy.isPending} onClick={() => buy.mutate()}>
          {buy.isPending ? "Создаём счёт..." : `Оплатить ${price}`}
        </button>
      </div>
      {message && <p className="callout">{message}</p>}
    </main>
  );
}
