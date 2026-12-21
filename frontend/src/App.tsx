import { useEffect, useState, useSyncExternalStore } from "react";
import {
  Activity, ArrowRight, ChartColumn, ClipboardList, FileSearch, History, LayoutDashboard,
  LogOut, Menu, PlayCircle, ScanEye, ScanLine, Settings, ShieldCheck, UserPlus, Users, X,
} from "lucide-react";
import LocalLink from "./components/LocalLink";
import { OfficerAccess } from "./components/OfficerAccess";
import { useOfficerSession } from "./lib/session";
import OfficerManagement from "./components/OfficerManagement";
import DuplicateReview from "./pages/DuplicateReview";
import IrisEnrollment from "./pages/IrisEnrollment";
import Register from "./pages/Register";
import { Pipeline } from "./pages/Pipeline";
import { Reports, Records, Audit } from "./pages/Reports";
import Demo from "./pages/Demo";
import "./App.css";

const routes = [
  ["/overview", "Overview", LayoutDashboard, "Workspace"],
  ["/register", "Registration", UserPlus, "Intake", "write"],
  ["/iris-enrollment", "Iris enrollment", ScanEye, "Intake", "write"],
  ["/pipeline", "Processing stages", ScanLine, "Intake", "write"],
  ["/records", "Records", ClipboardList, "Intake", "write"],
  ["/duplicate-review", "Investigations", FileSearch, "Review"],
  ["/analytics", "Analytics", ChartColumn, "Review"],
  ["/audit", "Audit history", History, "Review"],
  ["/officers", "Officers", Users, "System", "admin"],
  ["/settings", "System settings", Settings, "System"],
  ["/demo", "Guided demo", PlayCircle, "System"],
] as const;

function Brand() {
  return <LocalLink href="/" className="brand" aria-label="Back to IrisVote">
    <ScanEye size={31} strokeWidth={1.7} /> IrisVote
  </LocalLink>;
}

function LandingPage() {
  const { session } = useOfficerSession();
  return <main className="landing">
    <header><Brand /><nav aria-label="Primary navigation">
      <LocalLink href="/register">Registration</LocalLink>
      <LocalLink href="/iris-enrollment">Iris enrollment</LocalLink>
      <LocalLink href="/duplicate-review">Officer dashboard</LocalLink>
    </nav><LocalLink className="login-link" href="/overview">{session ? "Overview" : "Officer login"} <ArrowRight size={16}/></LocalLink></header>
    <section className="hero">
      <div><p className="eyebrow">Biometric research workspace</p>
        <h1>Review potential duplicate registrations.</h1>
        <p>Compare iris patterns across fictional records. Follow each processing step and see why a match needs human review.</p>
        <div className="form-actions"><LocalLink className="iv-button" href="/demo"><PlayCircle size={18}/> Launch Demo</LocalLink>
          <LocalLink href="/register">Start registration <ArrowRight size={16}/></LocalLink></div>
      </div>
      <div className="illustration" aria-hidden="true">
        <svg viewBox="-210 -210 420 420" fill="none">
          {[55,60,134,147,176].map(r => <circle key={r} r={r} stroke="#5bdfcd" strokeOpacity=".38" strokeDasharray={r > 135 ? "3 5" : "none"} />)}
          {Array.from({ length: 240 }, (_, i) => <path key={i} transform={`rotate(${1.5*i})`}
            d={`M0 ${64+6*Math.sin(i)} Q ${10*Math.cos(i)} 87 0 ${110+21*Math.cos(i*7)}`}
            stroke={i%4 ? "#46cab8" : "#c7fff6"} strokeWidth={i%3+0.5} opacity={.6+.35*Math.sin(i*6)} />)}
          <path d="M-160 -110v-50h50 M110 -160h50v50 M160 110v50h-50 M-110 160h-50v-50" stroke="#90f7e0" strokeWidth="3"/>
        </svg>
      </div>
    </section>
    <div className="intro-steps">
      <article><UserPlus/><h2>Create a record</h2><p>Start with a unique synthetic voter ID. No personal details are needed.</p></article>
      <article><ScanEye/><h2>Inspect the image</h2><p>See how the software finds boundaries, unwraps the iris and extracts features.</p></article>
      <article><ShieldCheck/><h2>Review the evidence</h2><p>Compare records and document a decision. Alerts never change registration status.</p></article>
    </div>
  </main>;
}

function Sidebar({ path }: { path: string }) {
  const { session, signOut } = useOfficerSession();
  const [open, setOpen] = useState(false);
  if (!session) return null;
  const role = session.officer.role;
  return <aside className="sidebar">
    <Brand />
    <button className="menu" aria-controls="sections" aria-expanded={open} aria-label="Toggle navigation" onClick={() => setOpen(!open)}>
      {open ? <X/> : <Menu/>}
    </button>
    <nav id="sections" className={open ? "open" : ""} aria-label="Workspace">
      {routes.filter(([, , , , gate]) => gate === "admin" ? role === "ADMIN" : gate !== "write" || role !== "VIEWER")
        .map(([href, label, Icon, group], index, items) => <div key={href}>
          {items[index-1]?.[3] !== group && <p>{group}</p>}
          <LocalLink href={href} aria-current={path === href ? "page" : undefined} onClick={() => setOpen(false)}><Icon size={18}/> {label}</LocalLink>
        </div>)}
    </nav>
    <div className="officer-session">
      <div><strong>{session.officer.full_name}</strong><small>{role}</small></div>
      <button aria-label="Sign out" title="Sign out" onClick={() => void signOut()}><LogOut size={19}/></button>
    </div>
  </aside>;
}

function Content({ path }: { path: string }) {
  if (path === "/register") return <Register/>;
  if (path === "/iris-enrollment") return <IrisEnrollment/>;
  if (path === "/duplicate-review") return <DuplicateReview/>;
  const route = routes.find(([href]) => path === href) ?? routes[0];
  return <main className="registration-shell">
    <header className="registration-heading"><p className="eyebrow">{route[3]}</p><h1>{route[1]}</h1></header>
    <OfficerAccess intake={route[4] === "write"}>{session => {
      switch (path) {
        case "/officers": return session.officer.role === "ADMIN"
          ? <OfficerManagement token={session.access_token} currentOfficer={session.officer} view={session.view} onUnauthorized={session.onUnauthorized}/>
          : <p role="alert">Officer management requires an administrator.</p>;
        case "/records": return <Records {...session}/>;
        case "/audit": return <Audit {...session}/>;
        case "/pipeline": return <Pipeline {...session}/>;
        case "/demo": return <Demo {...session}/>;
        default: return <Reports {...session} path={path}/>;
      }
    }}</OfficerAccess>
  </main>;
}

function subscribe(onNavigate: () => void) {
  window.addEventListener("popstate", onNavigate);
  return () => window.removeEventListener("popstate", onNavigate);
}

export default function App() {
  const path = useSyncExternalStore(subscribe, () => window.location.pathname.replace(/\/$/, "") || "/");
  const { session } = useOfficerSession();
  useEffect(() => {
    const heading = document.querySelector<HTMLElement>("main h1");
    if (heading) {
      heading.tabIndex = -1;
      heading.focus({ preventScroll: true });
      document.title = heading.textContent + " · IrisVote";
    }
  }, [path, session]);
  if (path === "/") return <LandingPage/>;
  if (!session) return <main className="login"><Brand/><section><p className="eyebrow"><Activity size={16}/> Local workspace</p>
    <h1>Officer access</h1><p>Use your assigned account. For the disposable demo, enter the temporary login shown in the launcher.</p>
    <OfficerAccess>{() => null}</OfficerAccess></section></main>;
  return <div className="workspace"><Sidebar key={"nav"+path} path={path}/><Content key={path} path={path}/></div>;
}
