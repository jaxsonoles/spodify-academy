import { useEffect, useMemo, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Flame, Link2, Music2, Settings2 } from "lucide-react";
import { api } from "../api/client";
import type { Home as HomeData } from "../api/types";
import { AddTile, EpisodeCard, QuickItem, SubjectTile } from "../components/cards";
import { Avatar, Empty, PlayButton, Ring, ShelfSkeleton, Skel } from "../components/ui";
import { useJobs } from "../hooks/jobs";
import { useStartReview } from "../hooks/play";
import { plural } from "../lib/format";
import { toast } from "../lib/toast";

type Filter = "all" | "toquiz" | "quizzed" | "subjects";
const FILTERS: { id: Filter; label: string }[] = [
  { id: "all", label: "All" },
  { id: "toquiz", label: "To quiz" },
  { id: "quizzed", label: "Quizzed" },
  { id: "subjects", label: "Subjects" },
];

/** `configured` false: the server has no Spotify app keys yet, so Connect would bounce. Point at Settings instead. */
export function SpotifyBanner({ configured = true }: { configured?: boolean }) {
  return (
    <div className="banner">
      <div className="e-icon" style={{ width: 44, height: 44, borderRadius: "50%", background: "var(--green)", color: "#000", display: "flex", alignItems: "center", justifyContent: "center", flexShrink: 0 }}>
        <Music2 size={22} />
      </div>
      <div style={{ flex: 1, minWidth: 0 }}>
        <div className="b-title">Connect your Spotify</div>
        <div className="b-sub">
          {configured
            ? "We'll pull in the podcasts you've listened to so you can quiz yourself in one tap."
            : "Add your Spotify app keys to the server, then quiz yourself on anything you've listened to."}
        </div>
      </div>
      {configured ? (
        <button className="btn btn-white" onClick={() => api.spotifyLogin()}>Connect</button>
      ) : (
        <Link to="/settings" className="btn btn-white">Set up</Link>
      )}
    </div>
  );
}

function DailyReviewCard({ data }: { data: HomeData }) {
  const start = useStartReview();
  const goalPct = Math.min(100, (data.done_today / Math.max(1, data.daily_goal)) * 100);
  const goalMet = data.done_today >= data.daily_goal;
  const mins = Math.max(1, Math.round(data.due_count * 0.4));
  return (
    <section className="review-card" aria-label="Daily review">
      <div className="rc-main">
        <div className="rc-kicker">Daily review</div>
        <div className="rc-title">{data.due_count > 0 ? `${data.due_count} due` : "All caught up"}</div>
        <div className="rc-sub">
          {data.due_count > 0 ? `About ${mins} min · mixed across your subjects` : "New cards unlock as you take quizzes."}
        </div>
      </div>
      <PlayButton size="lg" label="Start daily review" busy={start.isPending} disabled={data.due_count === 0} onClick={() => start.mutate({})} />
      <div className="rc-foot">
        <div className="rc-stat">
          <Flame size={20} color={data.studied_today ? "var(--amber)" : "var(--text-subdued)"} fill={data.studied_today ? "var(--amber)" : "none"} />
          <div>
            <div className="v">{plural(data.streak_days, "day")}</div>
            <div className="l">{data.studied_today ? "Streak extended today" : "Study today to keep it"}</div>
          </div>
        </div>
        <div className="rc-stat">
          <Ring value={goalPct} size={40} stroke={5}>
            {goalMet ? <Check size={18} strokeWidth={3.5} color="var(--green)" /> : <span style={{ fontSize: 10, fontWeight: 800 }}>{Math.round(goalPct)}%</span>}
          </Ring>
          <div>
            {/* Past the goal, "116 / 20" reads like an error: show the count and that the goal is done. */}
            <div className="v">{goalMet ? `${data.done_today} today` : `${data.done_today} / ${data.daily_goal}`}</div>
            <div className="l">{goalMet ? `Goal of ${data.daily_goal} hit` : "Daily goal"}</div>
          </div>
        </div>
      </div>
    </section>
  );
}

function HomeSkeleton() {
  return (
    <>
      <Skel h={180} style={{ borderRadius: 8, marginTop: 16 }} />
      <div className="quick-grid" style={{ marginTop: 24 }}>
        {Array.from({ length: 4 }).map((_, i) => <Skel key={i} h={56} />)}
      </div>
      <div className="section"><Skel className="text" w={160} h={20} style={{ marginBottom: 16 }} /><ShelfSkeleton /></div>
    </>
  );
}

export default function Home() {
  const [filter, setFilter] = useState<Filter>("all");
  const [params, setParams] = useSearchParams();
  const qc = useQueryClient();
  const { track } = useJobs();
  const { data, isLoading, error } = useQuery({ queryKey: ["home"], queryFn: api.home });
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings, staleTime: 60_000 });

  useEffect(() => {
    const s = params.get("spotify");
    if (!s) return;
    if (s === "connected") {
      toast.success("Spotify connected. Pulling in your listening history…");
      api.spotifySync().then(track, () => {});
      qc.invalidateQueries();
    } else toast.error("Couldn't connect Spotify. Try again from Settings.");
    params.delete("spotify");
    setParams(params, { replace: true });
  }, [params, setParams, qc, track]);

  const recent = useMemo(() => {
    const r = data?.recent ?? [];
    if (filter === "toquiz") return r.filter((e) => e.quiz_status !== "ready");
    if (filter === "quizzed") return r.filter((e) => e.quiz_status === "ready");
    return r;
  }, [data, filter]);

  const greeting = data?.greeting ?? "Welcome back";
  const empty = data && data.recent.length === 0 && data.subjects.length === 0;

  return (
    <div className="page top-pad home">
      <header className="home-head">
        <Link to="/profile" className="mobile-only" aria-label="Profile and settings">
          <Avatar name={settings.data?.spotify_user?.display_name} image={settings.data?.spotify_user?.image_url} />
        </Link>
        <div className="chips" role="tablist" aria-label="Filter">
          {FILTERS.map((f) => (
            <button key={f.id} role="tab" aria-selected={filter === f.id} className={`chip ${filter === f.id ? "active" : ""}`} onClick={() => setFilter(f.id)}>
              {f.label}
            </button>
          ))}
        </div>
      </header>
      <h1 className="greeting">{greeting}</h1>

      {error && <Empty icon={<Settings2 size={32} />} title="Can't load your home">{(error as Error).message}</Empty>}
      {isLoading && <HomeSkeleton />}

      {data && (
        <>
          {!data.spotify_connected && settings.data && <div style={{ marginTop: 16 }}><SpotifyBanner configured={settings.data.spotify_configured} /></div>}

          {filter !== "subjects" && <DailyReviewCard data={data} />}

          {empty && (
            <Empty
              icon={<Link2 size={32} />}
              title="Your first quiz is one link away"
              actions={
                <>
                  {!data.spotify_connected && settings.data?.spotify_configured !== false && <button className="btn btn-primary" onClick={() => api.spotifyLogin()}>Connect Spotify</button>}
                  <Link to="/search" className="btn btn-outline">Paste a YouTube link</Link>
                </>
              }
            >
              Connect Spotify to see the podcasts you've listened to, or paste a YouTube podcast link. Claude reads the transcript and writes you a quiz.
            </Empty>
          )}

          {filter === "all" && data.continue_learning.length > 0 && (
            <section className="section" style={{ marginTop: 24 }}>
              <div className="section-head"><h2>Continue learning</h2></div>
              <div className="quick-grid">
                {data.continue_learning.slice(0, 8).map((e) => <QuickItem key={e.id} ep={e} />)}
              </div>
            </section>
          )}

          {filter !== "subjects" && data.recent.length > 0 && (
            <section className="section">
              <div className="section-head">
                <div>
                  <h2>{data.spotify_connected ? "Recently played" : "Recently added"}</h2>
                  <div className="section-sub">{filter === "toquiz" ? "Not quizzed yet" : data.spotify_connected ? "From your Spotify listening history" : "Imported from YouTube and podcast search"}</div>
                </div>
                <Link to="/library?tab=episodes">Show all</Link>
              </div>
              {recent.length ? (
                <div className="shelf">
                  {recent.map((e) => <EpisodeCard key={e.id} ep={e} />)}
                  <AddTile />
                </div>
              ) : (
                <p className="muted">Nothing here. Everything you've played has a quiz.</p>
              )}
            </section>
          )}

          {(filter === "all" || filter === "subjects") && data.subjects.length > 0 && (
            <section className="section">
              <div className="section-head">
                <h2>Your subjects</h2>
                <Link to="/library">Show all</Link>
              </div>
              <div className={filter === "subjects" ? "tiles" : "shelf subject-shelf"}>
                {data.subjects.map((s) => <SubjectTile key={s.id} s={s} />)}
              </div>
            </section>
          )}
        </>
      )}
    </div>
  );
}
