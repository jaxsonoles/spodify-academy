import { useCallback, useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Brain, Check, ChevronDown, Eye, EyeOff, MoreHorizontal, Quote, RotateCcw, X } from "lucide-react";
import { ApiError, api } from "../api/client";
import type { AnswerResult, Confidence } from "../api/types";
import { Art, Confirm, Empty, Modal, Segmented } from "../components/ui";
import { headerTone } from "../lib/color";
import { CONFIDENCE_LABEL, TIER_LABEL, fmtTimestamp, plural, scoreFromHits } from "../lib/format";
import { loadSession, updateSession, type PlaySession } from "../lib/session";
import { toast } from "../lib/toast";

type Score = 0 | 0.5 | 1;
const KEYS = ["1", "2", "3", "4"];
const SELF_GRADES = [[0, "Missed it", "red"], [0.5, "Partly", "amber"], [1, "Got it", "green"]] as const;
// A 404 means either the question's episode was deleted (skip it) or the whole attempt is gone
// (its own episode was deleted, which cascades). The server's messages tell them apart.
const isQuestionGone = (e: Error) => e instanceof ApiError && e.status === 404 && e.message.includes("no longer exists");
const isAttemptGone = (e: Error) => e instanceof ApiError && e.status === 404 && e.message.startsWith("Attempt ");

export default function Player() {
  const attemptId = Number(useParams().attemptId);
  const navigate = useNavigate();
  const qc = useQueryClient();
  const [session, setSession] = useState(() => loadSession(attemptId));
  const [choice, setChoice] = useState<number | null>(null);
  const [text, setText] = useState("");
  const [confidence, setConfidence] = useState<Confidence>(2);
  const [result, setResult] = useState<AnswerResult | null>(null);
  const [selfScore, setSelfScore] = useState<Score | null>(null);
  const [hits, setHits] = useState<Set<number>>(new Set());
  const [revealed, setRevealed] = useState(false);
  const [suspended, setSuspended] = useState<Set<number>>(new Set());
  const [exit, setExit] = useState(false);
  const [menu, setMenu] = useState(false);
  const startedAt = useRef(performance.now());
  const sheetRef = useRef<HTMLDivElement>(null);
  const submitInFlight = useRef(false);
  const gradeInFlight = useRef(false);
  const finishInFlight = useRef(false);

  const patch = useCallback(
    (p: Partial<PlaySession>) => {
      setSession((s) => (s ? { ...s, ...p } : s));
      updateSession(attemptId, p);
    },
    [attemptId],
  );

  // Main pass walks `questions`; then misses are re-asked once ("repeat").
  const phase = session?.phase ?? "main";
  const isRepeat = phase === "repeat";
  const missed = useMemo(() => session?.missed ?? [], [session?.missed]);
  const byId = useMemo(() => new Map((session?.questions ?? []).map((x) => [x.id, x])), [session?.questions]);
  const idx = session?.index ?? 0;
  const ri = session?.repeat_index ?? 0;
  const q = !session ? undefined : phase === "main" ? session.questions[idx] : isRepeat ? byId.get(missed[ri]) : undefined;
  const pos = isRepeat ? ri : idx;
  const count = isRepeat ? missed.length : session?.questions.length ?? 0;
  const isLast = pos + 1 >= count;
  const keyPoints = result?.key_points ?? [];
  const checklist = q?.type === "short" && keyPoints.length > 0;

  // The score this answer earned. Re-asks are scored here: the server keeps the first answer.
  const score: number | null =
    !result || !q
      ? null
      : q.type === "short"
        ? selfScore ?? (isRepeat ? null : result.score)
        : !isRepeat && result.score !== null
          ? result.score
          : choice === result.answer_index ? 1 : 0;

  const resetQuestion = useCallback(() => {
    setChoice(null);
    setText("");
    setResult(null);
    setSelfScore(null);
    setHits(new Set());
    setRevealed(false);
    setConfidence(2);
    startedAt.current = performance.now();
    window.scrollTo(0, 0);
    document.querySelector(".pl-body")?.scrollTo(0, 0);
  }, []);

  const answer = useMutation({
    mutationFn: () =>
      api.answer(attemptId, {
        question_id: q!.id,
        response: q!.type === "mcq" ? choice! : text.trim(),
        confidence,
        time_ms: Math.round(performance.now() - startedAt.current),
      }),
    onSuccess: (r) => setResult(r),
    onError: (e) => onMutationError(e),
    onSettled: () => {
      submitInFlight.current = false;
    },
  });

  const grade = useMutation({
    mutationFn: async (v: { score?: Score; hits?: number[] }): Promise<Score> => {
      const local = v.score ?? scoreFromHits(v.hits?.length ?? 0, keyPoints.length);
      // On a re-ask the server files this beside the first answer; the score that counts doesn't change.
      const r = await api.selfGrade(attemptId, v.hits ? { question_id: q!.id, key_points_hit: v.hits } : { question_id: q!.id, score: v.score });
      return (typeof r?.score === "number" ? r.score : local) as Score;
    },
    onSuccess: (s) => setSelfScore(s),
    onError: (e) => onMutationError(e),
    onSettled: () => {
      gradeInFlight.current = false;
    },
  });

  const suspend = useMutation({
    mutationFn: (v: { id: number; on: boolean }) => api.suspendCard(v.id, v.on),
    onSuccess: (_r, v) => {
      setSuspended((s) => {
        const n = new Set(s);
        if (v.on) n.add(v.id);
        else n.delete(v.id);
        return n;
      });
      qc.invalidateQueries({ queryKey: ["review"] });
      qc.invalidateQueries({ queryKey: ["home"] });
      if (v.on) toast("You won't be asked this again", { action: { label: "Undo", onClick: () => suspend.mutate({ id: v.id, on: false }) } });
      else toast("It's back in your reviews");
    },
  });

  const invalidateAfterAttempt = useCallback(() => {
    qc.invalidateQueries({ predicate: (x) => x.queryKey[0] !== "attempt" && x.queryKey[0] !== "jobs" && x.queryKey[0] !== "job" });
  }, [qc]);

  const finish = useMutation({
    mutationFn: (_opts?: { enterIntro?: { nextIndex: number; again: number[] } }) => api.finish(attemptId),
    onSuccess: (r, opts) => {
      qc.setQueryData(["attempt", attemptId], r);
      invalidateAfterAttempt();
      if (opts?.enterIntro) {
        patch({ index: opts.enterIntro.nextIndex, missed: opts.enterIntro.again, phase: "intro" });
        resetQuestion();
      } else {
        navigate(`/results/${attemptId}`, { replace: true });
      }
    },
    onError: (e) => onMutationError(e),
    onSettled: () => {
      finishInFlight.current = false;
    },
  });

  const openResults = useMutation({
    mutationFn: () => api.attempt(attemptId),
    onSuccess: (r) => {
      qc.setQueryData(["attempt", attemptId], r);
      invalidateAfterAttempt();
      navigate(`/results/${attemptId}`, { replace: true });
    },
    onSettled: () => {
      finishInFlight.current = false;
    },
  });

  const hideChoices = session?.kind === "review" && q?.type === "mcq" && !revealed && !result;
  const canSubmit = !!q && !result && !answer.isPending && !hideChoices && (q.type === "mcq" ? choice !== null : text.trim().length > 0);
  const needsSelfGrade = !!result && score === null;
  const finishing = finish.isPending || openResults.isPending;
  const busy = grade.isPending || finishing;
  const canContinue = !!result && !needsSelfGrade && !busy;
  // After the last first-pass question, are there misses to re-ask?
  const reaskAfter =
    phase === "main" && isLast && !!q && missed.concat(score !== null && score < 1 ? [q.id] : []).some((id) => !suspended.has(id));

  const submit = useCallback(() => {
    if (!canSubmit || submitInFlight.current) return;
    submitInFlight.current = true;
    answer.mutate();
  }, [canSubmit, answer]);

  const runGrade = useCallback(
    (v: { score?: Score; hits?: number[] }) => {
      if (!needsSelfGrade || grade.isPending || gradeInFlight.current) return;
      gradeInFlight.current = true;
      grade.mutate(v);
    },
    [needsSelfGrade, grade],
  );

  const gradeChecklist = useCallback(() => {
    if (checklist) runGrade({ hits: [...hits].sort((a, b) => a - b) });
  }, [checklist, runGrade, hits]);

  const runFinish = useCallback(
    (opts?: { enterIntro?: { nextIndex: number; again: number[] } }) => {
      if (finishInFlight.current) return;
      finishInFlight.current = true;
      finish.mutate(opts);
    },
    [finish],
  );

  const runOpenResults = useCallback(() => {
    if (finishInFlight.current) return;
    finishInFlight.current = true;
    openResults.mutate();
  }, [openResults]);

  const toggleHit = (i: number) =>
    setHits((s) => {
      const n = new Set(s);
      if (n.has(i)) n.delete(i);
      else n.add(i);
      return n;
    });

  const next = useCallback(() => {
    if (!session || finishing || finishInFlight.current) return;
    if (phase === "intro") {
      patch({ phase: "repeat", repeat_index: 0 });
      return resetQuestion();
    }
    if (!canContinue || score === null || !q) return;
    if (phase === "main") {
      const m = score < 1 ? [...missed.filter((x) => x !== q.id), q.id] : missed;
      if (!isLast) {
        patch({ index: idx + 1, missed: m });
        return resetQuestion();
      }
      const again = m.filter((x) => !suspended.has(x));
      if (again.length) {
        // Save the attempt score before re-asking misses so closing the tab never loses it.
        return runFinish({ enterIntro: { nextIndex: idx + 1, again } });
      }
      patch({ missed: m });
      return runFinish();
    }
    const repeat_scores = { ...(session.repeat_scores ?? {}), [q.id]: score };
    if (!isLast) {
      patch({ repeat_scores, repeat_index: ri + 1 });
      return resetQuestion();
    }
    patch({ repeat_scores });
    runOpenResults();
  }, [session, finishing, phase, patch, resetQuestion, canContinue, score, q, missed, isLast, idx, suspended, runFinish, ri, runOpenResults]);

  // The server 404s a question deleted with its episode mid-session. Drop every question from
  // that episode that hasn't been answered yet (they'd all 404 too) and move on.
  const skipGone = useRef(() => {});
  skipGone.current = () => {
    if (!session || !q) return;
    toast("That episode was deleted, so its questions were skipped");
    const epId = q.episode.id;
    const goneIds = new Set(session.questions.filter((x) => x.episode.id === epId).map((x) => x.id));
    const m = missed.filter((x) => !goneIds.has(x));
    if (phase === "main") {
      const rest = session.questions.filter((x, i) => i < idx || x.episode.id !== epId);
      if (rest.length > idx) {
        patch({ questions: rest, missed: m });
        return resetQuestion();
      }
      const again = m.filter((x) => !suspended.has(x));
      patch({ questions: rest, missed: m });
      return again.length ? runFinish({ enterIntro: { nextIndex: idx, again } }) : runFinish();
    }
    const nextRi = missed.slice(0, ri).filter((x) => !goneIds.has(x)).length;
    patch({ missed: m, repeat_index: nextRi });
    if (nextRi < m.length) return resetQuestion();
    runOpenResults();
  };

  const onMutationError = (e: Error) => {
    if (isQuestionGone(e)) return skipGone.current();
    if (isAttemptGone(e)) {
      toast("This quiz's episode was deleted, so the quiz is gone");
      return navigate("/", { replace: true });
    }
    toast.error(e.message);
  };

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (exit || menu || e.repeat) return;
      const target = e.target instanceof HTMLElement ? e.target : null;
      if (target?.closest('[role="dialog"], [role="alertdialog"], dialog')) return;
      if (e.key === "Escape") return setExit(true);
      const inText = target?.tagName === "TEXTAREA";
      const onControl = !!target?.closest("button, a, input, textarea, select, [contenteditable='true']");
      if (phase === "intro") {
        if (!onControl && e.key === "Enter") {
          e.preventDefault();
          next();
        }
        return;
      }
      if (!q) return;
      if (!result) {
        if (hideChoices) {
          if (!onControl && (e.key === " " || e.key === "Enter")) {
            e.preventDefault();
            setRevealed(true);
          }
          return;
        }
        if (!onControl && q.type === "mcq" && KEYS.includes(e.key) && Number(e.key) <= (q.choices?.length ?? 0)) setChoice(Number(e.key) - 1);
        if (e.key === "Enter" && (!onControl || (inText && (e.metaKey || e.ctrlKey)))) {
          e.preventDefault();
          submit();
        }
        return;
      }
      if (onControl) return;
      if (needsSelfGrade) {
        const n = Number(e.key);
        if (checklist && n >= 1 && n <= keyPoints.length) toggleHit(n - 1);
        if (!checklist && n >= 1 && n <= 3) runGrade({ score: SELF_GRADES[n - 1][0] });
        if (e.key === "Enter") {
          e.preventDefault();
          gradeChecklist();
        }
      } else if (e.key === "Enter") {
        e.preventDefault();
        next();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [q, phase, result, submit, next, needsSelfGrade, checklist, keyPoints.length, runGrade, gradeChecklist, hideChoices, exit, menu]);

  useEffect(() => {
    if (result) sheetRef.current?.focus({ preventScroll: true });
  }, [result]);

  if (!session || (!q && phase !== "intro"))
    return (
      <div className="player" style={{ "--pl": "#2a2a2a" } as CSSProperties}>
        <Empty icon={<X size={32} />} title="This quiz session has ended" actions={<Link className="btn btn-primary" to="/">Back home</Link>}>
          Quiz sessions live in this tab. Start the quiz again from the episode page.
        </Empty>
      </div>
    );

  const color = headerTone(session.color ?? "#3d3d3d");
  const multiEpisode = session.kind === "review" || new Set(session.questions.map((x) => x.episode.id)).size > 1;
  const choiceState = (i: number) => {
    if (!result) return choice === i ? "selected" : "";
    if (i === result.answer_index) return "correct";
    if (i === choice) return "wrong";
    return "dim";
  };
  const verdict = !result ? null : score === null ? "self" : score >= 1 ? "right" : score > 0 ? "partial" : "wrong";
  const isSuspended = !!q && suspended.has(q.id);
  const kicker = phase !== "main" ? "One more go" : session.kind === "review" ? "Daily review" : session.kind === "retake" ? "Retaking missed" : "Playing quiz";
  const leave = () => {
    qc.invalidateQueries({ predicate: (x) => x.queryKey[0] !== "jobs" && x.queryKey[0] !== "job" });
    if (session.episode_id) navigate(`/episodes/${session.episode_id}`, { replace: true });
    else navigate("/review", { replace: true });
  };

  return (
    <div className={`player ${result ? "has-sheet" : ""} ${isRepeat ? "is-repeat" : ""}`} style={{ "--pl": color } as CSSProperties}>
      <header className="pl-top">
        <button className="icon-btn" onClick={() => setExit(true)} aria-label="Exit quiz"><ChevronDown size={28} /></button>
        <div className="pl-title">
          <div className="pl-kicker">{kicker}</div>
          <div className="pl-name ellipsis">{session.title}</div>
        </div>
        <div className="pl-count" aria-label={phase === "intro" ? undefined : `Question ${pos + 1} of ${count}`}>
          {phase === "intro" ? "" : `${pos + 1} / ${count}`}
        </div>
      </header>
      <div className="pl-progress" aria-hidden>
        <div style={{ width: phase === "intro" ? "100%" : `${((pos + (result ? 1 : 0)) / count) * 100}%` }} />
      </div>

      {phase === "intro" ? (
        <main className="pl-body">
          <div className="pl-inner pl-intro">
            <div className="intro-icon"><RotateCcw size={34} strokeWidth={2.4} /></div>
            <h1>One more go at the ones you missed</h1>
            <p className="muted">
              {plural(missed.length, "question")}. You've just seen the answers, so pull them out of memory once more. It won't change your score, but it's
              how they stick.
            </p>
            <div className="intro-actions">
              <button className="btn btn-primary" onClick={next} autoFocus disabled={finishing}>Let's go</button>
              <button className="btn btn-ghost" onClick={runOpenResults} disabled={finishing}>
                {finishing ? <span className="spinner" /> : "Skip to results"}
              </button>
            </div>
          </div>
        </main>
      ) : (
        q && (
          <main className="pl-body">
            <div className="pl-inner" key={`${phase}-${q.id}`}>
              <div className="row" style={{ gap: 8, flexWrap: "wrap" }}>
                {isRepeat && <span className="tier-pill repeat-pill"><RotateCcw size={12} strokeWidth={3} /> Second go</span>}
                <span className={`tier-pill tier-${q.tier}`}>{TIER_LABEL[q.tier]}</span>
                <span className="pl-type">{q.type === "mcq" ? "Multiple choice" : "Short answer"}</span>
              </div>
              {multiEpisode && (
                <div className="pl-origin">
                  <Art src={q.episode.image_url} className="" size={32} />
                  <div style={{ minWidth: 0 }}>
                    <div className="ellipsis" style={{ fontWeight: 700, fontSize: 13 }}>{q.episode.title}</div>
                    <div className="ellipsis muted" style={{ fontSize: 12 }}>{q.episode.show_name}</div>
                  </div>
                </div>
              )}
              <h1 className="pl-prompt">{q.prompt}</h1>

              {q.type === "mcq" && q.choices ? (
                hideChoices ? (
                  <button className="recall-gate" onClick={() => setRevealed(true)}>
                    <Brain size={28} />
                    <span className="rg-title">Try to recall the answer first</span>
                    <span className="rg-sub">Say it in your head, then show the {q.choices.length} choices.</span>
                  </button>
                ) : (
                  <div className={`choices ${revealed ? "revealed" : ""}`} role="radiogroup" aria-label="Answer choices">
                    {q.choices.map((c, i) => (
                      <button
                        key={i}
                        role="radio"
                        aria-checked={choice === i}
                        className={`choice ${choiceState(i)}`}
                        onClick={() => !result && setChoice(i)}
                        disabled={!!result}
                      >
                        <span className="choice-key">{result && i === result.answer_index ? <Check size={16} strokeWidth={3} /> : result && i === choice ? <X size={16} strokeWidth={3} /> : i + 1}</span>
                        <span className="choice-text">{c}</span>
                      </button>
                    ))}
                  </div>
                )
              ) : (
                <div>
                  <textarea
                    className="textarea pl-textarea"
                    value={text}
                    onChange={(e) => setText(e.target.value)}
                    placeholder="Answer in your own words. A sentence or two is plenty."
                    disabled={!!result}
                    aria-label="Your answer"
                    autoFocus={window.matchMedia("(min-width: 960px)").matches}
                  />
                  <div className="muted small kbd-hint" style={{ marginTop: 6 }}>⌘/Ctrl + Enter to check</div>
                </div>
              )}
            </div>
          </main>
        )
      )}

      {q && !result && phase !== "intro" && (
        <footer className="pl-foot">
          <div className="pl-inner">
            <div className="conf-row">
              <span className="conf-label">How sure are you?</span>
              <Segmented
                label="Confidence"
                value={confidence}
                onChange={setConfidence}
                options={([1, 2, 3] as Confidence[]).map((c) => ({ value: c, label: CONFIDENCE_LABEL[c] }))}
              />
            </div>
            {hideChoices ? (
              <button className="btn btn-primary btn-block pl-check" onClick={() => setRevealed(true)}>
                <Eye size={18} /> Show choices <span className="kbd-hint kbd-key">Space</span>
              </button>
            ) : (
              <button className="btn btn-primary btn-block pl-check" disabled={!canSubmit} onClick={submit}>
                {answer.isPending ? <span className="spinner" /> : "Check"}
              </button>
            )}
          </div>
        </footer>
      )}

      {q && result && (
        <div className={`fb-sheet fb-${verdict}`} ref={sheetRef} tabIndex={-1} role="region" aria-live="assertive" aria-label="Feedback">
          <div className="pl-inner">
            <div className="fb-head">
              <span className="fb-icon">
                {verdict === "right" ? <Check size={22} strokeWidth={3} /> : verdict === "wrong" ? <X size={22} strokeWidth={3} /> : verdict === "partial" ? <span className="fb-half">½</span> : <Quote size={18} />}
              </span>
              <div style={{ flex: 1, minWidth: 0 }}>
                <div className="fb-title">
                  {q.type === "mcq"
                    ? verdict === "right" ? (isRepeat ? "Got it this time" : pickPraise(q.id)) : "Not quite"
                    : verdict === "self" ? "How did you do?" : verdict === "right" ? "Got it" : verdict === "partial" ? "Partly" : "Missed it"}
                </div>
                {q.type === "mcq" && verdict === "wrong" && <div className="fb-answer">Answer: <b>{result.answer_text}</b></div>}
                {q.type === "short" && checklist && verdict !== "self" && (
                  <div className="fb-answer">You got {hits.size} of {plural(keyPoints.length, "key point")}.</div>
                )}
                {!isRepeat && verdict === "right" && confidence === 1 && <div className="fb-answer">Good guess. This one will come back soon to lock it in.</div>}
                {!isRepeat && verdict === "wrong" && confidence === 3 && <div className="fb-answer">You were sure, and it's actually this. Surprises like that tend to stick.</div>}
                {isRepeat && verdict !== "self" && (
                  <div className="fb-answer muted">{verdict === "right" ? "That's the second retrieval that makes it last." : "No problem. It'll come back in review soon."}</div>
                )}
              </div>
              <button className="icon-btn fb-more" onClick={() => setMenu(true)} aria-label="More options for this question" title="More options">
                <MoreHorizontal size={22} />
              </button>
            </div>

            {q.type === "short" && text.trim() && (
              <div className="fb-yours">
                <div className="fb-label">Your answer</div>
                <p>{text.trim()}</p>
              </div>
            )}
            {q.type === "short" && (
              <div className="fb-model">
                <div className="fb-label">Model answer</div>
                <p>{result.answer_text}</p>
              </div>
            )}
            {checklist && (
              <div className="kp" role="group" aria-label="Key points you got">
                <div className="kp-head">{verdict === "self" ? "Which of these did you get?" : "Key points"}</div>
                {keyPoints.map((k, i) => {
                  const on = hits.has(i);
                  return (
                    <button
                      key={i}
                      className={`kp-item ${on ? "on" : ""} ${verdict !== "self" && !on ? "off" : ""}`}
                      aria-pressed={on}
                      disabled={verdict !== "self" || grade.isPending}
                      onClick={() => toggleHit(i)}
                    >
                      <span className="ri-box">{on && <Check size={16} strokeWidth={3} />}</span>
                      <span className="kp-text">{k}</span>
                      {verdict === "self" && <span className="kbd-hint">{i + 1}</span>}
                    </button>
                  );
                })}
              </div>
            )}

            <p className="fb-expl">{result.explanation}</p>
            {result.quote && (
              <blockquote className="fb-quote">
                <p>“{result.quote}”</p>
                {result.timestamp_s !== null && <span className="ts-chip">at {fmtTimestamp(result.timestamp_s)}</span>}
              </blockquote>
            )}

            {q.type === "short" && !checklist && (
              <div className="self-grade" role="group" aria-label="Grade yourself">
                {SELF_GRADES.map(([s, l, c], i) => (
                  <button key={l} className={`sg-btn sg-${c} ${selfScore === s ? "on" : ""}`} onClick={() => runGrade({ score: s })} disabled={grade.isPending || selfScore !== null}>
                    <span className="kbd-hint">{i + 1}</span> {l}
                  </button>
                ))}
              </div>
            )}

            {checklist && needsSelfGrade ? (
              <button className="btn btn-white btn-block fb-continue" disabled={grade.isPending} onClick={gradeChecklist}>
                {grade.isPending ? <span className="spinner" /> : "Done"}
              </button>
            ) : (
              <button className="btn btn-white btn-block fb-continue" disabled={!canContinue} onClick={next} autoFocus>
                {busy ? <span className="spinner" /> : needsSelfGrade ? "Grade yourself to continue" : isLast && !reaskAfter ? "See results" : "Continue"}
              </button>
            )}
          </div>
        </div>
      )}

      {q && (
        <Modal open={menu} onClose={() => setMenu(false)} title="This question" sub={<span className="clamp-2">{q.prompt}</span>}>
          <button
            className="menu-item"
            disabled={suspend.isPending}
            onClick={() => {
              setMenu(false);
              suspend.mutate({ id: q.id, on: !isSuspended });
            }}
          >
            {isSuspended ? <Eye size={20} /> : <EyeOff size={20} />}
            <span className="menu-text">
              <span>{isSuspended ? "Ask me this again" : "Don't ask me this again"}</span>
              <span className="muted small">{isSuspended ? "Puts it back in your daily review." : "For bad or trivial questions. It leaves your reviews for good."}</span>
            </span>
          </button>
        </Modal>
      )}

      <Confirm
        open={exit}
        title={phase === "main" ? "Leave this quiz?" : "Skip the second go?"}
        sub={
          phase === "main"
            ? "Answers so far are saved and count toward your reviews, but this attempt won't get a score."
            : "Your score is already saved. The second go is extra practice."
        }
        confirmLabel={phase === "main" ? "Leave" : "See results"}
        onClose={() => setExit(false)}
        onConfirm={() => {
          setExit(false);
          if (phase === "main") leave();
          else runOpenResults();
        }}
      />
    </div>
  );
}

const PRAISE = ["Correct!", "Nailed it", "That's right", "Exactly", "Correct!"];
const pickPraise = (id: number) => PRAISE[id % PRAISE.length];
