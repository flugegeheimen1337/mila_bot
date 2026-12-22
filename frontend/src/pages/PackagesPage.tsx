import { useMutation, useQuery } from "@tanstack/react-query";
import { useMemo, useState } from "react";
import { useNavigate } from "react-router-dom";

import { useAuth } from "../auth";
import { useI18n } from "../i18n";
import { ApiError, api } from "../lib/api";
import { creditsLabel, formatMoney, monthsLabel } from "../lib/format";
import { paymentMethods } from "../lib/payments";
import type { Offer, Order } from "../types";

export function PackagesPage() {
  const { settings, me, refresh } = useAuth();
  const { t, lang } = useI18n();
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
  const methods = useMemo(
    () =>
      paymentMethods({
        insideTelegram,
        starsEnabled: Boolean(settings?.features.stars),
        yookassaEnabled: Boolean(settings?.features.yookassa),
        payhotEnabled: Boolean(settings?.features.payhot),
        mockEnabled: Boolean(settings?.features.mock_payments),
        priceXtr: current?.price_xtr || 0,
      }),
    [current?.price_xtr, insideTelegram, settings],
  );
  const [method, setMethod] = useState(methods[0]?.id || "");
  const chosen = methods.find((item) => item.id === method) || methods[0];
  const packageIds = offers.data?.items.map((item) => item.id).join(",") || "";
  const quotes = useQuery({
    queryKey: ["payhot-quotes", packageIds],
    enabled: Boolean(settings?.features.payhot && packageIds),
    queryFn: async () => {
      const items = offers.data?.items || [];
      const rows = await Promise.all(
        items.map((item) => api<{ amount_minor: number; currency: string }>(`/api/payments/payhot/quote?package_id=${item.id}`)),
      );
      return Object.fromEntries(items.map((item, index) => [item.id, rows[index]]));
    },
  });
  const quote = current ? quotes.data?.[current.id] : undefined;

  const buy = useMutation({
    mutationFn: async () => {
      if (!current || !chosen) throw new ApiError(409, "unavailable", t.payDown);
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
          setMessage(t.payPending);
        });
        return;
      }
      if (order.confirmation_url) {
        window.location.href = order.confirmation_url;
        return;
      }
      setMessage(t.invoiceNoLink);
    },
    onError: (reason) => setMessage(reason instanceof Error ? reason.message : t.orderFailed),
  });

  const price = current
    ? chosen?.provider === "stars"
      ? formatMoney(current.price_xtr, "XTR")
      : chosen?.provider === "payhot"
        ? quote
          ? formatMoney(quote.amount_minor, "EUR")
          : ""
        : formatMoney(current.price_rub_kopecks, "RUB")
    : "";

  return (
    <main className="screen">
      <h1>{t.choosePackage}</h1>
      <p className="lede">{t.packageLede}</p>
      <div className="list">
        {offers.data?.items.map((item) => (
          <button
            key={item.id}
            className={`offer ${current?.id === item.id ? "selected" : ""}`}
            onClick={() => setSelected(item.id)}
          >
            <span>{current?.id === item.id ? "●" : "○"}</span>
            <span>
              <strong>{creditsLabel(item.credits, lang)}</strong>
              <small className="muted" style={{ display: "block" }}>{t.accessFor} {monthsLabel(item.duration_months, lang)}</small>
              {item.is_recommended && <span className="recommend">{t.recommended}</span>}
            </span>
            <span className="price">{chosen?.provider === "stars" ? formatMoney(item.price_xtr, "XTR") : chosen?.provider === "payhot" && quotes.data?.[item.id] ? formatMoney(quotes.data[item.id].amount_minor, "EUR") : formatMoney(item.price_rub_kopecks, "RUB")}</span>
          </button>
        ))}
      </div>
      <h2>{t.payMethod}</h2>
      <div className="pay-methods">
        {methods.length === 0 && <div className="empty">{t.payUnavailable}</div>}
        {methods.map((item) => (
          <button key={item.id} className={`offer ${chosen?.id === item.id ? "selected" : ""}`} onClick={() => setMethod(item.id)}>
            <span>{chosen?.id === item.id ? "●" : "○"}</span>
            <span>{item.id === "card" ? t.payCard : item.id === "sbp" ? t.paySbp : item.id === "foreign" ? t.payForeign : item.id === "applepay" ? t.payApple : item.id === "googlepay" ? t.payGoogle : item.id === "mock" ? t.payMock : item.label}</span>
            <span />
          </button>
        ))}
      </div>
      {chosen?.id === "card" && <p className="muted">{t.mirNote}</p>}
      {chosen?.provider === "payhot" && <p className="muted">{t.payhotNote}</p>}
      {chosen?.provider === "payhot" && quotes.isError && <p className="error-box">{quotes.error instanceof Error ? quotes.error.message : t.payDown}</p>}
      {chosen?.provider === "yookassa" && (
        <label className="email-field">
          <input value={email} onChange={(event) => setEmail(event.target.value)} type="email" required placeholder={t.emailReceipt} aria-label={t.emailReceipt} />
          <small className="muted">{t.emailHint}</small>
        </label>
      )}
      {chosen?.provider === "mock" && <p className="muted">{t.mockNote}</p>}
      <div className="sticky-action">
        <button
          className="btn-primary"
          disabled={!current || !chosen || buy.isPending || (chosen?.provider === "yookassa" && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email.trim())) || (chosen?.provider === "payhot" && !quote)}
          onClick={() => buy.mutate()}
        >
          {buy.isPending ? t.creatingInvoice : `${t.pay} ${price}`}
        </button>
      </div>
      {message && <p className="callout">{message}</p>}
    </main>
  );
}
