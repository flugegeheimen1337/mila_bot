import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useState } from "react";

import { useAuth } from "../auth";

const items = [
  { to: "/", label: "Главная", icon: HomeIcon, end: true },
  { to: "/catalog", label: "Каталог", icon: GridIcon, end: false },
  { to: "/library", label: "Библиотека", icon: BookIcon, end: false },
  { to: "/profile", label: "Профиль", icon: UserIcon, end: false },
];

export function Shell() {
  const { settings } = useAuth();
  const [menu, setMenu] = useState(false);
  const navigate = useNavigate();
  return (
    <div className="app-frame">
      <aside className="side-nav">
        <div className="wordmark" style={{ color: "#502638", marginBottom: 18 }}>
          BAAV <span>CASEBOOK</span>
        </div>
        {items.map((item) => (
          <NavLink key={item.to} to={item.to} end={item.end} className={({ isActive }) => (isActive ? "active" : "")}>
            {item.label}
          </NavLink>
        ))}
        <NavLink to="/packages" className={({ isActive }) => (isActive ? "active" : "")}>
          Пакеты
        </NavLink>
      </aside>
      <div>
        <header className="topbar">
          <button className="icon-btn" aria-label="Меню" onClick={() => setMenu(true)}>
            <MenuIcon />
          </button>
          <div className="wordmark">{settings?.app_name || "BAAV CASEBOOK"}</div>
          <button className="icon-btn" aria-label="Уведомления" onClick={() => navigate("/profile/settings")}>
            <BellIcon />
          </button>
        </header>
        <Outlet />
      </div>
      <nav className="bottom-nav">
        {items.map((item) => (
          <NavLink key={item.to} to={item.to} end={item.end} className={({ isActive }) => (isActive ? "active" : "")}>
            <item.icon />
            {item.label}
          </NavLink>
        ))}
      </nav>
      {menu && (
        <div className="sheet" onClick={() => setMenu(false)}>
          <div className="panel" onClick={(event) => event.stopPropagation()}>
            <h2 style={{ marginTop: 0 }}>Меню</h2>
            <div className="menu">
              <button className="row-btn" onClick={() => navigate("/packages")}>Пакеты разборов</button>
              <button className="row-btn" onClick={() => navigate("/profile/support")}>Поддержка</button>
              {(settings?.documents || []).map((doc) => (
                <button key={doc.code} className="row-btn" onClick={() => navigate(`/legal/${doc.code}`)}>
                  {doc.title}
                </button>
              ))}
            </div>
          </div>
        </div>
      )}
    </div>
  );
}

function MenuIcon() {
  return <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"><path d="M4 7h16M4 12h16M4 17h16" /></svg>;
}
function BellIcon() {
  return <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"><path d="M6 9a6 6 0 1 1 12 0c0 7 3 7 3 7H3s3 0 3-7" /><path d="M10 18a2 2 0 0 0 4 0" /></svg>;
}
function HomeIcon() {
  return <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"><path d="M4 11 12 4l8 7v8H4z" /></svg>;
}
function GridIcon() {
  return <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"><rect x="4" y="4" width="7" height="7" rx="1.5" /><rect x="13" y="4" width="7" height="7" rx="1.5" /><rect x="4" y="13" width="7" height="7" rx="1.5" /><rect x="13" y="13" width="7" height="7" rx="1.5" /></svg>;
}
function BookIcon() {
  return <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"><path d="M5 5.5A2.5 2.5 0 0 1 7.5 3H20v16H7.5A2.5 2.5 0 0 0 5 21.5z" /><path d="M5 5.5A2.5 2.5 0 0 1 7.5 3" /></svg>;
}
function UserIcon() {
  return <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8"><circle cx="12" cy="8" r="3" /><path d="M5 19c1.5-3 3.8-4.5 7-4.5S17.5 16 19 19" /></svg>;
}
