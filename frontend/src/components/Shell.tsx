import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { useState } from "react";

import { useAuth } from "../auth";
import { documentTitle, LanguageButton, useI18n } from "../i18n";

export function Shell() {
  const { settings } = useAuth();
  const { t, lang } = useI18n();
  const [menu, setMenu] = useState(false);
  const navigate = useNavigate();
  const items = [
    { to: "/", label: t.home, icon: HomeIcon, end: true },
    { to: "/catalog", label: t.catalog, icon: GridIcon, end: false },
    { to: "/library", label: t.library, icon: BookIcon, end: false },
    { to: "/profile", label: t.profile, icon: UserIcon, end: false },
  ];
  return (
    <div className="app-frame">
      <aside className="side-nav">
        <div className="wordmark" style={{ marginBottom: 22 }}>
          BAAV <span>CASEBOOK</span>
        </div>
        {items.map((item) => (
          <NavLink key={item.to} to={item.to} end={item.end} className={({ isActive }) => (isActive ? "active" : "")}>
            {item.label}
          </NavLink>
        ))}
        <NavLink to="/packages" className={({ isActive }) => (isActive ? "active" : "")}>
          {t.packages}
        </NavLink>
        <LanguageButton onDark />
      </aside>
      <div>
        <header className="topbar">
          <button className="icon-btn menu-btn" aria-label={t.menu} onClick={() => setMenu(true)}>
            <MenuIcon />
          </button>
          <div className="wordmark">BAAV <span>CASEBOOK</span></div>
          <LanguageButton onDark />
          <button className="icon-btn bell" aria-label={t.notifications} onClick={() => navigate("/profile/settings")}>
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
            <h2 style={{ marginTop: 0 }}>{t.menu}</h2>
            <div className="menu">
              <button className="row-btn" onClick={() => navigate("/packages")}>{t.packageCases}</button>
              <button className="row-btn" onClick={() => navigate("/profile/support")}>{t.support}</button>
              {(settings?.documents || []).map((doc) => (
                <button key={doc.code} className="row-btn" onClick={() => navigate(`/legal/${doc.code}`)}>
                  {documentTitle(doc.title, lang)}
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
