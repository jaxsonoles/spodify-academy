// Seed data for mock mode. Fictional shows, realistic content.
import type { Guide, Tier, QType } from "../api/types";
import { coverArt } from "./art";

export interface MSubject {
  id: number;
  name: string;
  color: string;
  created_at: string;
}

export interface MEpisode {
  id: number;
  source: "spotify" | "youtube" | "rss";
  title: string;
  show_name: string;
  image_url: string;
  duration_s: number;
  release_date: string;
  listened: "played" | "in_progress" | "unknown";
  subject_id: number | null;
  description: string;
  topics: string[];
  guide: Guide | null;
  url: string | null;
  added_at: string;
  quiz_failed?: boolean;
}

export interface MQuestion {
  id: number;
  episode_id: number;
  type: QType;
  tier: Tier;
  concept: string;
  prompt: string;
  choices: string[] | null;
  answer_index: number | null;
  answer_text: string;
  key_points: string[];
  explanation: string;
  quote: string | null;
  timestamp_s: number | null;
}

const daysAgo = (d: number, h = 0) => new Date(Date.now() - d * 864e5 - h * 36e5).toISOString();
const dateAgo = (d: number) => daysAgo(d).slice(0, 10);

export const subjects: MSubject[] = [
  { id: 1, name: "Neuroscience", color: "#8d67ab", created_at: daysAgo(40) },
  { id: 2, name: "Business & Strategy", color: "#e8115b", created_at: daysAgo(35) },
  { id: 3, name: "History", color: "#ba5d07", created_at: daysAgo(30) },
  { id: 4, name: "Health & Fitness", color: "#27856a", created_at: daysAgo(20) },
];

const SHOWS: Record<string, { bg: string; fg?: string }> = {
  "The Brain Hour": { bg: "#4b2a7b" },
  "Mind Matters Radio": { bg: "#f4c542", fg: "#1a1a1a" },
  "Founders' Table": { bg: "#0f3b5f" },
  "Deep Past": { bg: "#7a2e12" },
  "Long Game Health": { bg: "#0d6b4f" },
  "Signal & Noise": { bg: "#1b1b1b" },
};
const art = (show: string) => coverArt(show, SHOWS[show]?.bg ?? "#333", SHOWS[show]?.fg);

const sleepGuide: Guide = {
  summary:
    "Sleep is not downtime for the brain: it is when the day's memories are replayed, stabilised and integrated. Deep slow-wave sleep early in the night replays hippocampal memories and hands them to the cortex, while REM later in the night links new memories to old ones and strips emotional charge. Cutting sleep short disproportionately removes REM, and pulling an all-nighter reduces the hippocampus's ability to form new memories by roughly 40%. The practical advice is boring and effective: consistent timing, darkness, cool rooms and no alcohol close to bed.",
  key_ideas: [
    { title: "Slow-wave sleep replays the day", detail: "Sharp-wave ripples and sleep spindles coordinate the hippocampus and cortex, moving memories into long-term storage." },
    { title: "REM sleep builds connections", detail: "REM blends new information with existing knowledge, which is why insight and creative problem solving improve after sleep." },
    { title: "Sleep before learning matters too", detail: "A sleep-deprived hippocampus forms about 40% fewer new memories, so sleep prepares the brain to learn as well as to keep." },
    { title: "The last hours are mostly REM", detail: "Sleeping six hours instead of eight can cut REM by 60–90% because REM dominates the final cycles." },
    { title: "Emotional overnight therapy", detail: "REM is the only time noradrenaline is near zero, letting the brain reprocess difficult memories with less emotional charge." },
  ],
  glossary: [
    { term: "Sleep spindle", definition: "A 1–2 second burst of 11–16 Hz brain activity during NREM stage 2, linked to memory transfer." },
    { term: "Hippocampus", definition: "A seahorse-shaped structure that acts as short-term storage for new episodic memories." },
    { term: "Consolidation", definition: "The process of stabilising a fragile new memory into a durable long-term one." },
    { term: "Noradrenaline", definition: "A stress-related neurotransmitter that is almost absent during REM sleep." },
  ],
  takeaways: [
    "Study, then sleep: a full night after learning is the cheapest memory boost there is.",
    "Protect the last two hours of sleep; that is where most of your REM lives.",
    "Keep wake time fixed, even on weekends.",
    "Alcohol fragments sleep and suppresses REM, even when it helps you fall asleep.",
  ],
};

export const genericGuide = (topic: string): Guide => ({
  summary: `A wide-ranging conversation about ${topic}: where the idea came from, the evidence behind it, and how to put it to work. The guest separates the robust findings from the hype and closes with concrete advice.`,
  key_ideas: [
    { title: `The core mechanism of ${topic}`, detail: "Explained from first principles with a memorable analogy." },
    { title: "What the evidence actually says", detail: "Two landmark studies, their limits, and what replicated." },
    { title: "Common misconceptions", detail: "Three popular claims that turn out to be wrong or overstated." },
    { title: "Putting it into practice", detail: "A short protocol with numbers you can use this week." },
  ],
  glossary: [
    { term: "Base rate", definition: "How often something happens in general, before considering specifics." },
    { term: "Effect size", definition: "How large a difference is, as opposed to whether it is statistically detectable." },
  ],
  takeaways: ["Start small and measure.", "Prefer mechanisms to anecdotes.", "Revisit the idea in a week to make it stick."],
});

export const episodes: MEpisode[] = [
  {
    id: 1, source: "spotify", title: "How Sleep Consolidates Memory", show_name: "The Brain Hour", image_url: art("The Brain Hour"),
    duration_s: 7920, release_date: dateAgo(12), listened: "played", subject_id: 1,
    description: "Why the brain needs sleep to learn, what happens in each sleep stage, and a practical protocol for better nights.",
    topics: ["sleep", "memory", "REM", "hippocampus"], guide: sleepGuide, url: "https://open.spotify.com/", added_at: daysAgo(2),
  },
  {
    id: 2, source: "spotify", title: "Dopamine, Motivation and the Reward Prediction Error", show_name: "The Brain Hour", image_url: art("The Brain Hour"),
    duration_s: 6480, release_date: dateAgo(26), listened: "played", subject_id: 1,
    description: "Dopamine is not the pleasure molecule. It is the 'more than expected' molecule.",
    topics: ["dopamine", "motivation", "learning"], guide: genericGuide("dopamine and motivation"), url: "https://open.spotify.com/", added_at: daysAgo(9),
  },
  {
    id: 3, source: "spotify", title: "The Neuroscience of Habit Formation", show_name: "Mind Matters Radio", image_url: art("Mind Matters Radio"),
    duration_s: 3420, release_date: dateAgo(3), listened: "in_progress", subject_id: null,
    description: "Cue, routine, reward, and the basal ganglia circuits that make behaviour automatic.",
    topics: [], guide: null, url: "https://open.spotify.com/", added_at: daysAgo(0, 5),
  },
  {
    id: 4, source: "spotify", title: "Costco: The Membership Machine", show_name: "Founders' Table", image_url: art("Founders' Table"),
    duration_s: 11400, release_date: dateAgo(18), listened: "played", subject_id: 2,
    description: "How a warehouse with 4,000 SKUs built one of the strongest moats in retail.",
    topics: ["retail", "membership", "moats"], guide: genericGuide("membership economics"), url: "https://open.spotify.com/", added_at: daysAgo(6),
  },
  {
    id: 5, source: "spotify", title: "Pricing Power and the Seven Moats", show_name: "Founders' Table", image_url: art("Founders' Table"),
    duration_s: 5100, release_date: dateAgo(5), listened: "played", subject_id: null,
    description: "Scale economies, network effects, counter-positioning and the rest.",
    topics: [], guide: null, url: "https://open.spotify.com/", added_at: daysAgo(1),
  },
  {
    id: 6, source: "spotify", title: "1177 BC: When Civilisation Collapsed", show_name: "Deep Past", image_url: art("Deep Past"),
    duration_s: 14820, release_date: dateAgo(44), listened: "played", subject_id: 3,
    description: "Drought, earthquakes, the Sea Peoples and a tightly coupled trade network.",
    topics: ["bronze age", "collapse", "trade"], guide: genericGuide("the Bronze Age collapse"), url: "https://open.spotify.com/", added_at: daysAgo(14),
  },
  {
    id: 7, source: "spotify", title: "Rome's Crisis of the Third Century", show_name: "Deep Past", image_url: art("Deep Past"),
    duration_s: 12600, release_date: dateAgo(8), listened: "played", subject_id: 3,
    description: "Fifty years, twenty-six emperors, and an empire that should have fallen but didn't.",
    topics: [], guide: null, url: "https://open.spotify.com/", added_at: daysAgo(0, 2),
  },
  {
    id: 8, source: "spotify", title: "Zone 2 Training, Explained", show_name: "Long Game Health", image_url: art("Long Game Health"),
    duration_s: 4980, release_date: dateAgo(15), listened: "played", subject_id: 4,
    description: "Mitochondria, lactate and why easy cardio is the foundation of fitness.",
    topics: ["cardio", "mitochondria"], guide: genericGuide("zone 2 training"), url: "https://open.spotify.com/", added_at: daysAgo(4),
  },
  {
    id: 9, source: "spotify", title: "What Fasting Really Does", show_name: "Long Game Health", image_url: art("Long Game Health"),
    duration_s: 4200, release_date: dateAgo(2), listened: "in_progress", subject_id: null,
    description: "Autophagy, insulin and the difference between time-restricted eating and caloric restriction.",
    topics: [], guide: null, url: "https://open.spotify.com/", added_at: daysAgo(0, 8),
  },
  {
    id: 10, source: "youtube", title: "Attention Is All You Need, Explained", show_name: "Signal & Noise", image_url: art("Signal & Noise"),
    duration_s: 3720, release_date: dateAgo(30), listened: "unknown", subject_id: null,
    description: "A walk through the transformer paper.", topics: [], guide: null,
    url: "https://www.youtube.com/watch?v=dQw4w9WgXcQ", added_at: daysAgo(3), quiz_failed: true,
  },
];

let qid = 1;
const mcq = (episode_id: number, tier: Tier, concept: string, prompt: string, choices: string[], answer_index: number, explanation: string, quote: string, timestamp_s: number): MQuestion => ({
  id: qid++, episode_id, type: "mcq", tier, concept, prompt, choices, answer_index, answer_text: choices[answer_index],
  key_points: [], explanation, quote, timestamp_s,
});
const short = (episode_id: number, tier: Tier, concept: string, prompt: string, answer_text: string, key_points: string[], explanation: string, quote: string, timestamp_s: number): MQuestion => ({
  id: qid++, episode_id, type: "short", tier, concept, prompt, choices: null, answer_index: null, answer_text,
  key_points, explanation, quote, timestamp_s,
});

export const questions: MQuestion[] = [
  // Episode 1: sleep
  mcq(1, "core", "Function of slow-wave sleep", "According to the episode, what is the main memory job of deep slow-wave sleep?",
    ["Erasing unimportant memories", "Moving memories from the hippocampus to the cortex", "Generating vivid dreams", "Lowering heart rate for recovery"], 1,
    "Slow-wave sleep coordinates the hippocampus and cortex so that fragile new memories are transferred into long-term cortical storage.",
    "Think of the hippocampus as a USB stick. Deep sleep is when you hit 'save' and move the files to the hard drive.", 1420),
  mcq(1, "detail", "Effect of sleep deprivation on learning", "How much did an all-nighter reduce the ability to form new memories in the study discussed?",
    ["About 10%", "About 25%", "About 40%", "About 75%"], 2,
    "Participants who were sleep deprived showed roughly a 40% deficit in forming new memories compared to the rested group.",
    "The sleep-deprived group had a 40% deficit in the ability to make new memories. That's the difference between acing an exam and failing it.", 2310),
  short(1, "core", "Why REM matters", "In your own words: what does REM sleep do for memories that deep sleep does not?",
    "REM integrates new memories with existing knowledge, forming new associations, which supports insight and creativity. It also reprocesses emotional memories.",
    ["Links new information to old knowledge", "Supports creativity / insight", "Strips the emotional charge from memories"],
    "Deep sleep stabilises individual memories; REM connects them into networks and reduces their emotional intensity.",
    "Deep sleep is about the individual files. REM is about building the web between them.", 3105),
  mcq(1, "detail", "REM loss from short sleep", "Why does cutting sleep from 8 to 6 hours remove so much REM?",
    ["REM only happens after midnight", "REM dominates the final sleep cycles of the night", "Caffeine blocks REM", "The body skips REM when tired"], 1,
    "The ratio of NREM to REM shifts across the night, so the final cycles are REM-heavy. Cutting the end of the night removes most of the REM.",
    "Lose the last two hours and you might lose 60 to 90 percent of your REM sleep.", 3980),
  mcq(1, "deep", "Applying sleep to study", "You have an exam on Friday. Based on the episode, what is the best plan?",
    ["Pull an all-nighter Thursday to review everything", "Study in spaced sessions and sleep a full night after each", "Study only on Thursday, then sleep 10 hours", "Sleep less during the week to free up study time"], 1,
    "Sleep after each study session consolidates that session's learning; spacing plus sleep beats cramming.",
    "Every night of sleep after learning is another round of consolidation. Cramming throws that away.", 5520),
  mcq(1, "detail", "Sleep spindles", "What frequency band does the guest give for sleep spindles?",
    ["1–4 Hz", "4–8 Hz", "11–16 Hz", "30–80 Hz"], 2,
    "Sleep spindles are short bursts in the sigma band, roughly 11 to 16 Hz, during stage 2 NREM.",
    "These spindles, eleven to sixteen cycles a second, are like the bursts of a modem transferring data.", 1860),
  short(1, "deep", "Alcohol and sleep", "Why does the guest say alcohol is a poor sleep aid even though it makes you drowsy?",
    "Alcohol is a sedative, not sleep: it fragments sleep with many brief awakenings and suppresses REM, so memory and emotional processing suffer.",
    ["Sedation is not natural sleep", "Fragments sleep with awakenings", "Suppresses REM"],
    "Sedation knocks out the cortex but doesn't produce the natural architecture of sleep. Alcohol also blocks REM.",
    "Alcohol is a sedative. Sedation is not sleep. And it's one of the most powerful suppressors of REM we know.", 6240),
  mcq(1, "core", "Emotional processing", "What makes REM uniquely suited to processing emotional memories?",
    ["High cortisol levels", "Near-absence of noradrenaline", "Increased body temperature", "Activation of the immune system"], 1,
    "REM is the only time the brain is almost completely free of noradrenaline, so emotional memories can be reprocessed in a calm neurochemical state.",
    "It's the only time during the 24 hours when your brain is devoid of noradrenaline, the anxiety chemical.", 4410),
  mcq(1, "detail", "Room temperature", "What bedroom temperature does the guest recommend?",
    ["Around 15°C / 60°F", "Around 18°C / 65°F", "Around 21°C / 70°F", "Around 24°C / 75°F"], 1,
    "Core body temperature needs to drop about 1°C to initiate sleep; a room around 18°C (65°F) helps.",
    "Somewhere around 65 degrees Fahrenheit, 18 Celsius, is the sweet spot for most people.", 7020),
  short(1, "core", "Hippocampus role", "What role does the hippocampus play in learning, according to the episode?",
    "It is short-term storage for new episodic memories, with limited capacity, which sleep clears by transferring memories to the cortex.",
    ["Short-term store for new memories", "Limited capacity", "Sleep clears it for the next day"],
    "The hippocampus is described as an inbox that fills during the day and is emptied overnight.",
    "The hippocampus is like an informational inbox. Sleep clears the inbox so you can learn again tomorrow.", 980),
  // Episode 2: dopamine
  mcq(2, "core", "Reward prediction error", "Dopamine neurons fire most strongly when a reward is…",
    ["Exactly as expected", "Better than expected", "Absent", "Delayed by a few seconds"], 1,
    "Dopamine encodes the difference between expected and received reward, firing above baseline for surprises.",
    "Dopamine isn't about pleasure. It's about 'better than expected'.", 840),
  mcq(2, "detail", "Baseline", "What happens to dopamine when an expected reward doesn't arrive?",
    ["It stays at baseline", "It spikes", "It dips below baseline", "It doubles the next day"], 2,
    "A negative prediction error shows up as a dip below baseline firing.", "When the reward you expected doesn't come, dopamine drops below baseline.", 1730),
  short(2, "deep", "Intermittent rewards", "Why do intermittent rewards keep people motivated longer than predictable ones?",
    "Unpredictable rewards keep producing prediction errors, so dopamine stays responsive instead of adapting away.",
    ["Prediction errors persist", "Predictable rewards get 'priced in'"],
    "Once a reward is fully predicted, dopamine stops responding to it; variability keeps the signal alive.",
    "The slot machine works because you can never fully predict it.", 3300),
  mcq(2, "detail", "Wolfram Schultz", "Which animal did the classic reward-prediction experiments use?",
    ["Rats", "Monkeys", "Pigeons", "Zebrafish"], 1,
    "Schultz recorded from dopamine neurons in monkeys receiving juice after a cue.", "Schultz had monkeys, a light, and a drop of juice.", 2210),
  // Episode 4: Costco
  mcq(4, "core", "Profit source", "Where does most of Costco's operating profit come from?",
    ["Product markups", "Membership fees", "Gas stations", "Rotisserie chicken"], 1,
    "Membership fees are close to pure profit and roughly equal Costco's operating income.", "The membership fee basically is the profit.", 2600),
  mcq(4, "detail", "SKU count", "Roughly how many SKUs does a typical Costco warehouse carry?",
    ["About 4,000", "About 15,000", "About 40,000", "About 120,000"], 0,
    "A limited assortment of about 4,000 items gives Costco huge volume per item and negotiating power.", "Walmart has a hundred thousand plus. Costco? Around four thousand.", 3900),
  mcq(4, "detail", "Markup cap", "What is Costco's famous cap on markups for most items?",
    ["5%", "14–15%", "25%", "35%"], 1,
    "Founder Jim Sinegal capped markups around 14–15% for branded goods.", "Fourteen percent, fifteen for Kirkland. Never more.", 5100),
  short(4, "deep", "Flywheel", "Explain Costco's flywheel in one or two sentences.",
    "Low prices drive membership and renewals; more members mean more volume and buying power, which allows even lower prices.",
    ["Low prices → members", "Volume → buying power", "Buying power → lower prices"],
    "Each part reinforces the others, which is why competitors struggle to copy just one piece.", "It's a flywheel. Every turn makes the next turn easier.", 8800),
  // Episode 6: Bronze Age
  mcq(6, "core", "Systems collapse", "What is the host's main argument for why the Late Bronze Age collapsed?",
    ["A single invasion by the Sea Peoples", "A 'perfect storm' of interconnected shocks", "A plague", "A volcanic eruption"], 1,
    "Drought, earthquakes, migration and trade disruption hit a tightly coupled system at once.", "No one cause. A perfect storm hitting a globalised system.", 1500),
  mcq(6, "detail", "Date", "Which year is used as shorthand for the collapse?",
    ["1550 BC", "1323 BC", "1177 BC", "753 BC"], 2,
    "1177 BC marks the second Sea Peoples invasion of Egypt under Ramesses III.", "Eleven seventy-seven BC: Ramesses III fights the Sea Peoples.", 600),
  mcq(6, "detail", "Tin", "Why was tin trade so strategically important?",
    ["It was used as currency", "Bronze requires tin, which was rare", "It preserved food", "It was used in shipbuilding"], 1,
    "Bronze is copper plus tin, and tin came from very few distant sources.", "No tin, no bronze. No bronze, no Bronze Age.", 4200),
  short(6, "deep", "Modern parallels", "What lesson does the host draw for today's globalised economy?",
    "Highly interconnected systems are efficient but fragile: a shock in one place can cascade through the whole network.",
    ["Interdependence creates fragility", "Cascading failure"], "The collapse is framed as a warning about tightly coupled systems.",
    "Sound familiar? Supply chains, interdependence, and nobody with a plan B.", 13100),
  // Episode 8: Zone 2
  mcq(8, "core", "Definition", "How does the guest define zone 2 in practical terms?",
    ["The highest pace you can hold for 20 minutes", "The highest effort where you can still hold a conversation", "Any exercise under 120 bpm", "Interval training at 90% max heart rate"], 1,
    "Zone 2 is the top of easy effort: you can talk in full sentences but would rather not.", "If you can talk but you'd rather not, you're in zone 2.", 900),
  mcq(8, "detail", "Lactate", "What blood lactate level marks the top of zone 2?",
    ["About 0.5 mmol/L", "About 2 mmol/L", "About 4 mmol/L", "About 8 mmol/L"], 1,
    "Zone 2 is typically defined as the highest effort holding lactate under about 2 mmol/L.", "Under two millimolar. That's the line.", 2100),
  short(8, "deep", "Why easy cardio", "Why does easy cardio improve performance at higher intensities?",
    "It builds mitochondrial density and fat-oxidation capacity, so you clear lactate better and the aerobic base supports harder efforts.",
    ["More mitochondria", "Better lactate clearance", "Aerobic base"], "A bigger aerobic engine raises the ceiling for everything above it.",
    "Zone 2 is the foundation. Build the base and the peak gets higher.", 3600),
];

export const nextQuestionId = () => qid++;

const transcriptLines: Record<number, string[]> = {
  1: [
    "Welcome back to The Brain Hour. Today we're talking about one of the most underrated tools for learning: sleep.",
    "The hippocampus is like an informational inbox. Sleep clears the inbox so you can learn again tomorrow.",
    "In the first half of the night you get most of your deep, slow-wave sleep.",
    "Think of the hippocampus as a USB stick. Deep sleep is when you hit save and move the files to the hard drive.",
    "These spindles, eleven to sixteen cycles a second, are like the bursts of a modem transferring data.",
    "The sleep-deprived group had a 40% deficit in the ability to make new memories.",
    "Deep sleep is about the individual files. REM is about building the web between them.",
    "Lose the last two hours and you might lose 60 to 90 percent of your REM sleep.",
    "It's the only time during the 24 hours when your brain is devoid of noradrenaline, the anxiety chemical.",
    "Every night of sleep after learning is another round of consolidation. Cramming throws that away.",
    "Alcohol is a sedative. Sedation is not sleep.",
    "Somewhere around 65 degrees Fahrenheit, 18 Celsius, is the sweet spot for most people.",
    "Regularity is king. Go to bed and wake up at the same time, weekday or weekend.",
  ],
};

export function transcriptFor(ep: MEpisode) {
  const lines = transcriptLines[ep.id] ?? [
    `This is ${ep.show_name}, and today: ${ep.title}.`,
    "Let's start with the basics and build up from there.",
    "The research here is more interesting than the headlines suggest.",
    "Here's the part most people get wrong.",
    "So what should you actually do with this?",
    "Let me give you a concrete example.",
  ];
  const segs: { start: number; text: string }[] = [];
  const step = 45;
  for (let t = 0, i = 0; t < ep.duration_s; t += step, i++) segs.push({ start: t, text: lines[i % lines.length] });
  return segs;
}

export const seededActivity = () => {
  const out: { date: string; answers: number }[] = [];
  let s = 7;
  const rnd = () => ((s = (s * 9301 + 49297) % 233280) / 233280);
  for (let d = 83; d >= 0; d--) {
    const r = rnd();
    const weekend = new Date(Date.now() - d * 864e5).getDay() % 6 === 0;
    const n = r < (weekend ? 0.45 : 0.25) ? 0 : Math.round(r * (d < 30 ? 38 : 22));
    out.push({ date: dateAgo(d), answers: n });
  }
  return out;
};

export { daysAgo, dateAgo };
