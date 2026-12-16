import { type CSSProperties } from "react";
import { Link } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { Flame, Settings } from "lucide-react";
import { api } from "../api/client";
import type { Tier } from "../api/types";
import { MobileBack, useChrome } from "../components/Shell";
import { Avatar, Heatmap, ListSkeleton, Skel, Sparkline } from "../components/ui";
import { scoreColor } from "../lib/color";
import { CONFIDENCE_LABEL, TIER_LABEL, fmtDate, pct, plural } from "../lib/format";

export default function Profile() {
  const { data: st, isLoading } = useQuery({ queryKey: ["stats"], queryFn: api.stats });
  const { data: settings } = useQuery({ queryKey: ["settings"], queryFn: api.settings, staleTime: 60_000 });
  const userName = settings?.spotify_user?.display_name;
  const name = userName ?? "You";
  useChrome(name, "#8a5a12");
  const certain = st?.calibration.find((c) => c.confidence === 3);
  const tiers: Tier[] = ["core", "detail", "deep"];
  const activeDays = st?.activity.filter((d) => d.answers > 0).length ?? 0;

  return (
    <div className="detail">
      <MobileBack />
      <div className="hero profile-hero" style={{ "--hero": "#8a5a12" } as CSSProperties}>
        <Link to="/settings" className="icon-btn hero-settings" aria-label="Settings"><Settings size={24} /></Link>
        <div className="hero-inner">
          <Avatar name={userName} image={settings?.spotify_user?.image_url} size="xl" />
          <div className="hero-text">
            <div className="hero-kicker">Profile</div>
            <h1 className="hero-title">{name}</h1>
            <div className="hero-meta">
              {st ? (
                <>
                  <span className="row" style={{ display: "inline-flex", gap: 4 }}><Flame size={14} color="var(--amber)" fill="var(--amber)" /> {st.streak_days}-day streak</span>
                  <span className="dot-sep">{st.total_answers.toLocaleString()} answers</span>
                </>
              ) : <Skel className="text" w={160} />}
            </div>
          </div>
        </div>
      </div>

      <div className="page">
        {isLoading && <ListSkeleton />}
        {st && (
          <>
            <div className="stat-grid">
              <div className="stat"><div className="v" style={{ color: "var(--amber)" }}>{st.streak_days}</div><div className="l">Current streak (days)</div></div>
              <div className="stat"><div className="v">{st.longest_streak}</div><div className="l">Longest streak</div></div>
              <div className="stat"><div className="v" style={{ color: scoreColor(st.accuracy) }}>{pct(st.accuracy)}</div><div className="l">Accuracy</div></div>
              <div className="stat"><div className="v">{st.total_answers.toLocaleString()}</div><div className="l">Questions answered</div></div>
            </div>

            <section className="section">
              <div className="panel">
                <div className="row" style={{ justifyContent: "space-between", marginBottom: 12 }}>
                  <div className="panel-title" style={{ margin: 0 }}>Activity</div>
                  <span className="muted small">{plural(activeDays, "active day")} in 12 weeks</span>
                </div>
                <Heatmap days={st.activity} />
                <div className="hm-legend"><span>Less</span>{[0, 1, 2, 3, 4].map((l) => <span key={l} className={`hm-cell l${l}`} />)}<span>More</span></div>
              </div>
            </section>

            <div className="grid-2 section">
              <div className="panel">
                <div className="panel-title">Calibration</div>
                {certain?.accuracy !== null && certain?.accuracy !== undefined && (
                  <p className="calib-lead">When you're <b>Certain</b>, you're right <b style={{ color: scoreColor(certain.accuracy) }}>{certain.accuracy}%</b> of the time.</p>
                )}
                {st.calibration.map((c) => (
                  <div className="bar-row" key={c.confidence}>
                    <span>{CONFIDENCE_LABEL[c.confidence]}</span>
                    <div className="bar lg"><div style={{ width: `${c.accuracy ?? 0}%`, background: scoreColor(c.accuracy) }} /></div>
                    <span className="v">{pct(c.accuracy)}</span>
                  </div>
                ))}
                <p className="muted small" style={{ marginTop: 8 }}>Well calibrated means Guessing ≈ low, Certain ≈ very high.</p>
              </div>
              <div className="panel">
                <div className="panel-title">By level</div>
                {tiers.map((t) => {
                  const v = st.by_tier[t];
                  const p = v.total ? (v.correct / v.total) * 100 : null;
                  return (
                    <div className="bar-row" key={t}>
                      <span>{TIER_LABEL[t]}</span>
                      <div className="bar lg"><div style={{ width: `${p ?? 0}%`, background: scoreColor(p) }} /></div>
                      <span className="v">{pct(p)}</span>
                    </div>
                  );
                })}
                <p className="muted small" style={{ marginTop: 8 }}>Big ideas, specific details, and deeper reasoning.</p>
              </div>
            </div>

            <section className="section">
              <div className="panel">
                <div className="panel-title">Score history</div>
                <Sparkline points={st.score_history.map((h) => h.score_pct)} height={88} />
                <div className="list" style={{ marginTop: 12 }}>
                  {[...st.score_history].reverse().slice(0, 6).map((h, i) => (
                    <div className="hist-row" key={i}>
                      <span className="ellipsis" style={{ flex: 1 }}>{h.episode_title}</span>
                      <span className="muted small hide-xs">{h.subject}</span>
                      <span className="muted small" style={{ width: 52, textAlign: "right" }}>{fmtDate(h.date)}</span>
                      <b style={{ color: scoreColor(h.score_pct), width: 44, textAlign: "right" }}>{Math.round(h.score_pct)}%</b>
                    </div>
                  ))}
                </div>
              </div>
            </section>

            <section className="section">
              <Link to="/settings" className="list-row" style={{ minHeight: 56 }}>
                <span className="swatch-thumb" style={{ background: "var(--bg-tinted)", width: 44, height: 44 }}><Settings size={22} /></span>
                <div className="body"><div className="r-title">Settings</div><div className="r-sub">Spotify, AI model, reminders, notifications</div></div>
              </Link>
            </section>
          </>
        )}
      </div>
    </div>
  );
}
