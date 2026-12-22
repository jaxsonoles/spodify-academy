import { useEffect, useMemo, useState, type ReactNode } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, BellRing, Bot, Check, Music2, RefreshCw, Smartphone, Target } from "lucide-react";
import { api, isMock } from "../api/client";
import type { Settings as S, SettingsUpdate } from "../api/types";
import { MobileBack } from "../components/Shell";
import { ListSkeleton, Segmented, Switch } from "../components/ui";
import { useJobs } from "../hooks/jobs";
import { currentSubscription, disablePush, enablePush, isIOS, isStandalone, pushSupported } from "../lib/push";
import { toast } from "../lib/toast";

function Group({ icon, title, children }: { icon: ReactNode; title: string; children: ReactNode }) {
  return (
    <section className="set-group">
      <h2 className="set-title">{icon}{title}</h2>
      <div className="set-card">{children}</div>
    </section>
  );
}

function Row({ label, hint, children, stack }: { label: string; hint?: ReactNode; children?: ReactNode; stack?: boolean }) {
  return (
    <div className={`set-row ${stack ? "stack" : ""}`}>
      <div className="set-text">
        <div className="set-label">{label}</div>
        {hint && <div className="set-hint">{hint}</div>}
      </div>
      {children && <div className="set-ctl">{children}</div>}
    </div>
  );
}

export default function Settings() {
  const qc = useQueryClient();
  const { track } = useJobs();
  const { data: s, isLoading } = useQuery({ queryKey: ["settings"], queryFn: api.settings });
  const [apiKey, setApiKey] = useState("");
  const [subscribed, setSubscribed] = useState<boolean | null>(null);

  useEffect(() => {
    currentSubscription().then((sub) => setSubscribed(!!sub)).catch(() => setSubscribed(false));
  }, []);

  const save = useMutation({
    mutationFn: (b: SettingsUpdate) => api.updateSettings(b),
    onMutate: (b) => {
      const prev = qc.getQueryData<S>(["settings"]);
      const { anthropic_api_key: _k, ...rest } = b;
      if (prev) qc.setQueryData<S>(["settings"], { ...prev, ...rest });
      return { prev };
    },
    onError: (_e, _b, ctx) => ctx?.prev && qc.setQueryData(["settings"], ctx.prev),
    onSuccess: (d) => {
      qc.setQueryData(["settings"], d);
      qc.invalidateQueries({ queryKey: ["home"] });
    },
  });
  const sync = useMutation({ mutationFn: api.spotifySync, onSuccess: (j) => { track(j); toast("Syncing your Spotify history…"); } });
  const disconnect = useMutation({ mutationFn: api.spotifyDisconnect, onSuccess: () => { qc.invalidateQueries(); toast("Spotify disconnected"); } });
  const enable = useMutation({
    mutationFn: () => enablePush(s!.push_public_key),
    onSuccess: () => { setSubscribed(true); toast.success("Notifications on for this device"); },
    onError: (e: Error) => toast.error(e.message),
  });
  const disable = useMutation({ mutationFn: disablePush, onSuccess: () => { setSubscribed(false); toast("Notifications off for this device"); } });
  const test = useMutation({
    mutationFn: api.pushTest,
    onSuccess: (r) => (r.sent > 0 ? toast.success(`Sent to ${r.sent} device${r.sent === 1 ? "" : "s"}`) : toast.error("No devices subscribed yet. Enable notifications first.")),
  });

  const zones = useMemo(() => {
    try {
      return (Intl as unknown as { supportedValuesOf: (k: string) => string[] }).supportedValuesOf("timeZone");
    } catch {
      return ["America/Chicago", "America/New_York", "America/Los_Angeles", "Europe/London", "UTC"];
    }
  }, []);

  const iosNeedsInstall = isIOS() && !isStandalone();

  return (
    <div className="page top-pad settings">
      <MobileBack />
      <h1 className="settings-h1">Settings</h1>
      {isLoading || !s ? (
        <ListSkeleton />
      ) : (
        <>
          <Group icon={<Music2 size={20} />} title="Spotify">
            {!s.spotify_configured ? (
              <Row label="Not configured" hint="Add SPOTIFY_CLIENT_ID and SPOTIFY_CLIENT_SECRET to the server's .env, then restart it." />
            ) : s.spotify_connected ? (
              <>
                <Row label={`Connected as ${s.spotify_user?.display_name ?? "you"}`} hint="Your listening history syncs automatically every few hours.">
                  <span className="pill-badge green"><Check size={12} /> Connected</span>
                </Row>
                <div className="set-actions">
                  <button className="btn btn-tinted btn-sm" onClick={() => sync.mutate()} disabled={sync.isPending}><RefreshCw size={16} /> Sync now</button>
                  <button className="btn btn-ghost btn-sm" onClick={() => disconnect.mutate()} disabled={disconnect.isPending}>Disconnect</button>
                </div>
              </>
            ) : (
              <Row label="Connect Spotify" hint="See the podcasts you've listened to and quiz them in one tap.">
                <button className="btn btn-primary btn-sm" onClick={() => api.spotifyLogin()}>Connect</button>
              </Row>
            )}
          </Group>

          <Group icon={<Bot size={20} />} title="Quiz generation">
            <Row label="AI provider" stack hint={s.ai_provider === "claude_cli" ? "Uses the Claude Code CLI on the server with your Claude subscription." : "Bills your Anthropic API account per quiz."}>
              <Segmented
                full
                label="AI provider"
                value={s.ai_provider}
                onChange={(v) => save.mutate({ ai_provider: v })}
                options={[{ value: "claude_cli", label: "Claude subscription" }, { value: "anthropic_api", label: "API key" }]}
              />
            </Row>
            {s.ai_provider === "anthropic_api" && (
              <Row label="Anthropic API key" stack hint={s.anthropic_api_key_set ? "A key is saved. Paste a new one to replace it." : "Stored on the server, never sent back to the browser."}>
                <form className="row" onSubmit={(e) => { e.preventDefault(); save.mutate({ anthropic_api_key: apiKey.trim() }, { onSuccess: () => { setApiKey(""); toast.success("API key saved"); } }); }}>
                  <input className="input" type="password" autoComplete="off" placeholder={s.anthropic_api_key_set ? "••••••••••••" : "sk-ant-…"} value={apiKey} onChange={(e) => setApiKey(e.target.value)} aria-label="Anthropic API key" />
                  <button className="btn btn-white" disabled={!apiKey.trim()}>Save</button>
                </form>
              </Row>
            )}
            <Row label="Model" stack hint="Opus writes the best questions. Sonnet and Haiku are faster.">
              <Segmented full label="Model" value={s.model} onChange={(v) => save.mutate({ model: v })} options={[{ value: "opus", label: "Opus" }, { value: "sonnet", label: "Sonnet" }, { value: "haiku", label: "Haiku" }]} />
            </Row>
            <Row label="Questions per quiz" hint={s.questions_per_quiz === null ? "Auto: 10–30, scaled to episode length." : "Same number for every episode."}>
              <div className="row">
                {s.questions_per_quiz !== null && (
                  <select className="select compact" value={s.questions_per_quiz} onChange={(e) => save.mutate({ questions_per_quiz: Number(e.target.value) })} aria-label="Questions per quiz">
                    {[5, 8, 10, 12, 15, 20, 25, 30].map((n) => <option key={n} value={n}>{n}</option>)}
                  </select>
                )}
                <span className="muted small">Auto</span>
                <Switch label="Automatic question count" checked={s.questions_per_quiz === null} onChange={(auto) => save.mutate({ questions_per_quiz: auto ? null : 12 })} />
              </div>
            </Row>
            {!s.whisper_available && <Row label="Speech-to-text unavailable" hint="Episodes without a published transcript or YouTube captions can't be quizzed until Whisper is installed on the server." />}
          </Group>

          <Group icon={<Target size={20} />} title="Daily goal">
            <Row label="Questions per day" stack hint="Counts every answer, in quizzes and reviews.">
              <Segmented full label="Daily goal" value={s.daily_goal} onChange={(v) => save.mutate({ daily_goal: v })} options={[10, 20, 30, 50].map((n) => ({ value: n, label: String(n) }))} />
            </Row>
          </Group>

          <Group icon={<Bell size={20} />} title="Reminders">
            <Row label="Daily reminder" hint="A push notification when you have cards due.">
              <Switch label="Daily reminder" checked={s.reminder_enabled} onChange={(v) => save.mutate({ reminder_enabled: v })} />
            </Row>
            {s.reminder_enabled && (
              <>
                <Row label="Time">
                  <input type="time" className="input compact" value={s.reminder_time} onChange={(e) => e.target.value && save.mutate({ reminder_time: e.target.value })} aria-label="Reminder time" />
                </Row>
                <Row label="Time zone" stack>
                  <select className="select" value={s.timezone} onChange={(e) => save.mutate({ timezone: e.target.value })} aria-label="Time zone">
                    {!zones.includes(s.timezone) && <option value={s.timezone}>{s.timezone}</option>}
                    {zones.map((z) => <option key={z} value={z}>{z.replace(/_/g, " ")}</option>)}
                  </select>
                </Row>
              </>
            )}
          </Group>

          <Group icon={<BellRing size={20} />} title="Notifications on this device">
            {iosNeedsInstall && (
              <div className="ios-note">
                <Smartphone size={20} style={{ flexShrink: 0 }} />
                <div>
                  <b>On iPhone, install the app first.</b>
                  <div className="small">Tap the Share button in Safari, choose <b>Add to Home Screen</b>, then open Academy from your Home Screen and come back here.</div>
                </div>
              </div>
            )}
            <Row
              label={subscribed ? "Notifications are on" : "Enable notifications"}
              hint={!pushSupported() && !iosNeedsInstall ? "This browser doesn't support web push." : subscribed ? "This device will get your daily reminder." : "Your browser will ask for permission."}
            >
              {subscribed ? (
                <button className="btn btn-ghost btn-sm" onClick={() => disable.mutate()}>Turn off</button>
              ) : (
                <button className="btn btn-primary btn-sm" disabled={enable.isPending || (!pushSupported() && !isMock())} onClick={() => enable.mutate()}>Enable</button>
              )}
            </Row>
            <div className="set-actions">
              <button className="btn btn-tinted btn-sm" onClick={() => test.mutate()} disabled={test.isPending}><BellRing size={16} /> Send test notification</button>
            </div>
          </Group>

          <p className="muted small" style={{ marginTop: 24, textAlign: "center" }}>
            Spodify Academy{isMock() ? " · mock data" : ""} · not affiliated with Spotify
          </p>
        </>
      )}
    </div>
  );
}
