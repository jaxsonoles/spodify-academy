import type { CSSProperties } from "react";
import { Link, useNavigate } from "react-router-dom";
import { AlertCircle, ChevronRight, Plus, Sparkles } from "lucide-react";
import type { EpisodeSummary, Subject } from "../api/types";
import { useMakeQuiz } from "../hooks/jobs";
import { fmtDate, fmtDuration, pct, plural } from "../lib/format";
import { scoreColor } from "../lib/color";
import { Art, Grade, PlayButton } from "./ui";

export function QuizStatus({ ep, compact }: { ep: EpisodeSummary; compact?: boolean }) {
  const make = useMakeQuiz();
  if (ep.quiz_status === "generating" || (make.isPending && make.variables?.episodeId === ep.id))
    return (
      <span className="pill-badge green">
        <span className="spinner" style={{ width: 10, height: 10, borderWidth: 1.5 }} /> Generating
      </span>
    );
  if (ep.quiz_status === "ready")
    return (
      <span className="row" style={{ gap: 6 }}>
        <Grade grade={ep.grade} />
        {!compact && ep.last_score !== null && <span className="card-sub">{pct(ep.last_score)}</span>}
        {ep.grade === null && <span className="pill-badge blue">Quiz ready</span>}
      </span>
    );
  return (
    <button
      className="make-quiz"
      onClick={(e) => {
        e.preventDefault();
        e.stopPropagation();
        make.mutate({ episodeId: ep.id });
      }}
      aria-label={`Make a quiz for ${ep.title}`}
    >
      {ep.quiz_status === "failed" ? <AlertCircle size={13} color="var(--red)" /> : <Sparkles size={13} />}
      {ep.quiz_status === "failed" ? "Retry quiz" : "Make quiz"}
    </button>
  );
}

export function EpisodeCard({ ep }: { ep: EpisodeSummary }) {
  const navigate = useNavigate();
  return (
    <Link to={`/episodes/${ep.id}`} className="card">
      <div className="card-art">
        <Art src={ep.image_url} />
        {ep.listened === "in_progress" && <span className="status-corner pill-badge" style={{ background: "rgba(0,0,0,.7)" }}>In progress</span>}
        <PlayButton
          className="card-play"
          label={ep.quiz_status === "ready" ? "Open quiz" : "Open episode"}
          onClick={(e) => {
            e.preventDefault();
            navigate(`/episodes/${ep.id}`);
          }}
        />
      </div>
      <div>
        <div className="card-title clamp-2">{ep.title}</div>
        <div className="card-sub ellipsis">{ep.show_name}</div>
      </div>
      <div className="card-foot">
        <QuizStatus ep={ep} />
      </div>
    </Link>
  );
}

export function QuickItem({ ep }: { ep: EpisodeSummary }) {
  return (
    <Link to={`/episodes/${ep.id}`} className="quick">
      <Art src={ep.image_url} className="" />
      <div style={{ minWidth: 0, flex: 1 }}>
        <div className="q-title clamp-2">{ep.title}</div>
      </div>
      <Grade grade={ep.grade} />
    </Link>
  );
}

export function SubjectTile({ s }: { s: Subject }) {
  return (
    <Link to={`/subjects/${s.id}`} className="tile" style={{ "--tile": s.color } as CSSProperties}>
      <div className="t-name">{s.name}</div>
      {s.due_count > 0 && <span className="t-due">{s.due_count} due</span>}
      <div className="t-meta">
        {s.episode_count} ep{s.episode_count === 1 ? "" : "s"}
        {s.avg_score !== null && ` · ${pct(s.avg_score)}`}
      </div>
      <div className="t-grade">{s.grade ?? "–"}</div>
    </Link>
  );
}

export function EpisodeRow({ ep, index, showSubject }: { ep: EpisodeSummary; index?: number; showSubject?: boolean }) {
  return (
    <Link to={`/episodes/${ep.id}`} className="list-row">
      {index !== undefined && <span className="track-num">{index}</span>}
      <Art src={ep.image_url} className="thumb" />
      <div className="body">
        <div className="r-title ellipsis">{ep.title}</div>
        <div className="r-sub">
          {ep.listened === "played" && <span className="listened-dot" style={{ marginRight: 6 }} aria-label="Listened" />}
          <span className="ellipsis">
            {showSubject && ep.subject ? ep.subject.name : ep.show_name}
            {ep.release_date && ` · ${fmtDate(ep.release_date)}`}
            {ep.duration_s ? ` · ${fmtDuration(ep.duration_s)}` : ""}
          </span>
        </div>
      </div>
      <div className="right">
        {ep.quiz_status === "ready" && ep.last_score !== null ? (
          <>
            <span style={{ color: scoreColor(ep.last_score), fontWeight: 700 }} className="hide-xs">{pct(ep.last_score)}</span>
            <Grade grade={ep.grade} />
          </>
        ) : (
          <QuizStatus ep={ep} compact />
        )}
      </div>
    </Link>
  );
}

export function SubjectRow({ s, active }: { s: Subject; active?: boolean }) {
  return (
    <Link to={`/subjects/${s.id}`} className={`list-row ${active ? "active" : ""}`}>
      <div className="swatch-thumb" style={{ background: s.color }}>{s.name[0]}</div>
      <div className="body">
        <div className="r-title ellipsis">{s.name}</div>
        <div className="r-sub ellipsis">
          Subject · {plural(s.episode_count, "episode")}
          {s.retention !== null && ` · ${pct(s.retention)} retained`}
        </div>
      </div>
      <div className="right">
        {s.due_count > 0 && <span className="pill-badge green">{s.due_count} due</span>}
        {s.grade ? <Grade grade={s.grade} /> : <ChevronRight size={18} />}
      </div>
    </Link>
  );
}

export function AddTile() {
  return (
    <Link to="/search" className="card" aria-label="Add a podcast">
      <div className="art art-fallback" style={{ boxShadow: "none", background: "var(--bg-tinted)" }}>
        <Plus size={40} />
      </div>
      <div>
        <div className="card-title">Add a podcast</div>
        <div className="card-sub">YouTube link or search</div>
      </div>
    </Link>
  );
}
