import { Navigate, Route, Routes } from "react-router-dom";

import { useAuth } from "./auth";
import { Shell } from "./components/Shell";
import { CatalogPage } from "./pages/CatalogPage";
import { HomePage } from "./pages/HomePage";
import { LegalPage } from "./pages/LegalPage";
import { LibraryPage } from "./pages/LibraryPage";
import { LoginPage } from "./pages/LoginPage";
import { MaterialPage } from "./pages/MaterialPage";
import { PackagesPage } from "./pages/PackagesPage";
import { MockPayPage, PayReturnPage } from "./pages/PayPages";
import { ProfilePage } from "./pages/ProfilePage";

export function App() {
  const { ready, me } = useAuth();
  if (!ready) {
    return (
      <main className="screen">
        <div className="wordmark" style={{ color: "#502638" }}>BAAV CASEBOOK</div>
        <div className="skeleton" style={{ marginTop: 24 }} />
      </main>
    );
  }
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route element={me ? <Shell /> : <Navigate to="/login" replace />}>
        <Route index element={<HomePage />} />
        <Route path="catalog" element={<CatalogPage />} />
        <Route path="catalog/:slug" element={<CatalogPage />} />
        <Route path="material/:id" element={<MaterialPage />} />
        <Route path="library" element={<LibraryPage />} />
        <Route path="packages" element={<PackagesPage />} />
        <Route path="profile" element={<ProfilePage />} />
        <Route path="profile/:section" element={<ProfilePage />} />
        <Route path="legal/:code" element={<LegalPage />} />
        <Route path="pay/mock/:paymentId" element={<MockPayPage />} />
        <Route path="pay/return" element={<PayReturnPage />} />
      </Route>
      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
