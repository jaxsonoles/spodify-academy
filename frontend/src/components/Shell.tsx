import { createContext, useContext, useEffect, useRef, useState, type CSSProperties, type ReactNode } from "react";
import { Link, NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { AlertCircle, Check, ChevronLeft, ChevronRight, House, Info, Library, Plus, Repeat2, Search } from "lucide-react";
import { api, isMock } from "../api/client";
import type { Job } from "../api/types";
import { useJobs } from "../hooks/jobs";
import { headerTone } from "../lib/color";
import { plural } from "../lib/format";
import { dismiss, subscribe, type Toast } from "../lib/toast";
import { Art, Avatar, Grade } from "./ui";

/* ---------- Top bar state (title + color fade-in on scroll, desktop) ---------- */
interface Chrome { title: string; color: string }
const ChromeCtx = createContext<(c: Chrome | null) => void>(() => {});
export function useChrome(title: string | undefined, color: string | undefined) {
  const set = useContext(ChromeCtx);
  useEffect(() => {
    set(title ? { title, color: color ?? "#121212" } : null);
    return () => set(null);
  }, [title, color, set]);
}

export function MobileBack() {
  const navigate = useNavigate();
  return (
    <button className="mobile-back" onClick={() => (window.history.length > 1 ? navigate(-1) : navigate("/"))} aria-label="Back">
      <ChevronLeft size={26} />
    </button>
  );
}

function Topbar({ chrome, scrolled }: { chrome: Chrome | null; scrolled: boolean }) {
  const navigate = useNavigate();
  const { data: settings } = useQuery({ queryKey: ["settings"], queryFn: api.settings, staleTime: 60_000 });
  return (
    <div className={`topbar ${scrolled ? "solid" : ""}`} style={{ "--topbar-bg": chrome ? headerTone(chrome.color) : "#121212" } as CSSProperties}>
      <button className="circle-btn" onClick={() => navigate(-1)} aria-label="Go back"><ChevronLeft size={20} /></button>
      <button className="circle-btn" onClick={() => navigate(1)} aria-label="Go forward"><ChevronRight size={20} /></button>
      <span className="title ellipsis">{chrome?.title}</span>
      <span className="spacer" />
      {isMock() && <span className="pill-badge amber">Mock data</span>}
      <Link to="/profile" aria-label="Profile" style={{ padding: 4, borderRadius: "50%", background: "rgba(0,0,0,.6)", display: "inline-flex" }}>
        <Avatar name={settings?.spotify_user?.display_name} image={settings?.spotify_user?.image_url} />
      </Link>
    </div>
  );
}

/* ---------- Sidebar ---------- */
function Sidebar({ due }: { due: number }) {
  const [tab, setTab] = useState<"subjects" | "episodes">("subjects");
  const subjects = useQuery({ queryKey: ["subjects"], queryFn: api.subjects });
  const episodes = useQuery({ queryKey: ["episodes", "quizzed"], queryFn: () => api.episodes({ filter: "quizzed" }), enabled: tab === "episodes" });
  const loc = useLocation();
  return (
    <aside className="sidebar">
      <nav className="side-panel side-nav" aria-label="Main">
        <Link to="/" className="side-brand">
          <img src="/icons/icon.svg" alt="" /> Spodify Academy
        </Link>
        <NavLink to="/" end className="side-link"><House size={24} /> Home</NavLink>
        <NavLink to="/search" className="side-link"><Search size={24} /> Search &amp; add</NavLink>
        <NavLink to="/review" className="side-link">
          <Repeat2 size={24} /> Review {due > 0 && <span className="count">{due}</span>}
        </NavLink>
      </nav>
      <section className="side-panel side-library" aria-label="Your Library">
        <div className="side-library-head">
          <Link to="/library" className="row" style={{ gap: 12 }}><Library size={24} /> Your Library</Link>
          <span className="spacer" />
          <Link to="/search" className="icon-btn" style={{ width: 32, height: 32 }} aria-label="Add a podcast"><Plus size={18} /></Link>
        </div>
        <div className="side-library-chips">
          <button className={`chip ${tab === "subjects" ? "active" : ""}`} onClick={() => setTab("subjects")}>Subjects</button>
          <button className={`chip ${tab === "episodes" ? "active" : ""}`} onClick={() => setTab("episodes")}>Episodes</button>
        </div>
        <div className="side-library-list">
          {tab === "subjects" &&
            (subjects.data ?? []).map((s) => (
              <Link key={s.id} to={`/subjects/${s.id}`} className={`side-item ${loc.pathname === `/subjects/${s.id}` ? "active" : ""}`}>
                <div className="swatch-thumb" style={{ background: s.color, width: 48, height: 48, borderRadius: 4, display: "flex", alignItems: "center", justifyContent: "center", fontWeight: 800, fontSize: 18 }}>{s.name[0]}</div>
                <div style={{ minWidth: 0, flex: 1 }}>
                  <div className="ellipsis" style={{ fontWeight: 500, color: loc.pathname === `/subjects/${s.id}` ? "var(--green)" : undefined }}>{s.name}</div>
                  <div className="meta ellipsis">Subject · {plural(s.episode_count, "episode")}{s.due_count ? ` · ${s.due_count} due` : ""}</div>
                </div>
                <Grade grade={s.grade} />
              </Link>
            ))}
          {tab === "episodes" &&
            (episodes.data ?? []).map((e) => (
              <Link key={e.id} to={`/episodes/${e.id}`} className={`side-item ${loc.pathname === `/episodes/${e.id}` ? "active" : ""}`}>
                <Art src={e.image_url} className="" size={48} />
                <div style={{ minWidth: 0, flex: 1 }}>
                  <div className="ellipsis" style={{ fontWeight: 500 }}>{e.title}</div>
                  <div className="meta ellipsis">{e.show_name}</div>
                </div>
                <Grade grade={e.grade} />
              </Link>
            ))}
          {tab === "subjects" && subjects.data?.length === 0 && (
            <div className="panel tinted" style={{ margin: 8 }}>
              <div style={{ fontWeight: 700 }}>Make your first quiz</div>
              <p className="muted small" style={{ margin: "6px 0 12px" }}>Subjects appear here as Claude files your episodes.</p>
              <Link to="/search" className="btn btn-white btn-sm">Add a podcast</Link>
            </div>
          )}
        </div>
      </section>
    </aside>
  );
}

/* ---------- Mobile tab bar ---------- */
function TabBar({ due }: { due: number }) {
  return (
    <nav className="tabbar" aria-label="Main">
      <NavLink to="/" end><House size={24} /> Home</NavLink>
      <NavLink to="/search"><Search size={24} /> Search</NavLink>
      <NavLink to="/review">
        <span className="tab-icon"><Repeat2 size={24} />{due > 0 && <span className="tab-badge">{due > 99 ? "99+" : due}</span>}</span>
        Review
      </NavLink>
      <NavLink to="/library"><Library size={24} /> Library</NavLink>
    </nav>
  );
}

/* ---------- Now generating (mini player) ---------- */
const STAGE_LABEL: Record<string, string> = {
  // Backend stages (pipeline.py): quiz → queued, transcript, reading, writing, saving, done; sync → queued, fetching, saving, done.
  queued: "Queued", transcript: "Getting transcript", reading: "Reading", writing: "Writing questions", saving: "Saving", fetching: "Syncing Spotify", done: "Done",
};

function NowBar({ jobs }: { jobs: Job[] }) {
  const job = [...jobs].sort((a, b) => b.progress - a.progress)[0];
  const ep = useQuery({ queryKey: ["episode", job?.episode_id], queryFn: () => api.episode(job!.episode_id!), enabled: !!job?.episode_id, staleTime: 60_000 });
  const navigate = useNavigate();
  if (!job) return null;
  const title = job.kind === "sync" ? "Syncing your Spotify history" : ep.data?.title ?? "Making your quiz";
  const bg = headerTone(ep.data?.subject?.color ?? "#3a2b52");
  return (
    <div
      className="nowbar"
      role="button"
      tabIndex={0}
      style={{ "--nowbar-bg": bg } as CSSProperties}
      onClick={() => job.episode_id && navigate(`/episodes/${job.episode_id}`)}
      onKeyDown={(e) => e.key === "Enter" && job.episode_id && navigate(`/episodes/${job.episode_id}`)}
      aria-label={`Now generating: ${title}, ${job.progress}%`}
    >
      <Art src={ep.data?.image_url} className="" />
      <div style={{ minWidth: 0, flex: 1 }}>
        <div className="title ellipsis">{title}</div>
        <div className="sub ellipsis">
          {STAGE_LABEL[job.stage] ?? job.stage} · {job.message}
          {jobs.length > 1 && ` · +${jobs.length - 1} more`}
        </div>
      </div>
      <div className="eq" aria-hidden><span /><span /><span /></div>
      <span style={{ fontWeight: 700, fontSize: 13, fontVariantNumeric: "tabular-nums", marginRight: 4 }}>{job.progress}%</span>
      <div className="progress"><div style={{ width: `${job.progress}%` }} /></div>
    </div>
  );
}

/* ---------- Toasts ---------- */
export function Toasts() {
  const [items, setItems] = useState<Toast[]>([]);
  useEffect(() => subscribe(setItems), []);
  return (
    <div className="toasts" role="status" aria-live="polite">
      {items.map((t) => (
        <div key={t.id} className={`toast ${t.kind}`}>
          {t.kind === "error" ? <AlertCircle size={18} /> : t.kind === "success" ? <Check size={18} /> : <Info size={18} />}
          <span>{t.message}</span>
          {t.action && (
            <button className="t-action" onClick={() => { t.action!.onClick(); dismiss(t.id); }}>
              {t.action.label}
            </button>
          )}
        </div>
      ))}
    </div>
  );
}

/* ---------- Shell ---------- */
export function Shell({ children }: { children?: ReactNode }) {
  const { jobs } = useJobs();
  const loc = useLocation();
  const mainRef = useRef<HTMLElement>(null);
  const [chrome, setChrome] = useState<Chrome | null>(null);
  const [scrolled, setScrolled] = useState(false);
  const home = useQuery({ queryKey: ["review", "summary"], queryFn: api.reviewSummary, staleTime: 30_000 });
  const due = home.data?.due_count ?? 0;

  useEffect(() => {
    mainRef.current?.scrollTo(0, 0);
    window.scrollTo(0, 0);
    setScrolled(false);
  }, [loc.pathname]);

  // The episode page shows its own progress card, so hide that job from the mini bar there.
  const visibleJobs = jobs.filter((j) => j.kind !== "import" && loc.pathname !== `/episodes/${j.episode_id}`);
  return (
    <ChromeCtx.Provider value={setChrome}>
      <div className={`app ${visibleJobs.length ? "has-job" : ""}`}>
        <div className="statusbar-scrim" aria-hidden />
        <Sidebar due={due} />
        <main className="main" ref={mainRef} onScroll={(e) => setScrolled((e.target as HTMLElement).scrollTop > 180)}>
          <Topbar chrome={chrome} scrolled={scrolled} />
          {children ?? <Outlet />}
        </main>
        <NowBar jobs={visibleJobs} />
        <TabBar due={due} />
      </div>
    </ChromeCtx.Provider>
  );
}
