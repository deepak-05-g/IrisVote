import { useEffect, useSyncExternalStore } from "react";

import LocalLink from "./components/LocalLink";
import { buttonClasses } from "./components/ui/button";
import DuplicateReview from "./pages/DuplicateReview";
import IrisEnrollment from "./pages/IrisEnrollment";
import Register from "./pages/Register";
import "./App.css";

const modules = [
  { label: "Registration", status: "Available now", href: "/register" },
  { label: "Iris enrollment", status: "Available now", href: "/iris-enrollment" },
  { label: "Officer dashboard", status: "Available now", href: "/duplicate-review" },
  { label: "Polling verification", status: "Coming soon", href: null },
];

function LandingPage() {
  return (
    <main className="app-shell">
      <nav className="topbar" aria-label="Primary navigation">
        <LocalLink className="brand" href="/">
          <span className="brand-mark" aria-hidden="true">IV</span>
          <span>IrisVote</span>
        </LocalLink>
        <div className="nav-links">
          {modules.map((module) => module.href ? (
            <LocalLink href={module.href} key={module.label}>{module.label}</LocalLink>
          ) : (
            <span className="nav-link-disabled" aria-disabled="true" key={module.label}>
              {module.label} · {module.status}
            </span>
          ))}
        </div>
      </nav>

      <section className="hero" aria-labelledby="hero-title">
        <div className="hero-copy">
          <p className="eyebrow">Biometric voter integrity platform</p>
          <h1 id="hero-title">A clearer view of voter identity.</h1>
          <p className="hero-description">
            IrisVote enrolls research iris images and identifies potential
            duplicate registrations for careful, human-led investigation.
            A biometric score never confirms fraud or blocks a registration.
          </p>
          <div className="hero-actions">
            <LocalLink href="/iris-enrollment" className={`hero-button ${buttonClasses}`}>Explore the workspace</LocalLink>
            <a className="text-link" href="#how-it-works">How it works <span aria-hidden="true">→</span></a>
          </div>
        </div>
        <div className="iris-card" aria-label="IrisVote platform status">
          <div className="iris-glow" aria-hidden="true" />
          <div className="iris-card-content">
            <span className="status-dot" />
            <span>Prototype workspace</span>
            <strong>Built for responsible verification</strong>
            <p>Biometric signals create investigation alerts, never automatic rejection.</p>
          </div>
        </div>
      </section>

      <section className="module-section" id="how-it-works" aria-labelledby="modules-title">
        <div>
          <p className="eyebrow">A modular foundation</p>
          <h2 id="modules-title">Everything in one considered workflow.</h2>
        </div>
        <div className="module-grid">
          {modules.map((module, index) => (
            <article className="module-card" key={module.label}>
              <span className="module-number">0{index + 1}</span>
              <h3>{module.label}</h3>
              <p>{module.label === "Iris enrollment" ? "Upload and preprocess consented or licensed research images." : module.label === "Officer dashboard" ? "Investigate persisted potential matches; decisions never reject or delete an application." : module.status === "Coming soon" ? "This module will be introduced in a later stage." : "Create synthetic application records for the prototype."}</p>
            </article>
          ))}
        </div>
      </section>

      <footer>
        <span>IrisVote</span>
        <span>Academic prototype · No official voter verification</span>
      </footer>
    </main>
  );
}

function subscribeToNavigation(onNavigate: () => void) {
  window.addEventListener("popstate", onNavigate);
  return () => window.removeEventListener("popstate", onNavigate);
}

function getPath() {
  return window.location.pathname.replace(/\/$/, "") || "/";
}

export default function App() {
  const path = useSyncExternalStore(subscribeToNavigation, getPath);
  useEffect(() => {
    const heading = document.querySelector<HTMLElement>("main h1");
    if (heading) {
      heading.tabIndex = -1;
      heading.focus({ preventScroll: true });
    }
  }, [path]);
  if (path === "/register") return <Register />;
  if (path === "/iris-enrollment") return <IrisEnrollment />;
  if (path === "/duplicate-review") return <DuplicateReview />;
  return <LandingPage />;
}
