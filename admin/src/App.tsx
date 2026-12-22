import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { FormEvent, useEffect, useState } from "react";
import { NavLink, Navigate, Route, Routes, useNavigate, useParams } from "react-router-dom";

import { ApiError, api, clearToken, getToken, saveToken } from "./api";
import { RichEditor } from "./editor";
import { MessageEditor } from "./message-editor";

type Material = {
  id: string;
  title: string;
  slug: string;
  status: string;
  summary: string;
  summary_en: string;
  category_id: string;
  content_outline: string;
  content_outline_en: string;
  body_html: string;
  body_html_en: string;
  title_en: string;
  is_featured: boolean;
  tag_names: string[];
  media: { id: string; file_id: string; kind: string; caption: string; url: string }[];
  cover_file_id: string | null;
};

const PAYMENT_STATUS: Record<string, string> = {
  pending: "ожидает оплаты",
  paid: "оплачен",
  succeeded: "оплачен",
  failed: "не прошёл",
  canceled: "отменён",
  refunded: "возврат",
};

const PAYMENT_PROVIDER: Record<string, string> = {
  yookassa: "ЮKassa",
  stars: "Stars",
  mock: "тест",
};

const TEMPLATE_NAMES: Record<string, string> = {
  bot_start: "Приветствие",
  bot_help: "Инструкция",
  bot_paysupport: "Вопрос об оплате",
  bot_open_button: "Кнопка открытия базы",
  bot_support_button: "Кнопка поддержки",
  notify_purchase: "Успешная оплата",
  notify_expiry_7d: "Пакет заканчивается через 7 дней",
  notify_expiry_3d: "Пакет заканчивается через 3 дня",
  notify_expiry_1d: "Пакет заканчивается завтра",
  notify_burn: "Сгорели неиспользованные разборы",
  notify_new_material: "Новый материал",
};

function statusPill(status: string) {
  const label = PAYMENT_STATUS[status] || status;
  const tone = status === "succeeded" || status === "paid" ? "ok" : status === "failed" || status === "canceled" ? "bad" : "wait";
  return <span className={`pill ${tone}`}>{label}</span>;
}

function money(amountMinor: number, currency: string) {
  if (currency === "RUB") return `${(amountMinor / 100).toLocaleString("ru-RU")} ₽`;
  if (currency === "XTR") return `${amountMinor.toLocaleString("ru-RU")} Stars`;
  if (currency === "EUR") return `${(amountMinor / 100).toLocaleString("ru-RU", { minimumFractionDigits: 2, maximumFractionDigits: 2 })} €`;
  return `${amountMinor.toLocaleString("ru-RU")} ${currency}`;
}

function whenMoscow(iso: string) {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso.slice(0, 16);
  return new Intl.DateTimeFormat("ru-RU", {
    timeZone: "Europe/Moscow",
    day: "numeric",
    month: "long",
    hour: "2-digit",
    minute: "2-digit",
  }).format(date);
}

const links = [
  ["/", "Главная"],
  ["/materials", "Материалы"],
  ["/categories", "Категории"],
  ["/packages", "Тарифы"],
  ["/users", "Пользователи"],
  ["/payments", "Платежи"],
  ["/notifications", "Уведомления"],
  ["/settings", "Настройки"],
];

export function App() {
  const [token, setToken] = useState(getToken());
  if (!token) return <Login onSuccess={setToken} />;
  return (
    <div className="layout">
      <aside>
        <div className="brand">BAAV <span>CASEBOOK</span></div>
        <p>Административная панель</p>
        {links.map(([to, label]) => (
          <NavLink key={to} to={to} end={to === "/"} className={({ isActive }) => (isActive ? "active" : "")}>
            {label}
          </NavLink>
        ))}
        <button
          onClick={() => {
            clearToken();
            setToken(null);
          }}
        >
          Выйти
        </button>
      </aside>
      <main>
        <Routes>
          <Route index element={<Dashboard />} />
          <Route path="materials" element={<Materials />} />
          <Route path="materials/:id" element={<MaterialEditor />} />
          <Route path="categories" element={<Categories />} />
          <Route path="packages" element={<Packages />} />
          <Route path="users" element={<Users />} />
          <Route path="users/:id" element={<UserCard />} />
          <Route path="payments" element={<Payments />} />
          <Route path="notifications" element={<Notifications />} />
          <Route path="settings" element={<Settings />} />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </main>
    </div>
  );
}

function Login({ onSuccess }: { onSuccess: (token: string) => void }) {
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [link, setLink] = useState<{ url: string; code: string } | null>(null);
  const [message, setMessage] = useState("Готовим вход...");
  const dev = useQuery({
    queryKey: ["public-settings"],
    queryFn: () => api<{ features: { dev_login: boolean } }>("/api/settings/public"),
  });

  useEffect(() => {
    let stop = false;
    let timer = 0;
    const start = async () => {
      try {
        const created = await api<{ url: string; code: string }>("/api/admin/auth/bot-link", { method: "POST", body: "{}" });
        if (stop) return;
        setLink(created);
        setMessage("Откройте бота и нажмите «Запустить». Страница войдёт сама. Первый вошедший становится владельцем.");
        const tick = async () => {
          if (stop) return;
          try {
            const result = await api<{ status: string; token?: string }>("/api/admin/auth/bot-link/poll", {
              method: "POST",
              body: JSON.stringify({ code: created.code }),
            });
            if (result.status === "ok" && result.token) {
              saveToken(result.token);
              onSuccess(result.token);
              return;
            }
          } catch (reason) {
            setMessage(reason instanceof Error ? reason.message : "Не удалось проверить вход");
            return;
          }
          timer = window.setTimeout(tick, 2000);
        };
        timer = window.setTimeout(tick, 2000);
      } catch (reason) {
        if (!stop) setMessage(reason instanceof Error ? reason.message : "Не удалось начать вход");
      }
    };
    void start();
    return () => {
      stop = true;
      window.clearTimeout(timer);
    };
  }, [onSuccess]);

  async function submit(event: FormEvent) {
    event.preventDefault();
    try {
      const result = await api<{ token: string }>("/api/admin/auth/dev-login", {
        method: "POST",
        body: JSON.stringify({ password }),
      });
      saveToken(result.token);
      onSuccess(result.token);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Не удалось войти");
    }
  }
  return (
    <form className="login" onSubmit={submit}>
      <h1>Вход в панель</h1>
      <p>Вход идёт через бота. Пока владельца нет, им становится первый, кто подтвердит вход.</p>
      {link && <a href={link.url} target="_blank" rel="noreferrer">Открыть Telegram</a>}
      <p>{message}</p>
      {dev.data?.features.dev_login && (
        <>
          <input type="password" value={password} onChange={(event) => setPassword(event.target.value)} placeholder="Пароль разработчика" />
          <button type="submit">Войти паролем</button>
        </>
      )}
      {error && <p className="error">{error}</p>}
    </form>
  );
}

function Dashboard() {
  const data = useQuery({ queryKey: ["dashboard"], queryFn: () => api<Record<string, unknown>>("/api/admin/dashboard") });
  const dash = data.data as {
    users?: number;
    active_users?: number;
    purchases?: number;
    opened_materials?: number;
    revenue?: { currency: string; amount_minor: number }[];
    recent_payments?: { id: string; package: string; amount_minor: number; currency: string; status: string; user_name: string; provider?: string; created_at?: string }[];
  } | undefined;
  if (!dash) return <p>Загрузка...</p>;
  return (
    <section>
      <h1>Главная</h1>
      <div className="stats">
        <Card label="Пользователи" value={dash.users} />
        <Card label="Активные за 30 дней" value={dash.active_users} />
        <Card label="Покупки" value={dash.purchases} />
        <Card label="Открытые материалы" value={dash.opened_materials} />
      </div>
      <div className="dash-grid">
        <section className="panel">
          <h2>Выручка</h2>
          {(dash.revenue || []).length === 0 && <p className="hint">Пока нет оплат</p>}
          {(dash.revenue || []).map((row) => (
            <p key={row.currency} className="revenue">{money(row.amount_minor, row.currency)}</p>
          ))}
        </section>
        <section className="panel">
          <h2>Последние платежи</h2>
          {(dash.recent_payments || []).length === 0 && <p className="hint">Платежей ещё нет</p>}
          {(dash.recent_payments || []).length > 0 && (
            <table className="table">
              <thead>
                <tr><th>Кто</th><th>Пакет</th><th className="num">Сумма</th><th>Статус</th></tr>
              </thead>
              <tbody>
                {(dash.recent_payments || []).map((row) => (
                  <tr key={row.id}>
                    <td>{row.user_name}</td>
                    <td>{row.package}</td>
                    <td className="num">{money(row.amount_minor, row.currency)}</td>
                    <td>{statusPill(row.status)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </section>
      </div>
    </section>
  );
}

function Card({ label, value }: { label: string; value?: number }) {
  return <div className="stat"><span>{label}</span><strong>{value ?? "—"}</strong></div>;
}

function Materials() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const list = useQuery({ queryKey: ["materials"], queryFn: () => api<{ items: Material[] }>("/api/admin/materials") });
  const categories = useQuery({ queryKey: ["categories"], queryFn: () => api<{ items: { id: string; title: string }[] }>("/api/admin/categories") });
  const create = useMutation({
    mutationFn: () =>
      api<{ id: string }>("/api/admin/materials", {
        method: "POST",
        body: JSON.stringify({
          title: "Новый материал",
          category_id: categories.data?.items[0]?.id,
          summary: "",
          content_outline: "",
          body_html: "<p></p>",
          tag_names: [],
        }),
      }),
    onSuccess: (result) => {
      queryClient.invalidateQueries({ queryKey: ["materials"] });
      navigate(`/materials/${result.id}`);
    },
  });
  return (
    <section>
      <header className="row-head"><h1>Материалы</h1><button onClick={() => create.mutate()} disabled={!categories.data?.items.length}>Создать</button></header>
      {!categories.data?.items.length && <p>Сначала создайте категорию.</p>}
      {list.data?.items.map((item) => (
        <button key={item.id} className="line" onClick={() => navigate(`/materials/${item.id}`)}>
          <b>{item.title}</b> <span>{item.status}</span>
        </button>
      ))}
    </section>
  );
}

function MaterialEditor() {
  const { id = "" } = useParams();
  const queryClient = useQueryClient();
  const material = useQuery({
    queryKey: ["material", id],
    queryFn: () => api<Material>(`/api/admin/materials/${id}`),
  });
  const categories = useQuery({ queryKey: ["categories"], queryFn: () => api<{ items: { id: string; title: string }[] }>("/api/admin/categories") });
  const [draft, setDraft] = useState<Material | null>(null);
  const [message, setMessage] = useState("");
  const current = draft || material.data;
  function patch(partial: Partial<Material>) {
    setDraft((prev) => ({ ...(prev || material.data!), ...partial }));
  }
  async function persist() {
    await api(`/api/admin/materials/${id}`, {
      method: "PATCH",
      body: JSON.stringify({
        title: current?.title,
        category_id: current?.category_id,
        summary: current?.summary,
        summary_en: current?.summary_en || "",
        content_outline: current?.content_outline,
        content_outline_en: current?.content_outline_en || "",
        body_html: current?.body_html,
        body_html_en: current?.body_html_en || "",
        title_en: current?.title_en || "",
        tag_names: current?.tag_names || [],
        is_featured: current?.is_featured,
      }),
    });
  }
  const save = useMutation({
    mutationFn: persist,
    onSuccess: () => {
      setMessage("Черновик сохранён");
      queryClient.invalidateQueries({ queryKey: ["material", id] });
    },
  });
  async function upload(file: File, kind: string) {
    const body = new FormData();
    body.append("file", file);
    body.append("kind", kind);
    await api(`/api/admin/materials/${id}/media`, { method: "POST", body });
    queryClient.invalidateQueries({ queryKey: ["material", id] });
  }
  async function publish() {
    try {
      await persist();
      const result = await api<{ warnings: string[] }>(`/api/admin/materials/${id}/publish`, {
        method: "POST",
        body: JSON.stringify({ confirm_consent: true }),
      });
      setMessage(result.warnings.length ? result.warnings.join(" ") : "Опубликовано");
      patch({ status: "published" });
      queryClient.invalidateQueries({ queryKey: ["material", id] });
    } catch (reason) {
      setMessage(reason instanceof Error ? reason.message : "Не опубликовано");
    }
  }
  if (!current) return <p>Загрузка...</p>;
  return (
    <section>
      <header className="row-head">
        <h1>Карточка</h1>
        <span>{current.status}</span>
      </header>
      <label>Название<input value={current.title} onChange={(event) => patch({ title: event.target.value })} /></label>
      <label>Название на английском<input value={current.title_en || ""} onChange={(event) => patch({ title_en: event.target.value })} /></label>
      <label>Категория
        <select value={current.category_id} onChange={(event) => patch({ category_id: event.target.value })}>
          {categories.data?.items.map((item) => <option key={item.id} value={item.id}>{item.title}</option>)}
        </select>
      </label>
      <label>Краткое описание, 300–500 знаков ({current.summary.length})
        <textarea value={current.summary} onChange={(event) => patch({ summary: event.target.value })} />
      </label>
      <label>Краткое описание на английском
        <textarea value={current.summary_en || ""} onChange={(event) => patch({ summary_en: event.target.value })} />
      </label>
      <label>Что входит в разбор
        <textarea value={current.content_outline} onChange={(event) => patch({ content_outline: event.target.value })} />
      </label>
      <label>Что входит в разбор, на английском
        <textarea value={current.content_outline_en || ""} onChange={(event) => patch({ content_outline_en: event.target.value })} />
      </label>
      <label>Теги через запятую
        <input value={(current.tag_names || []).join(", ")} onChange={(event) => patch({ tag_names: event.target.value.split(",").map((item) => item.trim()).filter(Boolean) })} />
      </label>
      <RichEditor value={current.body_html} onChange={(html) => patch({ body_html: html })} />
      <label>Текст на английском</label>
      <RichEditor value={current.body_html_en || ""} onChange={(html) => patch({ body_html_en: html })} placeholder="English text of the case" />
      <div
        className="drop"
        onDragOver={(event) => event.preventDefault()}
        onDrop={(event) => {
          event.preventDefault();
          const file = event.dataTransfer.files[0];
          if (file) upload(file, file.type.startsWith("video/") ? "video" : "image");
        }}
      >
        Перетащите фото или видео сюда
        <input type="file" accept="image/*,video/mp4,video/webm" onChange={(event) => event.target.files?.[0] && upload(event.target.files[0], "image")} />
        <input type="file" accept="image/*" onChange={(event) => event.target.files?.[0] && upload(event.target.files[0], "cover")} />
        <small>Второе поле — обложка</small>
      </div>
      <div className="media">
        {current.media?.map((item) => (
          <figure key={item.id}>
            {item.kind === "video" ? <video src={item.url} controls /> : <img src={item.url} alt={item.caption} />}
            <figcaption>{item.kind}</figcaption>
          </figure>
        ))}
      </div>
      <div className="preview">
        <h2>Предпросмотр</h2>
        <article dangerouslySetInnerHTML={{ __html: current.body_html }} />
      </div>
      <div className="actions">
        <button onClick={() => save.mutate()}>Сохранить</button>
        <button onClick={publish}>Опубликовать</button>
        <button
          onClick={async () => {
            await api(`/api/admin/materials/${id}/archive`, { method: "POST" });
            patch({ status: "archived" });
            setMessage("Материал в архиве. Уже открывшие его сохраняют доступ.");
          }}
        >
          В архив
        </button>
        <button
          onClick={async () => {
            await api(`/api/admin/materials/${id}/unpublish`, { method: "POST" });
            patch({ status: "draft" });
            setMessage("Снято с публикации. Купленный доступ сохранён.");
          }}
        >
          Снять с публикации
        </button>
      </div>
      <p>Публикация подтверждает, что материал согласован и не содержит лишних персональных данных. Архив скрывает карточку из каталога, но не забирает её у тех, кто уже открыл.</p>
      {message && <p className="ok">{message}</p>}
      {save.isError && <p className="error">{(save.error as Error).message}</p>}
    </section>
  );
}

function Categories() {
  const queryClient = useQueryClient();
  const list = useQuery({ queryKey: ["categories"], queryFn: () => api<{ items: { id: string; title: string; description: string; is_archived: boolean; parent_id: string | null }[] }>("/api/admin/categories") });
  const [title, setTitle] = useState("");
  const [description, setDescription] = useState("");
  return (
    <section>
      <h1>Категории</h1>
      <form
        onSubmit={async (event) => {
          event.preventDefault();
          await api("/api/admin/categories", { method: "POST", body: JSON.stringify({ title, description }) });
          setTitle("");
          setDescription("");
          queryClient.invalidateQueries({ queryKey: ["categories"] });
        }}
      >
        <input value={title} onChange={(event) => setTitle(event.target.value)} placeholder="Название" required />
        <input value={description} onChange={(event) => setDescription(event.target.value)} placeholder="Описание" />
        <button>Добавить</button>
      </form>
      <table className="table">
        <thead>
          <tr><th>Название</th><th className="status">Статус</th><th className="end"></th><th className="end"></th></tr>
        </thead>
        <tbody>
          {list.data?.items.map((item, index, items) => (
            <tr key={item.id}>
              <td>{item.parent_id ? "— " : ""}{item.title}</td>
              <td className="status">{item.is_archived ? "архив" : "активна"}</td>
              <td className="end">
                {index > 0 && (
                  <button
                    onClick={async () => {
                      const ids = items.map((row) => row.id);
                      [ids[index], ids[index - 1]] = [ids[index - 1], ids[index]];
                      await api("/api/admin/categories/reorder", { method: "POST", body: JSON.stringify({ ids }) });
                      queryClient.invalidateQueries({ queryKey: ["categories"] });
                    }}
                  >
                    Выше
                  </button>
                )}
              </td>
              <td className="end">
                <button onClick={() => api(`/api/admin/categories/${item.id}/archive`, { method: "POST" }).then(() => queryClient.invalidateQueries({ queryKey: ["categories"] }))}>В архив</button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function Packages() {
  const queryClient = useQueryClient();
  const list = useQuery({
    queryKey: ["admin-packages"],
    queryFn: () => api<{ items: { id: string; title: string; credits: number; price_rub_kopecks: number; price_xtr: number; duration_months: number; is_active: boolean; is_recommended: boolean; description: string; sort_order: number }[] }>("/api/admin/packages"),
  });
  return (
    <section>
      <h1>Тарифы</h1>
      <p>Изменение тарифа не меняет уже купленные пакеты: у покупки хранится снимок условий.</p>
      {list.data?.items.map((item) => (
        <form
          key={item.id}
          className="card"
          onSubmit={async (event) => {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            await api(`/api/admin/packages/${item.id}`, {
              method: "PATCH",
              body: JSON.stringify({
                title: form.get("title"),
                description: item.description,
                credits_count: Number(form.get("credits")),
                price_rub_kopecks: Math.round(Number(form.get("rub")) * 100),
                price_xtr: Number(form.get("xtr")),
                duration_months: Number(form.get("months")),
                is_active: form.get("active") === "on",
                is_recommended: form.get("recommended") === "on",
                sort_order: item.sort_order,
              }),
            });
            queryClient.invalidateQueries({ queryKey: ["admin-packages"] });
          }}
        >
          <label>Название <input name="title" defaultValue={item.title} /></label>
          <label>Разборы <input name="credits" type="number" min="1" defaultValue={item.credits} /></label>
          <label>Цена, ₽ <input name="rub" type="number" min="0" step="1" defaultValue={item.price_rub_kopecks / 100} /></label>
          <label>Цена в Stars <input name="xtr" type="number" min="0" defaultValue={item.price_xtr} /></label>
          <p className="hint">0 в Stars значит, что оплата звёздами выключена.</p>
          <label>Срок, месяцев <input name="months" type="number" min="1" defaultValue={item.duration_months} /></label>
          <label className="check"><input name="active" type="checkbox" defaultChecked={item.is_active} /> Активен</label>
          <label className="check"><input name="recommended" type="checkbox" defaultChecked={item.is_recommended} /> Рекомендуем</label>
          <button>Сохранить</button>
        </form>
      ))}
    </section>
  );
}

function Users() {
  const [q, setQ] = useState("");
  const navigate = useNavigate();
  const list = useQuery({
    queryKey: ["users", q],
    queryFn: () =>
      api<{
        items: {
          id: string;
          first_name: string;
          last_name: string | null;
          username: string | null;
          is_blocked: boolean;
          balance: number;
          library_count: number;
          created_at: string;
          last_seen_at: string | null;
        }[];
      }>(`/api/admin/users?q=${encodeURIComponent(q)}`),
  });
  return (
    <section>
      <h1>Пользователи</h1>
      <input value={q} onChange={(event) => setQ(event.target.value)} placeholder="Имя, username или Telegram ID" />
      <table className="table">
        <thead>
          <tr>
            <th>Имя</th>
            <th className="num">Баланс</th>
            <th className="num">Библиотека</th>
            <th>Заходил</th>
            <th>Статус</th>
          </tr>
        </thead>
        <tbody>
          {list.data?.items.map((item) => (
            <tr key={item.id} className="clickable" onClick={() => navigate(`/users/${item.id}`)}>
              <td>
                <strong>{[item.first_name, item.last_name].filter(Boolean).join(" ")}</strong>
                <span className="sub">{item.username ? `@${item.username}` : "без username"} · с {whenMoscow(item.created_at)}</span>
              </td>
              <td className="num">{item.balance}</td>
              <td className="num">{item.library_count}</td>
              <td>{item.last_seen_at ? whenMoscow(item.last_seen_at) : "ещё не заходил"}</td>
              <td><span className={`pill ${item.is_blocked ? "bad" : "ok"}`}>{item.is_blocked ? "заблокирован" : "активен"}</span></td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function UserCard() {
  const { id = "" } = useParams();
  const queryClient = useQueryClient();
  const user = useQuery({ queryKey: ["user", id], queryFn: () => api<Record<string, unknown>>(`/api/admin/users/${id}`) });
  const [reason, setReason] = useState("Корректировка по обращению");
  const [credits, setCredits] = useState(1);
  const [error, setError] = useState("");
  const data = user.data as {
    first_name?: string;
    last_name?: string;
    username?: string;
    balance?: number;
    library_count?: number;
    is_blocked?: boolean;
    packages?: { id: string; title: string; credits_remaining: number; status: string }[];
  } | undefined;
  if (!data) return <p>Загрузка...</p>;
  const name = [data.first_name, data.last_name].filter(Boolean).join(" ") || "Пользователь";
  return (
    <section>
      <h1>{name}</h1>
      <p className="hint">{data.username ? `@${data.username}` : "без username"}</p>
      <p>Баланс: {String(data.balance)}. В библиотеке: {String(data.library_count ?? 0)}. {data.is_blocked ? "Заблокирован" : "Активен"}</p>
      <label>Причина<input value={reason} onChange={(event) => setReason(event.target.value)} /></label>
      <label>Разборы<input type="number" value={credits} onChange={(event) => setCredits(Number(event.target.value))} /></label>
      <div className="button-row">
        <button
          onClick={async () => {
            try {
              await api(`/api/admin/users/${id}/credits`, { method: "POST", body: JSON.stringify({ credits, duration_months: 1, reason }) });
              setError("");
              queryClient.invalidateQueries({ queryKey: ["user", id] });
            } catch (reasonError) {
              setError(reasonError instanceof ApiError ? reasonError.message : "Ошибка");
            }
          }}
        >
          Начислить
        </button>
        <button
          onClick={() =>
            api(`/api/admin/users/${id}/block`, { method: "POST", body: JSON.stringify({ blocked: !data.is_blocked, reason }) }).then(() =>
              queryClient.invalidateQueries({ queryKey: ["user", id] }),
            )
          }
        >
          {data.is_blocked ? "Разблокировать" : "Заблокировать"}
        </button>
      </div>
      {(data.packages || []).map((item) => (
        <p key={item.id}>{item.title}: {item.credits_remaining} · {item.status}</p>
      ))}
      {error && <p className="error">{error}</p>}
    </section>
  );
}

function Payments() {
  const list = useQuery({
    queryKey: ["payments"],
    queryFn: () => api<{ items: { id: string; user_name: string; package: string; amount_minor: number; currency: string; status: string; provider: string; created_at: string }[] }>("/api/admin/payments"),
  });
  return (
    <section>
      <header className="row-head">
        <h1>Платежи</h1>
        <button
          onClick={async () => {
            const response = await fetch("/api/admin/payments/export", {
              headers: { Authorization: `Bearer ${getToken()}` },
            });
            const blob = await response.blob();
            const url = URL.createObjectURL(blob);
            const link = document.createElement("a");
            link.href = url;
            link.download = "payments.csv";
            link.click();
            URL.revokeObjectURL(url);
          }}
        >
          Скачать CSV
        </button>
      </header>
      <table className="table">
        <thead>
          <tr>
            <th>Дата</th>
            <th>Кто</th>
            <th>Пакет</th>
            <th className="num">Сумма</th>
            <th>Способ</th>
            <th>Статус</th>
          </tr>
        </thead>
        <tbody>
          {list.data?.items.map((item) => (
            <tr key={item.id}>
              <td>{whenMoscow(item.created_at)}</td>
              <td>{item.user_name}</td>
              <td>{item.package}</td>
              <td className="num">{money(item.amount_minor, item.currency)}</td>
              <td>{PAYMENT_PROVIDER[item.provider] || item.provider}</td>
              <td>{statusPill(item.status)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function Notifications() {
  const queryClient = useQueryClient();
  const list = useQuery({
    queryKey: ["templates"],
    queryFn: () => api<{ items: { code: string; title: string; body: string; is_active: boolean }[] }>("/api/admin/notification-templates"),
  });
  const [draft, setDraft] = useState("");
  const [files, setFiles] = useState<{ id: string; url: string; kind: "photo" | "video"; name: string }[]>([]);
  const [preview, setPreview] = useState("");
  const [sending, setSending] = useState(false);
  const [uploading, setUploading] = useState(false);
  async function addFiles(selected: FileList) {
    const room = 10 - files.length;
    const batch = [...selected].slice(0, room);
    if (!batch.length) return;
    setUploading(true);
    setPreview("");
    try {
      const saved: typeof files = [];
      for (const file of batch) {
        const body = new FormData();
        body.append("file", file);
        saved.push(await api("/api/admin/broadcasts/media", { method: "POST", body }));
      }
      setFiles((current) => [...current, ...saved].slice(0, 10));
    } catch (reason) {
      setPreview(reason instanceof Error ? reason.message : "Файл не загрузился");
    } finally {
      setUploading(false);
    }
  }
  async function broadcast(previewOnly: boolean) {
    const text = draft.trim();
    if (!text && files.length === 0) return;
    const attachments = files.length ? ` Вложений: ${files.length}.` : "";
    if (!previewOnly && !window.confirm(`Отправить это сообщение всем, кто не блокировал бота?${attachments}`)) return;
    setSending(true);
    try {
      const result = await api<{ recipients: number; text: string; media: number }>("/api/admin/broadcasts", {
        method: "POST",
        body: JSON.stringify({
          template_code: "broadcast_manual",
          text,
          media_ids: files.map((file) => file.id),
          preview_only: previewOnly,
        }),
      });
      const mediaNote = result.media ? ` Вложений: ${result.media}.` : "";
      setPreview(previewOnly ? `Получателей: ${result.recipients}.${mediaNote}` : `Поставлено в очередь: ${result.recipients}.${mediaNote}`);
      if (!previewOnly) {
        setDraft("");
        setFiles([]);
      }
    } catch (reason) {
      setPreview(reason instanceof Error ? reason.message : "Не отправилось");
    } finally {
      setSending(false);
    }
  }
  return (
    <section>
      <h1>Уведомления</h1>
      {list.data?.items.filter((item) => item.code !== "broadcast_manual").map((item) => (
        <form
          key={item.code}
          className="card"
          onSubmit={async (event) => {
            event.preventDefault();
            const form = new FormData(event.currentTarget);
            await api(`/api/admin/notification-templates/${item.code}`, {
              method: "PATCH",
              body: JSON.stringify({ title: form.get("title"), body: form.get("body"), is_active: form.get("active") === "on" }),
            });
            queryClient.invalidateQueries({ queryKey: ["templates"] });
          }}
        >
          <h2>{TEMPLATE_NAMES[item.code] || item.title}</h2>
          <p className="hint">
            {item.code === "bot_open_button" || item.code === "bot_support_button"
              ? "В боте виден текст из поля «Название». Нижнее поле — пометка для себя."
              : item.code === "bot_start"
                ? "Этот текст уходит каждому, кто нажимает «Старт», вместе с кнопкой открытия базы. Выделите фрагмент и нажмите Ж, К, Ч или З: так он придёт в сообщении. В карточке пустого чата остаётся обычный текст."
                : "Выделите фрагмент и нажмите Ж, К, Ч или З. Слова в фигурных скобках оставьте: бот подставит имя, пакет и даты."}
          </p>
          <label>Название <input name="title" defaultValue={item.title} /></label>
          <label>Текст <MessageEditor name="body" value={item.body} /></label>
          <label className="check"><input name="active" type="checkbox" defaultChecked={item.is_active} /> Использовать этот текст</label>
          <button>Сохранить текст</button>
        </form>
      ))}
      <h2>Рассылка всем</h2>
      <p className="hint">Сообщение уйдёт каждому, кто запускал бота и не заблокировал его. Выделите текст и нажмите Ж, К, Ч или З — в боте придёт оформление, не теги. Можно приложить до 10 фото или видео MP4 до 50 МБ. Короткий текст станет подписью к файлу. Текст длиннее 1024 знаков уйдёт следом отдельным сообщением.</p>
      <label>Текст
        <MessageEditor value={draft} onChange={setDraft} />
      </label>
      <label>Фото или видео
        <input
          type="file"
          accept="image/jpeg,image/png,image/webp,video/mp4"
          multiple
          disabled={uploading || files.length >= 10}
          onChange={(event) => {
            if (event.target.files?.length) void addFiles(event.target.files);
            event.target.value = "";
          }}
        />
      </label>
      {files.length > 0 && (
        <div className="media">
          {files.map((file) => (
            <figure key={file.id}>
              {file.kind === "photo" ? <img src={file.url} alt="" /> : <video src={file.url} />}
              <figcaption>{file.name}</figcaption>
              <button type="button" onClick={() => setFiles((current) => current.filter((item) => item.id !== file.id))}>Убрать</button>
            </figure>
          ))}
        </div>
      )}
      <div className="button-row">
        <button type="button" disabled={sending || uploading || (!draft.trim() && files.length === 0)} onClick={() => broadcast(true)}>Показать число получателей</button>
        <button type="button" disabled={sending || uploading || (!draft.trim() && files.length === 0)} onClick={() => broadcast(false)}>Отправить</button>
      </div>
      {preview && <p className={preview.startsWith("Получателей") || preview.startsWith("Поставлено") ? "ok" : "error"}>{preview}</p>}
    </section>
  );
}

function Settings() {
  const settings = useQuery({ queryKey: ["settings"], queryFn: () => api<Record<string, { value?: string; html?: string; title?: string }>>("/api/admin/settings") });
  const [message, setMessage] = useState("");
  async function save(key: string, value: object) {
    await api(`/api/admin/settings/${key}`, { method: "PATCH", body: JSON.stringify(value) });
    setMessage("Сохранено");
  }
  const data = settings.data;
  if (!data) return <p>Загрузка...</p>;
  return (
    <section>
      <h1>Настройки</h1>
      <p>Секретные ключи здесь не редактируются. Они задаются в переменных окружения сервера.</p>
      <label>Название
        <input defaultValue={data.app_name?.value || ""} onBlur={(event) => save("app_name", { value: event.target.value })} />
      </label>
      <label>Подзаголовок
        <textarea defaultValue={data.app_subtitle?.value || ""} onBlur={(event) => save("app_subtitle", { value: event.target.value })} />
      </label>
      <label>Контакт поддержки
        <input defaultValue={data.support_contact?.value || ""} onBlur={(event) => save("support_contact", { value: event.target.value })} />
      </label>
      <label>Ссылка поддержки
        <input defaultValue={data.support_url?.value || ""} onBlur={(event) => save("support_url", { value: event.target.value })} />
      </label>
      <label>{data.legal_terms?.title || "Согласие на обработку персональных данных"}
        <textarea className="tall" defaultValue={data.legal_terms?.html || ""} onBlur={(event) => save("legal_terms", { title: data.legal_terms?.title || "Согласие на обработку персональных данных", html: event.target.value })} />
      </label>
      <label>{data.legal_privacy?.title || "Политика конфиденциальности"}
        <textarea className="tall" defaultValue={data.legal_privacy?.html || ""} onBlur={(event) => save("legal_privacy", { title: data.legal_privacy?.title || "Политика конфиденциальности", html: event.target.value })} />
      </label>
      <label>{data.legal_offer?.title || "Публичная оферта"}
        <textarea className="tall" defaultValue={data.legal_offer?.html || ""} onBlur={(event) => save("legal_offer", { title: data.legal_offer?.title || "Публичная оферта", html: event.target.value })} />
      </label>
      {message && <p className="ok">{message}</p>}
    </section>
  );
}
