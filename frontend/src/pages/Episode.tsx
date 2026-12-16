import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  BookOpen, Brain, Check, ChevronDown, ExternalLink, FileText, Lock, MoreHorizontal, Plus, RefreshCw, RotateCcw, Search, Sparkles, Tag, Trash2, X,
} from "lucide-react";
import { api } from "../api/client";
import type { EpisodeDetail, Guide, Job } from "../api/types";
import { MobileBack, useChrome } from "../components/Shell";
import { Art, Confirm, Empty, Grade, HeaderSkeleton, ListSkeleton, Modal, PlayButton } from "../components/ui";
import { useDominantColor } from "../hooks/useDominantColor";
import { useMakeQuiz } from "../hooks/jobs";
import { useStartQuiz } from "../hooks/play";
import { scoreColor } from "../lib/color";
import { fmtDate, fmtDuration, fmtRelative, fmtTimestamp, letterGrade, pct, plural } from "../lib/format";
import { toast } from "../lib/toast";

/* ---------- Generation progress ---------- */
const STAGES = [
  { id: "transcript", label: "Get transcript", help: "Checking the RSS feed, then YouTube captions, then speech-to-text as a last resort." },
  { id: "reading", label: "Read the episode", help: "Claude reads the entire transcript, skipping sponsor reads." },
  { id: "writing", label: "Write questions", help: "Big ideas, details and deep-dive questions, each with an explanation and a quote." },
  { id: "saving", label: "Save quiz", help: "Filing it under a subject and scheduling your reviews." },
];
const TIPS = [
  "Testing yourself beats re-reading. Retrieval is what makes memories stick.",
  "Questions you get wrong with high confidence are the ones you'll remember best after feedback.",
  "Spacing reviews out over days beats cramming them into one session.",
  "Mixing subjects in one review session (interleaving) feels harder, and works better.",
  "Try the 2-minute recall first: write down what you remember before the quiz.",
];

function JobProgress({ jobId, onDone }: { jobId: number; onDone: (j: Job) => void }) {
  const fired = useRef(false);
  const { data: job } = useQuery({
    queryKey: ["job", jobId],
    queryFn: () => api.job(jobId),
    refetchInterval: (q) => (q.state.data && (q.state.data.status === "done" || q.state.data.status === "failed") ? false : 2000),
  });
  const [tip, setTip] = useState(0);
  useEffect(() => {
    const t = setInterval(() => setTip((i) => (i + 1) % TIPS.length), 7000);
    return () => clearInterval(t);
  }, []);
  useEffect(() => {
    if (job && (job.status === "done" || job.status === "failed") && !fired.current) {
      fired.current = true;
      onDone(job);
    }
  }, [job, onDone]);
  const idx = !job ? 0 : job.stage === "done" || job.status === "done" ? STAGES.length : Math.max(0, STAGES.findIndex((s) => s.id === job.stage));
  const elapsed = job ? Math.max(0, (Date.now() - new Date(job.created_at).getTime()) / 1000) : 0;
  return (
    <section className="gen-card" aria-live="polite">
      <div className="row" style={{ justifyContent: "space-between", alignItems: "flex-start" }}>
        <div>
          <div className="gen-kicker"><span className="eq-inline"><span /><span /><span /></span> Now generating</div>
          <div className="gen-title">{job?.status === "queued" ? "Waiting in line…" : STAGES[idx]?.label ?? "Quiz ready"}</div>
          <div className="gen-msg">{job?.message || "Starting up"}</div>
        </div>
        <div className="gen-pct">{job?.progress ?? 0}%</div>
      </div>
      <div className="bar lg" style={{ marginTop: 14 }}>
        <div style={{ width: `${job?.progress ?? 2}%` }} />
      </div>
      <ol className="gen-steps">
        {STAGES.map((s, i) => (
          <li key={s.id} className={i < idx ? "done" : i === idx ? "now" : ""}>
            <span className="gs-dot">{i < idx ? <Check size={12} strokeWidth={3} /> : i + 1}</span>
            <div>
              <div className="gs-label">{s.label}</div>
              {i === idx && <div className="gs-help">{s.help}</div>}
            </div>
          </li>
        ))}
      </ol>
      <div className="gen-foot">
        <div className="gen-tip" key={tip}><Brain size={16} /> {TIPS[tip]}</div>
        <div className="muted small">
          Long episodes take 2–6 minutes{elapsed > 20 ? ` · ${Math.floor(elapsed / 60)}:${String(Math.floor(elapsed % 60)).padStart(2, "0")} so far` : ""}. Feel free to leave; it keeps going and we'll tell you when it's ready.
        </div>
      </div>
    </section>
  );
}

/* ---------- Study guide ---------- */
type GuideTab = "summary" | "ideas" | "glossary" | "takeaways";
function StudyGuide({ guide, topics }: { guide: Guide; topics: string[] }) {
  const [tab, setTab] = useState<GuideTab>("summary");
  const tabs: { id: GuideTab; label: string; n?: number }[] = [
    { id: "summary", label: "Summary" },
    { id: "ideas", label: "Key ideas", n: guide.key_ideas.length },
    { id: "glossary", label: "Glossary", n: guide.glossary.length },
    { id: "takeaways", label: "Takeaways", n: guide.takeaways.length },
  ];
  return (
    <section className="section">
      <div className="section-head"><h2>Study guide</h2></div>
      <div className="tabs chips bleed" role="tablist">
        {tabs.map((t) => (
          <button key={t.id} role="tab" aria-selected={tab === t.id} className={`chip ${tab === t.id ? "active" : ""}`} onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        ))}
      </div>
      <div className="guide-body" key={tab}>
        {tab === "summary" && (
          <>
            <p className="guide-summary">{guide.summary}</p>
            {topics.length > 0 && (
              <div className="row" style={{ flexWrap: "wrap", marginTop: 16 }}>
                {topics.map((t) => <span key={t} className="pill-badge">#{t}</span>)}
              </div>
            )}
          </>
        )}
        {tab === "ideas" && (
          <ol className="ideas">
            {guide.key_ideas.map((k, i) => (
              <li key={i}>
                <span className="idea-n">{i + 1}</span>
                <div><div className="idea-t">{k.title}</div><div className="muted">{k.detail}</div></div>
              </li>
            ))}
          </ol>
        )}
        {tab === "glossary" && (
          <dl className="glossary">
            {guide.glossary.map((g) => (
              <div key={g.term}><dt>{g.term}</dt><dd>{g.definition}</dd></div>
            ))}
          </dl>
        )}
        {tab === "takeaways" && (
          <ul className="takeaways">
            {guide.takeaways.map((t, i) => <li key={i}><Check size={18} color="var(--green)" /> <span>{t}</span></li>)}
          </ul>
        )}
      </div>
    </section>
  );
}

/* Testing before re-reading: the guide stays locked until the first finished attempt (or "Show anyway"). */
const guideKey = (id: number) => `academy:guide-open:${id}`;
const recallKey = (id: number) => `academy:recall-offered:${id}`;
const flag = {
  get: (k: string) => { try { return localStorage.getItem(k) === "1"; } catch { return false; } },
  set: (k: string) => { try { localStorage.setItem(k, "1"); } catch { /* private mode */ } },
};

function GuideLocked({ onShow }: { onShow: () => void }) {
  return (
    <section className="section">
      <div className="section-head"><h2>Study guide</h2></div>
      <div className="guide-locked">
        <div className="gl-icon"><Lock size={22} /></div>
        <div style={{ minWidth: 0 }}>
          <div className="gl-title">Quiz yourself first</div>
          <p className="muted small">Testing before re-reading makes it stick. The summary, key ideas, glossary and takeaways unlock after your first quiz.</p>
          <button className="gl-show" onClick={onShow}>Show anyway</button>
        </div>
      </div>
    </section>
  );
}

/* ---------- Transcript ---------- */
function TranscriptViewer({ episodeId, words }: { episodeId: number; words: number }) {
  const [open, setOpen] = useState(false);
  const [q, setQ] = useState("");
  const { data, isLoading } = useQuery({ queryKey: ["transcript", episodeId], queryFn: () => api.transcript(episodeId), enabled: open, staleTime: Infinity });
  const segs = useMemo(() => {
    const all = data?.segments ?? [];
    const needle = q.trim().toLowerCase();
    return needle ? all.filter((s) => s.text.toLowerCase().includes(needle)) : all;
  }, [data, q]);
  const hl = (text: string) => {
    const needle = q.trim();
    if (!needle) return text;
    const parts = text.split(new RegExp(`(${needle.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")})`, "ig"));
    return parts.map((p, i) => (p.toLowerCase() === needle.toLowerCase() ? <mark key={i}>{p}</mark> : p));
  };
  return (
    <section className="section">
      <button className="collapse-head" onClick={() => setOpen((o) => !o)} aria-expanded={open}>
        <FileText size={20} />
        <div style={{ flex: 1, textAlign: "left" }}>
          <div style={{ fontWeight: 700, fontSize: 16 }}>Transcript</div>
          <div className="muted small">{words.toLocaleString()} words{data ? ` · from ${data.source}` : ""}</div>
        </div>
        <ChevronDown size={20} style={{ transform: open ? "rotate(180deg)" : undefined, transition: "transform .2s" }} />
      </button>
      {open && (
        <div className="transcript">
          <div className="search-box dark" style={{ margin: "12px 0" }}>
            <Search size={18} />
            <input className="input" placeholder="Search the transcript" value={q} onChange={(e) => setQ(e.target.value)} aria-label="Search transcript" />
          </div>
          {isLoading && <ListSkeleton count={3} />}
          {q && <div className="muted small" style={{ marginBottom: 8 }}>{plural(segs.length, "match", "matches")}</div>}
          <div className="ts-list">
            {segs.map((s, i) => (
              <div className="ts-seg" key={i}>
                <span className="ts-time">{fmtTimestamp(s.start)}</span>
                <span>{hl(s.text)}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}

/* ---------- Subject picker ---------- */
function SubjectSheet({ ep, open, onClose }: { ep: EpisodeDetail; open: boolean; onClose: () => void }) {
  const qc = useQueryClient();
  const subjects = useQuery({ queryKey: ["subjects"], queryFn: api.subjects, enabled: open });
  const [name, setName] = useState("");
  const patch = useMutation({
    mutationFn: (b: { subject_id?: number; subject_name?: string }) => api.patchEpisode(ep.id, b),
    onSuccess: (d) => {
      qc.setQueryData(["episode", ep.id], d);
      qc.invalidateQueries({ predicate: (q) => q.queryKey[0] !== "episode" && q.queryKey[0] !== "jobs" });
      toast.success(`Moved to ${d.subject?.name}`);
      setName("");
      onClose();
    },
  });
  return (
    <Modal open={open} onClose={onClose} title="Change subject" sub="Every episode lives in one subject. Grades roll up per subject.">
      <div className="list" style={{ maxHeight: "40dvh", overflowY: "auto" }}>
        {(subjects.data ?? []).map((s) => (
          <button key={s.id} className="menu-item" onClick={() => patch.mutate({ subject_id: s.id })} disabled={patch.isPending}>
            <span style={{ width: 28, height: 28, borderRadius: 4, background: s.color, flexShrink: 0 }} />
            <span className="ellipsis" style={{ flex: 1 }}>{s.name}</span>
            {ep.subject?.id === s.id && <Check size={20} color="var(--green)" />}
          </button>
        ))}
      </div>
      <form
        className="row"
        style={{ marginTop: 16 }}
        onSubmit={(e) => {
          e.preventDefault();
          if (name.trim()) patch.mutate({ subject_name: name.trim() });
        }}
      >
        <input className="input" placeholder="New subject name" value={name} onChange={(e) => setName(e.target.value)} aria-label="New subject name" />
        <button className="btn btn-primary" disabled={!name.trim() || patch.isPending}><Plus size={18} /> Create</button>
      </form>
    </Modal>
  );
}

/* ---------- Recall first ---------- */
function RecallFirst({ ep, onClose, onStart, offered }: { ep: EpisodeDetail; onClose: () => void; onStart: () => void; offered?: boolean }) {
  const [step, setStep] = useState<"write" | "check">("write");
  const [text, setText] = useState("");
  const [left, setLeft] = useState(120);
  const [ticked, setTicked] = useState<Set<number>>(new Set());
  const ideas = ep.guide?.key_ideas ?? [];
  useEffect(() => {
    if (step !== "write") return;
    const t = setInterval(() => setLeft((s) => Math.max(0, s - 1)), 1000);
    return () => clearInterval(t);
  }, [step]);
  useEffect(() => {
    document.body.style.overflow = "hidden";
    return () => void (document.body.style.overflow = "");
  }, []);
  return (
    <div className="recall" role="dialog" aria-modal="true" aria-label="Recall first">
      <div className="recall-top">
        <button className="icon-btn" onClick={onClose} aria-label="Close"><X size={24} /></button>
        <div className="recall-heading">Recall first</div>
        {step === "write" ? <div className={`recall-timer ${left === 0 ? "up" : ""}`}>{fmtTimestamp(left)}</div> : <div style={{ width: 44 }} />}
      </div>
      <div className="recall-body">
        {step === "write" ? (
          <>
            {offered && <div className="recall-kicker">Before your first quiz · optional</div>}
            <h2>Write everything you remember</h2>
            <p className="muted">From <b style={{ color: "var(--text)" }}>{ep.title}</b>. No peeking, messy is fine. Pulling it out of memory first makes the quiz stick better.</p>
            <textarea className="textarea" autoFocus value={text} onChange={(e) => setText(e.target.value)} placeholder="The main argument was… there was a study about… the guest said…" style={{ minHeight: "38dvh", marginTop: 16 }} />
            <div className="muted small" style={{ marginTop: 8 }}>{text.trim() ? text.trim().split(/\s+/).length : 0} words · stays on this device</div>
          </>
        ) : (
          <>
            <h2>What did you get?</h2>
            <p className="muted">Tick the key ideas you wrote down (or clearly remembered).</p>
            <div className="recall-check">
              {ideas.map((k, i) => {
                const on = ticked.has(i);
                return (
                  <button key={i} className={`recall-item ${on ? "on" : ""}`} onClick={() => setTicked((s) => { const n = new Set(s); if (n.has(i)) n.delete(i); else n.add(i); return n; })} aria-pressed={on}>
                    <span className="ri-box">{on && <Check size={16} strokeWidth={3} />}</span>
                    <span><b>{k.title}</b><span className="muted" style={{ display: "block", fontSize: 13 }}>{k.detail}</span></span>
                  </button>
                );
              })}
            </div>
            <div className="recall-score">You recalled <b>{ticked.size}</b> of {ideas.length} key ideas</div>
          </>
        )}
      </div>
      <div className="recall-foot">
        {step === "write" ? (
          <>
            <button className="btn btn-primary btn-block" onClick={() => setStep("check")}>{left === 0 ? "Time's up · check it" : "I'm done · check it"}</button>
            {offered && <button className="btn btn-ghost btn-block recall-skip" onClick={onStart}>Skip, start the quiz</button>}
          </>
        ) : (
          <button className="btn btn-primary btn-block" onClick={onStart}>Start the quiz</button>
        )}
      </div>
    </div>
  );
}

/* ---------- Page ---------- */
export default function Episode() {
  const id = Number(useParams().id);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const { data: ep, isLoading, error } = useQuery({ queryKey: ["episode", id], queryFn: () => api.episode(id) });
  const color = useDominantColor(ep?.image_url, ep?.subject?.color ?? "#535353");
  useChrome(ep?.title, color);
  const make = useMakeQuiz();
  const start = useStartQuiz();
  const [menu, setMenu] = useState(false);
  const [subjOpen, setSubjOpen] = useState(false);
  const [recall, setRecall] = useState<false | "offered" | "manual">(false);
  const [, rerender] = useState(0);
  const [confirmDel, setConfirmDel] = useState(false);
  const del = useMutation({
    mutationFn: () => api.deleteEpisode(id),
    onSuccess: () => {
      qc.invalidateQueries();
      toast("Episode removed");
      navigate("/library?tab=episodes", { replace: true });
    },
  });

  if (error) return <div className="page top-pad"><MobileBack /><Empty icon={<X size={32} />} title="Episode not found">{(error as Error).message}</Empty></div>;
  if (isLoading || !ep) return <div className="detail"><MobileBack /><HeaderSkeleton /><div className="page"><ListSkeleton /></div></div>;

  const quiz = [...ep.quizzes].filter((q) => q.status === "ready").sort((a, b) => b.created_at.localeCompare(a.created_at))[0];
  const generating = ep.quiz_status === "generating" || !!ep.active_job_id;
  const startQuiz = () => quiz && start.mutate({ quizId: quiz.id, episode: ep });
  // Recall first is offered once, before the first attempt; after that it's in the ⋯ menu.
  const offerRecall = !!quiz && !ep.attempts.length && !!ep.guide?.key_ideas.length && !flag.get(recallKey(ep.id));
  const showGuide = ep.attempts.length > 0 || flag.get(guideKey(ep.id));
  const label = generating ? "Generating quiz…" : !quiz ? (ep.quiz_status === "failed" ? "Try again" : "Generate quiz") : ep.attempts.length ? "Retake" : "Start quiz";
  const sublabel = generating ? "This takes a few minutes" : !quiz ? "Claude reads the transcript and writes questions" : offerRecall ? `${plural(quiz.question_count, "question")} · recall first` : `${plural(quiz.question_count, "question")}${ep.card_stats.due ? ` · ${ep.card_stats.due} due` : ""}`;
  const onPrimary = () => {
    if (!quiz) return make.mutate({ episodeId: ep.id });
    if (offerRecall) {
      flag.set(recallKey(ep.id));
      return setRecall("offered");
    }
    startQuiz();
  };
  const sourceName = ep.source === "youtube" ? "YouTube" : ep.source === "spotify" ? "Spotify" : "the web";

  return (
    <div className="detail">
      <MobileBack />
      <div className="hero" style={{ "--hero": color } as CSSProperties}>
        <div className="hero-inner">
          <Art src={ep.image_url} className="art hero-art" alt={`${ep.show_name} artwork`} />
          <div className="hero-text">
            <div className="hero-kicker">{ep.source === "youtube" ? "YouTube episode" : "Podcast episode"}</div>
            <h1 className="hero-title">{ep.title}</h1>
            <div className="hero-show">{ep.show_name}</div>
            <div className="hero-meta">
              {ep.release_date && <span>{fmtDate(ep.release_date)}</span>}
              {ep.duration_s && <span className="dot-sep">{fmtDuration(ep.duration_s)}</span>}
              {ep.listened !== "unknown" && (
                <span className="dot-sep row" style={{ display: "inline-flex", gap: 4 }}>
                  <span className="listened-dot" /> {ep.listened === "played" ? "Listened" : "In progress"}
                </span>
              )}
            </div>
            <div>
              <button className="subject-chip" onClick={() => setSubjOpen(true)} aria-label="Change subject">
                {ep.subject ? <span className="swatch" style={{ background: ep.subject.color }} /> : <Tag size={14} />}
                {ep.subject?.name ?? "No subject yet"}
                <ChevronDown size={14} />
              </button>
            </div>
          </div>
        </div>
        <div className="action-bar">
          <div className="ab-left">
            {ep.url && (
              <a className="icon-btn" href={ep.url} target="_blank" rel="noreferrer" aria-label={`Open in ${sourceName}`} title={`Open in ${sourceName}`}><ExternalLink size={22} /></a>
            )}
            <button className="icon-btn" onClick={() => setMenu(true)} aria-label="More options"><MoreHorizontal size={26} /></button>
          </div>
          <div className="ab-right">
            <div className="ab-label">
              <div className="ab-l1">{label}</div>
              <div className="ab-l2">{sublabel}</div>
            </div>
            <PlayButton
              size="lg"
              label={label}
              busy={make.isPending || start.isPending || generating}
              onClick={onPrimary}
              icon={!quiz ? <Sparkles size={26} /> : ep.attempts.length ? <RotateCcw size={26} strokeWidth={2.5} /> : undefined}
            />
          </div>
        </div>
      </div>

      <div className="page">
        {generating && ep.active_job_id && (
          <JobProgress
            jobId={ep.active_job_id}
            onDone={() => {
              qc.invalidateQueries({ queryKey: ["episode", id] });
              qc.invalidateQueries({ queryKey: ["home"] });
            }}
          />
        )}

        {ep.quiz_status === "failed" && !generating && (
          <div className="panel" style={{ borderLeft: "3px solid var(--red)", marginTop: 8 }}>
            <div style={{ fontWeight: 700 }}>The last attempt to make a quiz failed</div>
            <p className="muted small" style={{ marginTop: 4 }}>Usually that means no transcript could be found. Try again, or add the same episode by YouTube link.</p>
          </div>
        )}

        {ep.attempts.length > 0 && (
          <section className="section">
            <div className="section-head">
              <h2>Your attempts</h2>
              <span className="muted small">Best {pct(ep.best_score)} · retention {pct(ep.card_stats.retention)}</span>
            </div>
            <div className="list">
              {ep.attempts.slice(0, 6).map((a) => (
                <Link key={a.id} to={`/results/${a.id}`} className="list-row attempt-row">
                  <div className="attempt-score" style={{ color: scoreColor(a.score_pct) }}>{Math.round(a.score_pct)}%</div>
                  <div className="body">
                    <div className="bar"><div style={{ width: `${a.score_pct}%`, background: scoreColor(a.score_pct) }} /></div>
                    <div className="r-sub" style={{ marginTop: 6 }}>{a.correct} / {a.total} correct · {fmtRelative(a.finished_at)}</div>
                  </div>
                  <Grade grade={letterGrade(a.score_pct)} />
                </Link>
              ))}
            </div>
          </section>
        )}

        {ep.guide ? (
          showGuide ? (
            <StudyGuide guide={ep.guide} topics={ep.topics} />
          ) : (
            <GuideLocked onShow={() => { flag.set(guideKey(ep.id)); rerender((n) => n + 1); }} />
          )
        ) : (
          !generating && (
            <section className="section">
              <div className="panel tinted row" style={{ gap: 14, alignItems: "flex-start" }}>
                <BookOpen size={22} style={{ marginTop: 2 }} />
                <div>
                  <div style={{ fontWeight: 700 }}>Study guide comes with the quiz</div>
                  <p className="muted small" style={{ marginTop: 4 }}>A summary, key ideas, glossary and takeaways, written from the full transcript.</p>
                </div>
              </div>
            </section>
          )
        )}

        {ep.description && (
          <section className="section">
            <div className="section-head"><h2>About this episode</h2></div>
            <p className="muted clamp-3" style={{ maxWidth: 760 }}>{ep.description}</p>
          </section>
        )}

        {ep.transcript && <TranscriptViewer episodeId={ep.id} words={ep.transcript.word_count} />}
      </div>

      <Modal open={menu} onClose={() => setMenu(false)} title={ep.title}>
        {quiz && !generating && (
          <button className="menu-item" onClick={() => { setMenu(false); make.mutate({ episodeId: ep.id }); }}>
            <RefreshCw size={20} /> Generate a fresh question set
          </button>
        )}
        {ep.guide && quiz && (
          <button className="menu-item" onClick={() => { setMenu(false); setRecall("manual"); }}><Brain size={20} /> Recall first (2 min)</button>
        )}
        <button className="menu-item" onClick={() => { setMenu(false); setSubjOpen(true); }}><Tag size={20} /> Change subject</button>
        {ep.url && <a className="menu-item" href={ep.url} target="_blank" rel="noreferrer"><ExternalLink size={20} /> Open in {sourceName}</a>}
        <button className="menu-item danger" onClick={() => { setMenu(false); setConfirmDel(true); }}><Trash2 size={20} /> Remove episode</button>
      </Modal>
      <SubjectSheet ep={ep} open={subjOpen} onClose={() => setSubjOpen(false)} />
      <Confirm
        open={confirmDel}
        title="Remove this episode?"
        sub="Its quizzes, attempts and review cards are deleted too. This can't be undone."
        confirmLabel="Remove"
        danger
        onClose={() => setConfirmDel(false)}
        onConfirm={() => { setConfirmDel(false); del.mutate(); }}
      />
      {recall && <RecallFirst ep={ep} offered={recall === "offered"} onClose={() => setRecall(false)} onStart={() => { setRecall(false); startQuiz(); }} />}
    </div>
  );
}
