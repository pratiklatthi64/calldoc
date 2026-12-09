import { BrowserRouter, Link, Route, Routes } from "react-router-dom";
import { BookingPage } from "./pages/BookingPage";
import { DashboardPage } from "./pages/DashboardPage";
import { HomePage } from "./pages/HomePage";
import { VoiceCallPage } from "./pages/VoiceCallPage";

export function AppRoutes() {
  return (
    <>
      <header className="app-header">
        <Link className="app-brand" to="/">
          CallDoc
        </Link>
        <nav className="app-nav" aria-label="Primary navigation">
          <Link to="/">Home</Link>
          <Link to="/call">Live Voice Call</Link>
          <Link to="/book">Book Appointment</Link>
          <Link to="/dashboard">Dashboard</Link>
        </nav>
      </header>
      <main className="app-main">
        <Routes>
          <Route path="/" element={<HomePage />} />
          <Route path="/call" element={<VoiceCallPage />} />
          <Route path="/book" element={<BookingPage />} />
          <Route path="/dashboard" element={<DashboardPage />} />
        </Routes>
      </main>
    </>
  );
}

export function App() {
  return (
    <BrowserRouter>
      <AppRoutes />
    </BrowserRouter>
  );
}
