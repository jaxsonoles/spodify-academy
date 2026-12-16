import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useMutation, useQuery } from "@tanstack/react-query";
import { ArrowLeft, Clipboard, FileText, Link2, Music2, Podcast, RefreshCw, Search as SearchIcon, Sparkles, X, MonitorPlay } from "lucide-react";
import { api } from "../api/client";
import type { FeedEpisode, PodcastHit } from "../api/types";
import { EpisodeRow, SubjectTile } from "../components/cards";
import { Art, Empty, ListSkeleton } from "../components/ui";
import { useJobs } from "../hooks/jobs";
import { fmtDate, fmtDuration } from "../lib/format";
import { toast } from "../lib/toast";

type Mode = "youtube" | "podcasts" | "spotify";
const MODES: { id: Mode; label: string; icon: JSX.Element }[] = [
  { id: "youtube", label: "YouTube", icon: <MonitorPlay size={16} /> },
  { id: "podcasts", label: "Podcasts", icon: <Podcast size={16} /> },
  { id: "spotify", label: "Spotify", icon: <Music2 size={16} /> },
];

const YT_RE = /^(https?:\/\/)?((www|m|music)\.)?(youtube\.com\/(watch\?.*v=|live\/|shorts\/|embed\/)|youtu\.be\/)[\w-]{11}/i;

function useDebounced<T>(v: T, ms = 400) {
  const [d, setD] = useState(v);
  useEffect(() => {
    const t = setTimeout(() => setD(v), ms);
    return () => clearTimeout(t);
  }, [v, ms]);
  return d;
}

function YouTubeMode() {
  const [url, setUrl] = useState("");
  const [touched, setTouched] = useState(false);
  const navigate = useNavigate();
  const { track } = useJobs();
  const valid = YT_RE.test(url.trim());
  const imp = useMutation({
    mutationFn: () => api.importYoutube(url.trim(), true),
    onSuccess: (r) => {
      if (r.job) track(r.job);
      toast.success("Got it. Making your quiz now.");
      navigate(`/episodes/${r.episode.id}`);
    },
  });
  const paste = async () => {
    try {
      const t = await navigator.clipboard.readText();
      setUrl(t.trim());
      setTouched(true);
    } catch {
      toast.error("Couldn't read the clipboard. Long-press the box and paste instead.");
    }
  };
  return (
    <div className="add-card">
      <div className="add-icon" style={{ background: "#ff0033" }}><MonitorPlay size={28} color="#fff" /></div>
      <h2>Paste a YouTube podcast link</h2>
      <p className="muted">Full episodes work best. We use the video's captions as the transcript, so it's quick.</p>
      <form
        className="yt-form"
        onSubmit={(e) => {
          e.preventDefault();
          setTouched(true);
          if (valid) imp.mutate();
        }}
      >
        <div className="search-box">
          <Link2 size={20} />
          <input
            className="input"
            inputMode="url"
            autoComplete="off"
            autoCapitalize="off"
            spellCheck={false}
            placeholder="Paste a YouTube link"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            onBlur={() => setTouched(true)}
            aria-label="YouTube link"
            aria-invalid={touched && !!url && !valid}
          />
          <span className="trail">
            {url ? (
              <button type="button" className="icon-btn" style={{ color: "#121212" }} onClick={() => setUrl("")} aria-label="Clear"><X size={18} /></button>
            ) : (
              <button type="button" className="btn btn-sm" style={{ color: "#121212" }} onClick={paste}><Clipboard size={16} /> Paste</button>
            )}
          </span>
        </div>
        {touched && url && !valid && <div className="error-text" style={{ marginTop: 8 }}>That doesn't look like a YouTube video link.</div>}
        <button className="btn btn-primary btn-block" style={{ marginTop: 16 }} disabled={!valid || imp.isPending}>
          {imp.isPending ? <span className="spinner" /> : <><Sparkles size={18} /> Make quiz</>}
        </button>
      </form>
    </div>
  );
}

function PodcastMode() {
  const [q, setQ] = useState("");
  const dq = useDebounced(q.trim());
  const [show, setShow] = useState<PodcastHit | null>(null);
  const navigate = useNavigate();
  const { track } = useJobs();
  const shows = useQuery({ queryKey: ["search", "podcasts", dq], queryFn: () => api.searchPodcasts(dq), enabled: dq.length >= 2 });
  const eps = useQuery({ queryKey: ["search", "episodes", show?.feed_url], queryFn: () => api.searchEpisodes(show!.feed_url), enabled: !!show });
  // Episodes already in the library open instead of importing again (matched by title; feed results carry no episode id).
  const library = useQuery({ queryKey: ["episodes", "all"], queryFn: () => api.episodes({ filter: "all" }), enabled: !!show });
  const owned = useMemo(() => new Map((library.data ?? []).map((e) => [e.title.trim().toLowerCase(), e.id])), [library.data]);
  const imp = useMutation({
    mutationFn: (e: FeedEpisode) => api.importRss(show!.feed_url, e.guid, true),
    onSuccess: (r) => {
      if (r.job) track(r.job);
      toast.success("Added. Making your quiz now.");
      navigate(`/episodes/${r.episode.id}`);
    },
  });

  if (show)
    return (
      <div>
        <button className="btn btn-ghost" style={{ paddingLeft: 0 }} onClick={() => setShow(null)}><ArrowLeft size={18} /> Back to results</button>
        <div className="show-head">
          <Art src={show.image_url} className="art" size={96} />
          <div style={{ minWidth: 0 }}>
            <div className="hero-kicker">Podcast</div>
            <h2 className="clamp-2">{show.title}</h2>
            <div className="muted small ellipsis">{show.publisher}</div>
          </div>
        </div>
        <div className="section-head" style={{ marginTop: 20 }}><h3>Pick an episode</h3></div>
        {eps.isLoading && <ListSkeleton />}
        <div className="list">
          {(eps.data ?? []).map((e) => (
            <div className="list-row" key={e.guid}>
              <Art src={e.image_url ?? show.image_url} className="thumb" />
              <div className="body">
                <div className="r-title clamp-2" style={{ whiteSpace: "normal" }}>{e.title}</div>
                <div className="r-sub">
                  <span className="ellipsis">{fmtDate(e.release_date)}{e.duration_s ? ` · ${fmtDuration(e.duration_s)}` : ""}</span>
                  {e.has_transcript && <span className="pill-badge green" style={{ marginLeft: 8 }}><FileText size={10} /> Transcript</span>}
                </div>
              </div>
              {owned.has(e.title.trim().toLowerCase()) ? (
                <Link to={`/episodes/${owned.get(e.title.trim().toLowerCase())}`} className="btn btn-tinted btn-sm">Open</Link>
              ) : (
                <button className="btn btn-white btn-sm" disabled={imp.isPending} onClick={() => imp.mutate(e)}>
                  {imp.isPending && imp.variables?.guid === e.guid ? <span className="spinner" /> : "Quiz it"}
                </button>
              )}
            </div>
          ))}
        </div>
      </div>
    );

  return (
    <div>
      <div className="search-box">
        <SearchIcon size={20} />
        <input className="input" type="search" placeholder="What do you want to learn from?" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search podcasts" autoFocus={window.matchMedia("(min-width: 960px)").matches} />
        {q && <button type="button" className="icon-btn trail search-clear" onClick={() => setQ("")} aria-label="Clear search"><X size={20} /></button>}
      </div>
      <div style={{ marginTop: 16 }}>
        {shows.isFetching && !shows.data && <ListSkeleton count={4} />}
        {shows.data?.length === 0 && <p className="muted">No podcasts found for “{dq}”.</p>}
        <div className="list">
          {(shows.data ?? []).map((s) => (
            <button key={s.itunes_id} className="list-row" onClick={() => setShow(s)} style={{ textAlign: "left", width: "100%" }}>
              <Art src={s.image_url} className="thumb" />
              <div className="body">
                <div className="r-title ellipsis">{s.title}</div>
                <div className="r-sub ellipsis">Podcast · {s.publisher}</div>
              </div>
            </button>
          ))}
        </div>
      </div>
    </div>
  );
}

function SpotifyMode() {
  const home = useQuery({ queryKey: ["home"], queryFn: api.home });
  const settings = useQuery({ queryKey: ["settings"], queryFn: api.settings, staleTime: 60_000 });
  const eps = useQuery({ queryKey: ["episodes", "unquizzed"], queryFn: () => api.episodes({ filter: "unquizzed" }) });
  const { track } = useJobs();
  const sync = useMutation({ mutationFn: api.spotifySync, onSuccess: (j) => { track(j); toast("Syncing your Spotify history…"); } });
  if (home.data && !home.data.spotify_connected)
    return (
      <Empty
        icon={<Music2 size={32} />}
        title="Connect Spotify"
        actions={
          settings.data?.spotify_configured === false
            ? <Link to="/settings" className="btn btn-primary">Set up in Settings</Link>
            : <button className="btn btn-primary" onClick={() => api.spotifyLogin()}>Connect Spotify</button>
        }
      >
        See every podcast episode you've listened to, and quiz yourself on any of them in one tap.
      </Empty>
    );
  const list = (eps.data ?? []).filter((e) => e.source === "spotify");
  return (
    <div>
      <div className="row" style={{ justifyContent: "space-between", marginBottom: 8 }}>
        <div>
          <h3>Listened, not quizzed</h3>
          <div className="muted small">From your Spotify listening history</div>
        </div>
        <button className="btn btn-tinted btn-sm" onClick={() => sync.mutate()} disabled={sync.isPending}>
          <RefreshCw size={16} className={sync.isPending ? "spin" : ""} /> Sync
        </button>
      </div>
      {eps.isLoading && <ListSkeleton />}
      {eps.data && list.length === 0 && <p className="muted" style={{ padding: "24px 0" }}>You've quizzed everything you've listened to. Nice.</p>}
      <div className="list">{list.map((e) => <EpisodeRow key={e.id} ep={e} />)}</div>
    </div>
  );
}

export default function Search() {
  const [params, setParams] = useSearchParams();
  const mode = (params.get("mode") as Mode) || "youtube";
  const subjects = useQuery({ queryKey: ["subjects"], queryFn: api.subjects });
  const setMode = (m: Mode) => setParams({ mode: m }, { replace: true });
  const body = useMemo(() => (mode === "podcasts" ? <PodcastMode /> : mode === "spotify" ? <SpotifyMode /> : <YouTubeMode />), [mode]);
  return (
    <div className="page top-pad">
      <h1>Add a podcast</h1>
      <div className="chips bleed" style={{ marginTop: 16, marginBottom: 20 }} role="tablist">
        {MODES.map((m) => (
          <button key={m.id} role="tab" aria-selected={mode === m.id} className={`chip ${mode === m.id ? "active" : ""}`} onClick={() => setMode(m.id)}>
            {m.icon} {m.label}
          </button>
        ))}
      </div>
      <div className="search-body">{body}</div>

      {(subjects.data?.length ?? 0) > 0 && (
        <section className="section">
          <div className="section-head"><h2>Browse your subjects</h2><Link to="/library">Library</Link></div>
          <div className="tiles">{subjects.data!.map((s) => <SubjectTile key={s.id} s={s} />)}</div>
        </section>
      )}
    </div>
  );
}
