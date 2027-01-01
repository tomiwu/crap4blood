// Sandcastle loop: implement -> review -> check -> PR -> squash-merge when CI is green.
// Adapted from tomiwu/klawe-melodie and tomiwu/streamdeck-status, for tomiwu/crap4blood.
//
// For each iteration, the host does these steps:
//   1. Select the open issue with the "Sandcastle" label that has no open
//      "Blocked by #N" issue. Take the highest priority label, then the lowest number.
//   2. Create a sandbox on the branch "sandcastle/issue-<N>-<time>".
//   3. Run the implementer agent, then the reviewer agent.
//   4. Run the checks from .sandcastle/checks.json in the sandbox.
//   5. If a check fails, run the fixer agent. Retry up to MAX_FIX_ATTEMPTS.
//   6. Push the branch, open a PR, wait for CI. Owner rule 2026-12-06 21:22 Europe/Warsaw:
//      auto-merge every PR once CI is green (default AUTO_MERGE=1). Use
//      `gh pr merge --squash --delete-branch --match-head-commit <sha>` and `gh pr update-branch` when behind.
//      AUTO_MERGE=0 still posts pr_ready and waits. Never bypass branch protection.
// See the policy block at the end of this file (idle polling, webhook events).
// The agents run on the local machine only (Claude Code, then the Cursor CLI). Do not use cloud agents.
//
// Loop policy (tomiwu 2026-11-13, review of the Lydia Hallie talk; helpers in loop-policy.mts):
//  1. A Claude limit ("resets 6:30pm (UTC)"): skip the other Claude models (one shared limit),
//     pause until the parsed reset on the wall clock (a suspended box does not freeze the wait).
//  2. The host runs the checks after each agent phase.
//  3. idleTimeoutSeconds 1800 for every agent run.
//  4. Optional early host check after the implementer, before the reviewer: "earlyHostCheck" in
//     .sandcastle/checks.json (for example a cross-compile that the sandbox image cannot run).
//  6. Short prompts: only facts that the code does not show; inline issue limit 15 KB.
//  7. The reviewer checks the acceptance criteria first and lists bugs. REVIEW_MODEL.
//  8. ## Verification = the command and the pasted tail of its real output; before/after numbers.
//  9. Effort per phase (EFFORT_<PHASE>; a format/lint-only fixer uses low).
//  Status file STATUS_FILE (JSON: phase, model, issue, startedAt, lastOutputAt).
// 10. Cursor CLI (local `agent` only, never Cursor cloud agents). Blueprint v0.4 (owner rule, 2026-12-11):
//     Claude Code stays the primary agent. A Claude limit changes to the Cursor CLI fallback chain
//     until the reset: gemini-4-hydrogen-medium, gpt-6-luna-medium, claude-haiku-5-5-medium, then the
//     stronger set gemini-4-neon-medium, gpt-6.1-sol-medium, claude-sonnet-5-5-high,
//     claude-opus-5-5-medium. CURSOR_MODELS (comma list) overrides the chain. The reviewer uses a
//     different allowed model (CURSOR_REVIEW_MODEL, default gpt-6-luna-medium; Hydrogen when the
//     author is Luna). Never Composer 2.5 or Grok 4.7, except for the Cursor reviewer below. No -fast model.
//     Owner rule 2027-01-01: REVIEW_AGENT=cursor always uses REVIEW_CURSOR_MODELS for the reviewer.
//     Only that reviewer can use grok-* models. REVIEW_AGENT=claude keeps the review behavior above. AGENT_PRIMARY=cursor (not the
//     normal mode) makes the Cursor chain the only agent. The key must be a CURSOR_API_KEY line in
//     .sandcastle/.env (gitignored). CURSOR_FALLBACK=0 turns the CLI off.
//     The host checks run after each phase of the Cursor CLI.
//
// Usage:
//   MAX_ITERATIONS=10 npx tsx .sandcastle/main.mts
//   DRY_RUN=1 npx tsx .sandcastle/main.mts      (print the next issue, run no agent)
//   SKIP_ISSUES=12,14 npx tsx .sandcastle/main.mts

import * as sandcastle from "@ai-hero/sandcastle";
import { podman } from "@ai-hero/sandcastle/sandboxes/podman";
import { execFileSync, spawnSync } from "node:child_process";
import { createHmac } from "node:crypto";
import { mkdirSync, readdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { join } from "node:path";
import {
  agentBeforePhase,
  availableCursorModels,
  cached,
  CLAUDE_LIMIT,
  cursorReviewCandidates,
  effortFor,
  isClaudeLabel,
  isDisallowedCursorModel,
  limitWait,
  modelOfLabel,
  nextAgentAfterStall,
  parseCursorModels,
  phaseOfName,
  reviewAgent,
  runReviewModels,
  sleepUntil,
  writeStatus,
} from "./loop-policy.mts";
import { installRedactedConsole, redact, redactLogDir } from "./redact.mts";

// Blueprint A3.4: remove secret values from every loop log line.
installRedactedConsole();

const MAX_ITERATIONS = Number(process.env.MAX_ITERATIONS ?? "10");
const MAX_FIX_ATTEMPTS = Number(process.env.MAX_FIX_ATTEMPTS ?? "3");
const CLAUDE_MODEL = process.env.CLAUDE_MODEL ?? "claude-sonnet-5-5";
const AUTO_MERGE = process.env.AUTO_MERGE !== "0"; // Owner rule 2026-12-06: merge when required checks are green. AUTO_MERGE=0 waits.
const BASE_BRANCH = process.env.BASE_BRANCH ?? "main";
// Optional second Claude model. A Claude limit skips it (the limit is shared).
const CLAUDE_FALLBACK_MODEL = process.env.CLAUDE_FALLBACK_MODEL ?? "";
const REVIEW_MODEL = process.env.REVIEW_MODEL ?? "claude-opus-5-5";
if (REVIEW_MODEL === CLAUDE_MODEL)
  throw new Error("REVIEW_MODEL must be different from CLAUDE_MODEL");
const PAUSE_MINUTES = Number(process.env.PAUSE_MINUTES ?? "30");
const MAX_PAUSES = Number(process.env.MAX_PAUSES ?? "12");
const LIMIT_MAX_HOURS = Number(process.env.LIMIT_MAX_HOURS ?? "6");
// Cursor CLI fallback (rule 10). Local CLI only, never Cursor cloud agents.
// Blueprint v0.4 fallback order. Real ids from `agent --list-models` (2026-12-11).
const CURSOR_DEFAULT_MODELS = [
  "gemini-4-hydrogen-medium",
  "gpt-6-luna-medium",
  "claude-haiku-5-5-medium",
  "gemini-4-neon-medium",
  "gpt-6.1-sol-medium",
  "claude-sonnet-5-5-high",
  "claude-opus-5-5-medium",
];
const CURSOR_MODELS = (
  process.env.CURSOR_MODELS ??
  process.env.CURSOR_MODEL ??
  CURSOR_DEFAULT_MODELS.join(",")
)
  .split(",")
  .map((m) => m.trim())
  .filter(Boolean);
if (!CURSOR_MODELS.length || CURSOR_MODELS.some(isDisallowedCursorModel))
  throw new Error(
    `Cursor fallback models must be allowed ids (no Composer 2.5, no Grok, no -fast): ${CURSOR_MODELS.join(",")}`,
  );
const CURSOR_MODEL = CURSOR_MODELS[0];

// Project-specific settings. Edit .sandcastle/checks.json, not this file.
interface Config {
  setup: string;
  checks: [string, string][];
  earlyHostCheck?: string;
}
const CONFIG: Config = JSON.parse(
  readFileSync(".sandcastle/checks.json", "utf8"),
);
const CHECK_NAMES = CONFIG.checks.map(([, cmd]) => `\`${cmd}\``).join(", ");

type RunOptions = Omit<Parameters<sandcastle.Sandbox["run"]>[0], "agent">;

const STALL =
  /usage limit|rate limit|limit reached|hit your (?:[\w-]+ )?limit|quota|credit balance|overloaded|not logged in|authentication required/i;
const CONTAINER_BROKEN =
  /crun: error|OCI runtime|no such container|container .* is not running|ExecError: Command failed \(exit 127\)/i;
const MODELS = [
  CLAUDE_MODEL,
  ...(CLAUDE_FALLBACK_MODEL && CLAUDE_FALLBACK_MODEL !== CLAUDE_MODEL
    ? [CLAUDE_FALLBACK_MODEL]
    : []),
];
// Sandcastle copies only the keys of .sandcastle/.env into the sandbox (the value can come from the
// env). Thus the Cursor CLI can authenticate only when the file has the key. Never log the value.
function cursorKeyReady(): boolean {
  if (process.env.CURSOR_FALLBACK === "0") return false;
  let line = "";
  try {
    line =
      readFileSync(".sandcastle/.env", "utf8")
        .split("\n")
        .find((l) => /^\s*CURSOR_API_KEY\s*=/.test(l)) ?? "";
  } catch {
    return false;
  }
  if (!line) return false;
  const value = line.replace(/^[^=]*=/, "").trim().replace(/^["']|["']$/g, "");
  return value.length > 0 || Boolean(process.env.CURSOR_API_KEY);
}
const CURSOR_READY = cursorKeyReady();

const REVIEW_AGENT = reviewAgent();

function loadReviewModels(): string[] {
  const candidates = cursorReviewCandidates();
  let key = "";
  try {
    const line = readFileSync(".sandcastle/.env", "utf8")
      .split("\n")
      .find((l) => /^\s*CURSOR_API_KEY\s*=/.test(l));
    // Sandcastle passes the key to the sandbox only when .sandcastle/.env has the key.
    if (line)
      key =
        line.replace(/^[^=]*=/, "").trim().replace(/^(["'])(.*)\1$/, "$2") ||
        process.env.CURSOR_API_KEY ||
        "";
  } catch {
    key = "";
  }
  if (!key)
    throw new Error(
      "REVIEW_AGENT=cursor needs CURSOR_API_KEY in .sandcastle/.env. Add the key and start the loop again.",
    );
  // main.mts runs on the host. Read the model list one time per loop run.
  const result = spawnSync("agent", ["--list-models"], {
    encoding: "utf8",
    env: { ...process.env, CURSOR_API_KEY: key, NO_COLOR: "1" },
    stdio: ["ignore", "pipe", "pipe"],
    timeout: 60_000,
    maxBuffer: 8 * 1024 * 1024,
  });
  if (result.error || result.status !== 0)
    throw new Error(
      `Cannot read the Cursor model list with agent --list-models on the host (exit ${result.status ?? "none"}${result.error ? ": " + result.error.message : ""}).`,
    );
  const available = parseCursorModels(result.stdout);
  if (!available.size)
    throw new Error("Cannot read any model id from the output of agent --list-models on the host.");
  const { models, skipped } = availableCursorModels(candidates, available);
  for (const id of skipped)
    console.log(`Review model ${id} is not in agent --list-models. Skip it.`);
  console.log(`Reviewer chain: ${models.map((id) => "Cursor CLI (" + id + ")").join(" -> ")}`);
  return models;
}

const REVIEW_CURSOR_MODELS = REVIEW_AGENT === "cursor" ? cached(loadReviewModels)() : [];
// AGENT_PRIMARY=cursor (owner rule, 2026-12-06): the Cursor CLI is the only agent.
// Claude stays out (subscription limit). The reviewer uses CURSOR_REVIEW_MODEL.
const CURSOR_ONLY = process.env.AGENT_PRIMARY === "cursor" && CURSOR_READY;
const CURSOR_REVIEW_DEFAULT = process.env.CURSOR_REVIEW_MODEL ?? "gpt-6-luna-medium";
if (isDisallowedCursorModel(CURSOR_REVIEW_DEFAULT))
  throw new Error(`Cursor review model is not allowed: ${CURSOR_REVIEW_DEFAULT}`);
// The reviewer is a different model than the author.
const cursorReviewModel = (author: string) =>
  CURSOR_REVIEW_DEFAULT !== author ? CURSOR_REVIEW_DEFAULT : "gemini-4-hydrogen-medium";
if (process.env.AGENT_PRIMARY === "cursor" && !CURSOR_READY)
  throw new Error("AGENT_PRIMARY=cursor needs CURSOR_API_KEY in .sandcastle/.env and CURSOR_FALLBACK not 0.");
const CURSOR_LABELS = CURSOR_MODELS.map((m) => `Cursor CLI (${m})`);
const LABELS = CURSOR_ONLY
  ? CURSOR_LABELS
  : [
      ...MODELS.map((m) => `Claude Code (${m})`),
      ...(CURSOR_READY ? CURSOR_LABELS : []),
    ];
const agentChainMessage =
  CURSOR_ONLY
    ? `Agent chain: Cursor CLI only: ${LABELS.join(" -> ")}. Review: ${CURSOR_REVIEW_DEFAULT} (or ${cursorReviewModel(CURSOR_REVIEW_DEFAULT)} when the author is ${CURSOR_REVIEW_DEFAULT}).`
    : CURSOR_READY
      ? `Agent chain: ${LABELS.join(" -> ")}. A Claude limit changes to the Cursor CLI until the reset. Cursor review: ${CURSOR_REVIEW_DEFAULT} (or ${cursorReviewModel(CURSOR_REVIEW_DEFAULT)} when the author is ${CURSOR_REVIEW_DEFAULT}).`
      : `Agent chain: ${LABELS.join(" -> ")}. Cursor CLI fallback is off (no CURSOR_API_KEY in .sandcastle/.env, or CURSOR_FALLBACK=0).`
;
console.log(
  REVIEW_AGENT === "cursor"
    ? "Agent chain: " + LABELS.join(" -> ") + ". Review: Cursor CLI (" + REVIEW_CURSOR_MODELS[0] + ")."
    : agentChainMessage,
);
let agentIndex = 0;
// Wall-clock time (ms) when the Claude limit resets. Undefined: Claude has no known limit.
let claudeResetAtMs: number | undefined;
let pauses = 0;
let currentIssue: number | null = null;
const PROJECT_NAME =
  process.env.PROJECT ?? process.cwd().split("/").pop() ?? "project";
const STATUS_FILE =
  process.env.STATUS_FILE ?? `/workspace/crap4blood-state/crap4blood-loop.status.json`;

function newestLog(name?: string): string | undefined {
  try {
    const dir = ".sandcastle/logs";
    return readdirSync(dir)
      .filter((f) => name && f.endsWith(`-${name}.log`))
      .map((f) => join(dir, f))
      .sort((a, b) => statSync(b).mtimeMs - statSync(a).mtimeMs)[0];
  } catch {
    return undefined;
  }
}

function logTail(name?: string): string {
  const f = newestLog(name);
  try {
    return f ? readFileSync(f, "utf8").slice(-4000) : "";
  } catch {
    return "";
  }
}

// Position in the newest log of a phase. A retry in the same sandbox appends to the same log, so the
// stall check reads only the text after this position (not an old limit message of the last agent).
// A different (new) log file is read from the start.
interface LogMark { file?: string; size: number }
function logMark(name: string): LogMark {
  const file = newestLog(name);
  try {
    return { file, size: file ? statSync(file).size : 0 };
  } catch {
    return { file, size: 0 };
  }
}
function logTailSince(name: string, mark: LogMark): string {
  const f = newestLog(name);
  try {
    if (!f) return "";
    const buf = readFileSync(f);
    const from = f === mark.file && mark.size <= buf.length ? mark.size : 0;
    return buf.subarray(from).toString("utf8").slice(-4000);
  } catch {
    return "";
  }
}

function saveStatus(
  phase: string,
  note: string,
  startedAt: string,
  lastOutputAt: string | null,
  label = LABELS[agentIndex],
): void {
  writeStatus(STATUS_FILE, {
    phase,
    model: modelOfLabel(label),
    agent: label,
    issue: currentIssue,
    startedAt,
    lastOutputAt,
    pid: process.pid,
    note,
  });
}

const FOREGROUND_CHECKS = `

# Long commands (loop rule, 2026-12-12)

Run every check in the foreground: \`./scripts/precommit.sh\`. Do not start a check in the background. Do not end your turn to wait for a background command or a notification. A check can take 10 minutes or more: give the Bash tool a timeout of 1200000 ms (20 minutes) and wait for its exit. Commit only after the checks pass.
`;

type PromptPhase = RunOptions & { promptFile: string; promptArgs?: Record<string, string> };

// Read the prompt file, substitute {{KEY}} from promptArgs (inline prompts get no substitution),
// and add the foreground-checks rule.
function inlinePrompt({ promptFile, promptArgs, ...rest }: PromptPhase): RunOptions {
  const prompt = Object.entries(promptArgs ?? {}).reduce(
    (text, [key, value]) => text.replaceAll("{{" + key + "}}", String(value)),
    readFileSync(promptFile, "utf8") + FOREGROUND_CHECKS,
  );
  const { promptFile: _file, ...clean } = { promptFile, ...rest } as RunOptions & {
    promptFile?: string;
  };
  return { ...clean, prompt } as RunOptions;
}

// The host writes the issue text (and, for the reviewer, the branch diff) into the sandbox worktree.
// Prompt files are inlined, so no shell expression in them runs. An agent that creates
// .sandcastle/context itself needs a write permission that the deny rules refuse (root cause, 2026-12-14).
function prepareContext(worktreePath: string, issueNumber: string, phase: string, branch: string): void {
  const dir = join(worktreePath, ".sandcastle", "context");
  mkdirSync(dir, { recursive: true });
  writeFileSync(join(dir, ".gitignore"), "*\n");
  const issue = spawnSync(
    "gh",
    ["issue", "view", issueNumber, "--json", "number,title,body,comments", "--jq", "{number, title, body, comments: [.comments[].body]}"],
    { encoding: "utf8", maxBuffer: 16 * 1024 * 1024 },
  );
  if (issue.status !== 0 || !issue.stdout.trim()) {
    throw new Error("Cannot read issue #" + issueNumber + " on the host: " + (issue.stderr ?? "").slice(0, 200));
  }
  writeFileSync(join(dir, "issue.json"), redact(issue.stdout));
  if (phase === "reviewer") {
    const diff = spawnSync("git", ["-C", worktreePath, "diff", "origin/" + BASE_BRANCH + "..." + branch], {
      encoding: "utf8",
      maxBuffer: 64 * 1024 * 1024,
    });
    writeFileSync(join(dir, "review-diff.patch"), redact(diff.stdout ?? ""));
  }
}

const MODEL_NOT_AVAILABLE =
  /not included in your (?:weekly )?usage|ActionRequiredError|model not found|invalid model|unknown model/i;

// Dedicated Cursor review (owner rule 2027-01-01). A review failure does not change the
// implementer chain and does not set the Claude limit time.
async function runCursorReview(
  sandbox: sandcastle.Sandbox,
  runOptions: RunOptions,
  baseSha: string,
) {
  for (;;) {
    const result = await runReviewModels<Awaited<ReturnType<sandcastle.Sandbox["run"]>>>(
      REVIEW_CURSOR_MODELS,
      async (model) => {
        const agentName = "Cursor CLI (" + model + ")";
        const startedAt = new Date().toISOString();
        console.log("Phase reviewer: agent " + agentName + ".");
        saveStatus("reviewer", agentName, startedAt, null, agentName);
        const beat = setInterval(() => {
          const f = newestLog("reviewer");
          try {
            if (f)
              saveStatus(
                "reviewer",
                agentName,
                startedAt,
                new Date(statSync(f).mtimeMs).toISOString(),
                agentName,
              );
          } catch {
            /* next beat */
          }
        }, 30_000);
        const logStart = logMark("reviewer");
        try {
          const value = await sandbox.run({
            idleTimeoutSeconds: 1800,
            ...runOptions,
            agent: sandcastle.cursor(model, {
              env: { LOOP_STOP_GATE: "1", LOOP_PHASE: "reviewer", LOOP_BASE_SHA: baseSha },
            }),
          });
          const runLog = logTailSince("reviewer", logStart);
          if (value.commits.length || !(STALL.test(runLog) || MODEL_NOT_AVAILABLE.test(runLog)))
            return { ok: true as const, value };
          return { ok: false as const, failure: "stall text in the agent log: " + runLog.slice(-300) };
        } catch (error) {
          if (CONTAINER_BROKEN.test(String(error))) throw error;
          return {
            ok: false as const,
            failure: String(error) + " " + logTailSince("reviewer", logStart).slice(-600),
          };
        } finally {
          clearInterval(beat);
        }
      },
      (model, failure, next) => {
        console.log("Cursor CLI (" + model + ") failed or stalled in reviewer: " + failure.slice(0, 300));
        if (next) console.log("Run the review again with Cursor CLI (" + next + ").");
      },
    );
    if (result.ok) return result.value;
    if (pauses >= MAX_PAUSES)
      throw new Error(
        "All Cursor review models failed " + (MAX_PAUSES + 1) + " times. Last error: " + result.failure.slice(0, 300),
      );
    pauses++;
    const until = Date.now() + PAUSE_MINUTES * 60_000;
    console.log(
      "All Cursor review models failed. Pause until " +
        new Date(until).toISOString() +
        " (pause " + pauses + "/" + MAX_PAUSES + ").",
    );
    saveStatus("pause", "All Cursor review models failed", new Date().toISOString(), null, "Cursor CLI (" + REVIEW_CURSOR_MODELS[0] + ")");
    await sleepUntil(until);
  }
}

// Run one agent phase. A stall changes to the next model; a Claude limit skips the other Claude
// models and pauses until the parsed reset time on the wall clock, then retries.
async function runPhase(
  sandbox: sandcastle.Sandbox,
  options: RunOptions & { checkLog?: string },
) {
  const { checkLog = "", ...given } = options;
  // 2026-12-12: #66 and #67 stopped with no commit. The agent started the precommit run in the
  // background, ended its turn to wait for it, and stopped (1 iteration). Tell every agent to run
  // long checks in the foreground.
  const runOptions =
    "promptFile" in given && given.promptFile
      ? inlinePrompt(given as unknown as PromptPhase)
      : given;
  const name = options.name ?? "phase";
  const phaseArgs = (given as { promptArgs?: Record<string, string> }).promptArgs;
  if (phaseArgs?.ISSUE) {
    prepareContext(sandbox.worktreePath, phaseArgs.ISSUE, name, phaseArgs.BRANCH ?? sandbox.branch);
  }
  const baseSha = (await sandbox.exec("git rev-parse HEAD")).stdout.trim();
  if (name === "reviewer" && REVIEW_AGENT === "cursor")
    return runCursorReview(sandbox, runOptions, baseSha);
  for (;;) {
    const back = agentBeforePhase(LABELS, agentIndex, claudeResetAtMs, Date.now());
    if (back !== agentIndex) {
      console.log(
        `The Claude limit reset time has passed. Change from ${LABELS[agentIndex]} back to ${LABELS[back]}.`,
      );
      agentIndex = back;
      claudeResetAtMs = undefined;
    }
    const label = LABELS[agentIndex];
    const onCursor = !isClaudeLabel(label);
    const effort = effortFor(phaseOfName(name, checkLog));
    const model = onCursor
      ? name === "reviewer"
        ? cursorReviewModel(modelOfLabel(label))
        : modelOfLabel(label)
      : name === "reviewer"
        ? REVIEW_MODEL
        : MODELS[agentIndex];
    const env = {
      LOOP_STOP_GATE: "1",
      LOOP_PHASE: name,
      LOOP_BASE_SHA: baseSha,
    };
    const startedAt = new Date().toISOString();
    const agentName = onCursor ? `Cursor CLI (${model})` : `Claude Code (${model})`;
    console.log(`Phase ${name}: agent ${agentName}${onCursor ? "" : `, effort ${effort}`}.`);
    saveStatus(name, `${agentName}, effort ${effort}`, startedAt, null);
    const beat = setInterval(() => {
      const f = newestLog(name);
      try {
        if (f)
          saveStatus(
            name,
            `${agentName}, effort ${effort}`,
            startedAt,
            new Date(statSync(f).mtimeMs).toISOString(),
          );
      } catch {
        /* next beat */
      }
    }, 30_000);
    let failure = "";
    const logStart = logMark(name);
    try {
      const result = await sandbox.run({
        idleTimeoutSeconds: 1800,
        ...runOptions,
        agent: onCursor
          ? sandcastle.cursor(model, { env })
          : sandcastle.claudeCode(model, { effort, env }),
      });
      const runLog = logTailSince(name, logStart);
      if (result.commits.length || !STALL.test(runLog)) return result;
      failure = `stall text in the agent log: ${runLog.slice(-300)}`;
    } catch (error) {
      // A broken container runtime is not a Claude limit. Do not pause and retry in the same
      // sandbox: crash, so that loop_crashed is sent and a restart creates a new sandbox.
      if (CONTAINER_BROKEN.test(`${error}`)) throw error;
      failure = `${error} ${logTailSince(name, logStart).slice(-600)}`;
      // Any error of the Cursor CLI (limit, login, prompt too long for argv) is a stall:
      // the loop then waits for Claude, as before the fallback.
      if (!onCursor && !STALL.test(failure)) throw error;
    } finally {
      clearInterval(beat);
    }
    console.log(`${agentName} stalled in ${name}: ${failure.slice(0, 300)}`);
    if (!onCursor && CLAUDE_LIMIT.test(failure)) {
      const w = limitWait(failure, Date.now(), PAUSE_MINUTES, LIMIT_MAX_HOURS);
      claudeResetAtMs = w.untilMs;
      console.log(
        `Claude limit: Claude is free again at ${new Date(w.untilMs).toISOString()} (${w.reason}).`,
      );
    }
    const next = nextAgentAfterStall(LABELS, agentIndex, failure);
    if (next >= 0) {
      console.log(`Change from ${agentName} to ${LABELS[next]} and run ${name} again.`);
      agentIndex = next;
      continue;
    }
    if (pauses >= MAX_PAUSES)
      throw new Error(
        `All models stalled ${MAX_PAUSES + 1} times. Last error: ${failure.slice(0, 300)}`,
      );
    pauses++;
    // A known Claude reset in the future: wait for it (also after a Cursor failure).
    const w =
      claudeResetAtMs !== undefined && claudeResetAtMs > Date.now()
        ? {
            untilMs: claudeResetAtMs,
            reason: `wait for the Claude limit reset${onCursor ? " (the Cursor CLI also failed)" : ""}`,
          }
        : CLAUDE_LIMIT.test(failure) && !onCursor
          ? limitWait(failure, Date.now(), PAUSE_MINUTES, LIMIT_MAX_HOURS)
          : {
              untilMs: Date.now() + PAUSE_MINUTES * 60_000,
              reason: `fixed pause ${PAUSE_MINUTES} min`,
            };
    console.log(
      `Pause until ${new Date(w.untilMs).toISOString()} on the wall clock (${w.reason}, pause ${pauses}/${MAX_PAUSES}).`,
    );
    saveStatus("pause", w.reason, new Date().toISOString(), null);
    await sleepUntil(w.untilMs);
    agentIndex = 0;
    claudeResetAtMs = undefined;
  }
}

// Optional host check after the implementer (rule 4). Empty: no check.
function earlyHostCheck(worktree: string): { ok: boolean; log: string } {
  if (!CONFIG.earlyHostCheck) return { ok: true, log: "" };
  const r = spawnSync(
    "bash",
    [
      "-c",
      `${CONFIG.earlyHostCheck} 2>&1 | tail -n 120; exit \${PIPESTATUS[0]}`,
    ],
    {
      cwd: worktree,
      encoding: "utf8",
      maxBuffer: 16 * 1024 * 1024,
      timeout: 45 * 60_000,
    },
  );
  console.log(`Early host check: exit ${r.status ?? "none"}.`);
  return {
    ok: r.status === 0,
    log: `## early host check (\`${CONFIG.earlyHostCheck}\`)\n${r.stdout ?? ""}${r.stderr ?? ""}`,
  };
}

// Rule 8: without a Verification section with a command and its real output, add a visible note.
function withVerification(raw: string): string {
  const log = redact(raw);
  return log.includes("## Verification")
    ? log
    : `${log}\n\n## Verification\n\n**Missing: no commit has a Verification section with a command and its real output. A reviewer must add it before the merge.**`;
}

const LABEL = "Sandcastle";
// Issues to skip, for example issues that must change .github/ (GH_TOKEN has no Workflows permission).
const SKIP = new Set(
  (process.env.SKIP_ISSUES ?? "").split(",").filter(Boolean).map(Number),
);

const hooks = {
  sandbox: {
    onSandboxReady: [{ command: `${CONFIG.setup} || true` }],
  },
};

function sh(cmd: string, args: string[]): string {
  for (let attempt = 0; ; attempt++) {
    try {
      return execFileSync(cmd, args, {
        encoding: "utf8",
        stdio: ["ignore", "pipe", "pipe"],
        maxBuffer: 64 * 1024 * 1024,
      }).trim();
    } catch (e) {
      const err = e as { stderr?: string | Buffer };
      const stderr = `${err.stderr ?? ""}`;
      const transient = /HTTP 5\d\d|HTTP 429|rate limit|timed out|timeout|connection reset|ECONNRESET|EOF|temporarily unavailable/i.test(stderr);
      if (cmd === "gh" && transient && attempt < 4) {
        const delay = 1000 * 2 ** attempt;
        console.log(`Transient GitHub error. Retry in ${delay} ms.`);
        Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, delay);
        continue;
      }
      if (stderr) console.error(redact(stderr.trim()));
      throw new Error(redact(`${cmd} ${args.slice(0, 2).join(" ")} failed: ${stderr.trim() || "unknown error"}`));
    }
  }
}

interface Issue {
  number: number;
  title: string;
  body: string;
  labels: { name: string }[];
}

// Priority from labels. An issue without a priority label is medium.
const PRIORITY: Record<string, number> = {
  "priority: critical": 0,
  "priority: high": 1,
  "priority: medium": 2,
  "priority: low": 3,
};
function priority(issue: Issue): number {
  const values = issue.labels
    .map((l) => PRIORITY[l.name])
    .filter((v) => v !== undefined);
  return values.length ? Math.min(...values) : PRIORITY["priority: medium"];
}

function nextIssue(merged: Set<number>): Issue | undefined {
  const open: Issue[] = JSON.parse(
    sh("gh", [
      "issue",
      "list",
      "--state",
      "open",
      "--label",
      LABEL,
      "--limit",
      "100",
      "--json",
      "number,title,body,labels",
    ]),
  );
  const openNumbers = new Set(
    open.map((i) => i.number).filter((n) => !merged.has(n)),
  );
  open.splice(
    0,
    open.length,
    ...open.filter((i) => !merged.has(i.number) && !SKIP.has(i.number)),
  );
  const ready = open.filter((i) => {
    const blockers = [
      ...i.body.matchAll(/Blocked by\s+((?:#\d+[\s,and]*)+)/gi),
    ].flatMap((m) => [...m[1].matchAll(/#(\d+)/g)].map((n) => Number(n[1])));
    const unblocked = blockers.every((b) => !openNumbers.has(b));
    if (unblocked && i.labels.some((l) => l.name === "blocked")) {
      spawnSync("gh", ["issue", "edit", String(i.number), "--remove-label", "blocked"], { encoding: "utf8" });
    }
    return unblocked;
  });
  // Highest priority first, then lowest number. The loop reads the labels again before each iteration.
  ready.sort((a, b) => priority(a) - priority(b) || a.number - b.number);
  if (open.length && !ready.length) console.log("All open issues are blocked.");
  // The issue list can be stale just after a merge. Check the state of the issue again.
  return ready.find(
    (i) =>
      sh("gh", [
        "issue",
        "view",
        String(i.number),
        "--json",
        "state",
        "--jq",
        ".state",
      ]) === "OPEN",
  );
}

// Collect the last lines of the log of each failed CI job of a PR.
function failedCiLog(url: string): string {
  const sha = spawnSync(
    "gh",
    ["pr", "view", url, "--json", "headRefOid", "--jq", ".headRefOid"],
    { encoding: "utf8" },
  ).stdout.trim();
  const ids = spawnSync(
    "gh",
    [
      "run",
      "list",
      "--commit",
      sha,
      "--json",
      "databaseId,conclusion",
      "--jq",
      '.[] | select(.conclusion == "failure") | .databaseId',
    ],
    { encoding: "utf8" },
  )
    .stdout.trim()
    .split("\n")
    .filter(Boolean);
  return ids
    .map((id) => {
      const raw = spawnSync("gh", ["run", "view", id, "--log-failed"], {
        encoding: "utf8",
        maxBuffer: 64 * 1024 * 1024,
      }).stdout;
      const clean = raw.replace(/\x1b\[[0-9;]*m/g, "").split("\n");
      return `## CI run ${id}\n${clean.slice(-150).join("\n")}`;
    })
    .join("\n");
}

const CHECKS = CONFIG.checks;
const PROJECT =
  process.env.PROJECT ?? process.cwd().split("/").pop() ?? "project";

async function runChecks(
  sandbox: sandcastle.Sandbox,
): Promise<{ ok: boolean; log: string }> {
  let log = "";
  for (const [name, cmd] of CHECKS) {
    const r = await sandbox.exec(
      `(${cmd}) > /tmp/check.log 2>&1; rc=$?; tail -n 150 /tmp/check.log; exit $rc`,
    );
    log += `## ${name} (\`${cmd}\`)\n${r.stdout}\n`;
    if (r.exitCode !== 0) return { ok: false, log };
  }
  return { ok: true, log };
}

if (process.env.DRY_RUN) {
  const issue = nextIssue(new Set());
  console.log(
    issue ? `Next issue: #${issue.number} ${issue.title}` : "No ready issue.",
  );
  process.exit(0);
}

// The token cannot read check rollups. Read the GitHub Actions runs for the PR head commit.
function ciState(url: string): "none" | "pending" | "success" | "failure" {
  const sha = spawnSync(
    "gh",
    ["pr", "view", url, "--json", "headRefOid", "--jq", ".headRefOid"],
    { encoding: "utf8" },
  ).stdout.trim();
  const out = spawnSync(
    "gh",
    ["run", "list", "--commit", sha, "--json", "status,conclusion"],
    { encoding: "utf8" },
  ).stdout;
  let runs: { status: string; conclusion: string }[] = [];
  try {
    runs = JSON.parse(out || "[]");
  } catch {
    return "pending";
  }
  if (runs.length === 0) return "none";
  if (runs.some((r) => r.status !== "completed")) return "pending";
  return runs.every(
    (r) => r.conclusion === "success" || r.conclusion === "skipped",
  )
    ? "success"
    : "failure";
}
async function waitCi(url: string): Promise<boolean> {
  for (let i = 0; i < 120; i++) {
    const st = ciState(url);
    if (st === "success") return true;
    if (st === "failure") return false;
    await sleepUntil(Date.now() + 15_000);
  }
  return false;
}
// ---------------------------------------------------------------------------
// Merge policy (owner standing merge permission):
// - The loop squash-merges a PR when all 6 required checks are green
//   (check, lint, test, build, crap, platforms (macos-15)). It never uses an admin
//   merge and never merges a red PR.
// - If CI stays red after the fix attempts, the PR gets the label
//   "needs-validation" and the loop posts ci_failed. The issue stays open and
//   still blocks dependents.
// - AUTO_MERGE=0 restores the old rule (wait for the owner).
// - Events go to LOOP_WEBHOOK_URL, signed with LOOP_WEBHOOK_KEY in X-Loop-Signature
//   ("t=<unix seconds>,v1=<hex HMAC-SHA256 of t.body>").
//   A failed POST never stops the loop.
// - When no issue is ready, the loop posts loop_idle one time and polls again.
//   When no open Sandcastle issue is left, it posts done and stops.
// ---------------------------------------------------------------------------
const WEBHOOK_URL = process.env.LOOP_WEBHOOK_URL ?? "";
const WEBHOOK_KEY = process.env.LOOP_WEBHOOK_KEY ?? "";
const IDLE_POLL_MINUTES = Number(process.env.IDLE_POLL_MINUTES ?? "5");
type LoopEvent = "pr_opened" | "pr_ready" | "ci_failed" | "loop_idle" | "loop_crashed" | "done" | "test";

async function postEvent(
  event: LoopEvent,
  extra: { issue?: number; pr?: string } = {},
): Promise<void> {
  if (!WEBHOOK_URL || !WEBHOOK_KEY) {
    console.log(`Webhook values are missing. Event ${event} is not sent.`);
    return;
  }
  try {
    const body = JSON.stringify({
      source: "sandcastle-loop",
      project: PROJECT,
      event,
      ...extra,
      at: new Date().toISOString(),
    });
    const t = Math.floor(Date.now() / 1000);
    const sig = createHmac("sha256", WEBHOOK_KEY).update(`${t}.${body}`).digest("hex");
    const res = await fetch(WEBHOOK_URL, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-Loop-Signature": `t=${t},v1=${sig}`,
      },
      body,
      signal: AbortSignal.timeout(20_000),
    });
    console.log(`Event ${event} sent: HTTP ${res.status}.`);
  } catch (e) {
    console.log(`Event ${event} not sent: ${`${e}`.slice(0, 200)}`);
  }
}

function idleStatus(note: string): void {
  const now = new Date().toISOString();
  currentIssue = null;
  saveStatus("idle", note, now, now);
}

function openSandcastleCount(): number {
  return JSON.parse(
    sh("gh", [
      "issue",
      "list",
      "--state",
      "open",
      "--label",
      LABEL,
      "--limit",
      "100",
      "--json",
      "number",
    ]),
  ).length;
}

function markWaiting(url: string, issueNumber: number, comment: boolean): void {
  spawnSync("gh", ["pr", "edit", url, "--add-label", "needs-validation"], {
    stdio: "inherit",
  });
  if (comment)
    sh("gh", [
      "pr",
      "comment",
      url,
      "--body",
      "Sandcastle finished the local checks and all CI checks are green. The loop does not merge. The owner must give an OK before the merge.",
    ]);
  console.log(`PR ${url} for #${issueNumber} waits for the owner.`);
}

// waiting: PR is green and waits (AUTO_MERGE=0, or a merge is not possible yet).
// failed: the loop cannot finish it. Both sets are skipped, but their issues stay
// open and still block dependents.
const waiting = new Set<number>();
const noCommitRetried = new Set<number>();
const failed = new Set<number>();
// Issues for which we already posted pr_ready (manual-merge signal). One POST per PR/issue.
const prReadyPosted = new Set<number>();

/** When AUTO_MERGE is off and CI is green, tell the host once that the owner can merge. */
function notifyPrReady(url: string, issueNumber: number): void {
  if (AUTO_MERGE) return;
  if (prReadyPosted.has(issueNumber)) return;
  if (ciState(url) !== "success" || !requiredJobsGreen(url)) return;
  prReadyPosted.add(issueNumber);
  console.log(`PR ${url} for #${issueNumber} is ready for the owner (pr_ready).`);
  void postEvent("pr_ready", { issue: issueNumber, pr: url });
}

// crap4blood required Actions jobs (branch protection on main). No hardcoded foreign jobs.
const REQUIRED_CI_JOBS = ["check", "lint", "test", "build", "crap", "platforms (macos-15)"];

function prIsMerged(url: string): boolean {
  const r = spawnSync(
    "gh",
    ["pr", "view", url, "--json", "state", "--jq", ".state"],
    { encoding: "utf8" },
  );
  return (r.stdout ?? "").trim() === "MERGED";
}

const REPO = "tomiwu/crap4blood";

function prHeadSha(url: string): string {
  return spawnSync(
    "gh",
    ["pr", "view", url, "--json", "headRefOid", "--jq", ".headRefOid"],
    { encoding: "utf8" },
  ).stdout.trim();
}

type Job = { id: number; name: string; status: string; conclusion: string | null };

// The jobs of the CI workflow for one exact commit. This does not depend on branch protection,
// so the first CI pull request is checked in the same way.
function jobsAt(sha: string): Job[] {
  const runs = JSON.parse(
    sh("gh", [
      "api",
      `repos/${REPO}/actions/workflows/ci.yml/runs?head_sha=${sha}&per_page=20`,
      "--jq",
      "[.workflow_runs[] | {id, head_sha}]",
    ]),
  ) as { id: number; head_sha: string }[];
  const run = runs.find((r) => r.head_sha === sha);
  if (!run) return [];
  return JSON.parse(
    sh("gh", [
      "api",
      `repos/${REPO}/actions/runs/${run.id}/jobs?per_page=100`,
      "--jq",
      "[.jobs[] | {id, name, status, conclusion}]",
    ]),
  ) as Job[];
}

function shaGreen(sha: string): boolean {
  if (!sha) return false;
  const jobs = jobsAt(sha);
  const missing = REQUIRED_CI_JOBS.filter(
    (name) => !jobs.some((j) => j.name === name && j.status === "completed" && j.conclusion === "success"),
  );
  const bad = jobs.filter((j) => j.status !== "completed" || (j.conclusion !== "success" && j.conclusion !== "skipped"));
  if (missing.length || bad.length) {
    console.log(`Required checks not green on ${sha}: ${[...new Set([...missing, ...bad.map((j) => j.name)])].join(", ")}.`);
    return false;
  }
  return true;
}

function requiredJobsGreen(url: string): boolean {
  try {
    return shaGreen(prHeadSha(url));
  } catch {
    return false;
  }
}

// After CI is green: squash-merge the exact head SHA when AUTO_MERGE is on.
// Returns "merged", or "waiting" when the PR must stay open.
function finishGreenPr(
  url: string,
  issueNumber: number,
  comment: boolean,
): "merged" | "waiting" {
  if (prIsMerged(url)) {
    console.log(`PR ${url} for #${issueNumber} is already merged.`);
    waiting.delete(issueNumber);
    return "merged";
  }
  if (!AUTO_MERGE) {
    waiting.add(issueNumber);
    markWaiting(url, issueNumber, comment);
    notifyPrReady(url, issueNumber);
    return "waiting";
  }
  const headSha = prHeadSha(url);
  if (ciState(url) !== "success" || !shaGreen(headSha)) {
    console.log(`PR ${url} for #${issueNumber} is not green yet.`);
    waiting.add(issueNumber);
    return "waiting";
  }
  const st = prMergeState(url);
  if (st === "BEHIND") {
    console.log(`PR ${url} for #${issueNumber} is behind ${BASE_BRANCH}. Updating branch.`);
    spawnSync("gh", ["pr", "update-branch", url], { encoding: "utf8" });
    waiting.add(issueNumber);
    return "waiting";
  }
  if (st === "DIRTY") {
    console.log(`PR ${url} for #${issueNumber} has conflicts (DIRTY).`);
    waiting.add(issueNumber);
    return "waiting";
  }
  const m = spawnSync(
    "gh",
    ["pr", "merge", url, "--squash", "--delete-branch", "--match-head-commit", headSha],
    { encoding: "utf8" },
  );
  if (prIsMerged(url)) {
    console.log(`Squash-merged ${url} for #${issueNumber}.`);
    waiting.delete(issueNumber);
    return "merged";
  }
  console.log(`Squash merge of ${url} for #${issueNumber} did not complete: ${(m.stderr || m.stdout || "").trim().slice(0, 400)}`);
  waiting.add(issueNumber);
  return "waiting";
}

// Branch protection starts after the CI issue (#1) is merged.
let protectionDone = false;
function ensureProtection(): void {
  if (protectionDone) return;
  if (issueIsOpen(1)) return;
  sh("bash", ["scripts/protect-main.sh"]);
  protectionDone = true;
}

// ---------------------------------------------------------------------------
// Keep PR branches up to date with BASE_BRANCH (2026-11-27). PR #21 was opened from an old
// main, had a conflict, and GitHub Actions did not run at all. Main is protected with strict
// required checks, so a PR that is behind cannot merge either.
// ---------------------------------------------------------------------------
type MergeState = "BEHIND" | "DIRTY" | "CLEAN" | "BLOCKED" | "UNSTABLE" | "UNKNOWN" | string;

function prMergeState(url: string): MergeState {
  // GitHub computes the state lazily. UNKNOWN can stay for some seconds after a push.
  for (let i = 0; i < 6; i++) {
    const r = spawnSync(
      "gh",
      ["pr", "view", url, "--json", "mergeStateStatus", "--jq", ".mergeStateStatus"],
      { encoding: "utf8" },
    );
    const st = (r.stdout ?? "").trim();
    if (st && st !== "UNKNOWN") return st;
    spawnSync("sleep", ["5"]);
  }
  return "UNKNOWN";
}

// Merge origin/BASE_BRANCH into the sandbox branch. A conflict goes to the merge-resolver agent.
async function syncWithBase(
  sandbox: sandcastle.Sandbox,
  args: Record<string, string>,
): Promise<"same" | "merged" | "failed"> {
  sh("git", ["fetch", "origin", BASE_BRANCH]);
  const wt = sandbox.worktreePath;
  const base = `origin/${BASE_BRANCH}`;
  const upToDate = () =>
    spawnSync("git", ["-C", wt, "merge-base", "--is-ancestor", base, "HEAD"]).status === 0;
  if (upToDate()) return "same";
  const m = spawnSync(
    "git",
    ["-C", wt, "-c", "user.name=Sandcastle loop", "-c", "user.email=sandcastle@localhost",
      "merge", "--no-edit", "-m", `RALPH: #${args.ISSUE} merge ${base}`, base],
    { encoding: "utf8" },
  );
  if (m.status === 0) {
    console.log(`Merged ${base} into ${args.BRANCH} without a conflict.`);
    await sandbox.exec(`${CONFIG.setup} || true`); // dependencies can change with the merge
    return "merged";
  }
  const conflicts = spawnSync("git", ["-C", wt, "diff", "--name-only", "--diff-filter=U"], {
    encoding: "utf8",
  }).stdout.trim();
  spawnSync("git", ["-C", wt, "merge", "--abort"]);
  console.log(`Merge conflict with ${base} in: ${conflicts.replace(/\n/g, ", ")}. Run the merge-resolver.`);
  await runPhase(sandbox, {
    name: "merge-resolver",
    maxIterations: 1,
    promptFile: "./.sandcastle/merge-prompt.md",
    promptArgs: { ...args, BASE: base, CONFLICTS: conflicts },
  });
  if (!upToDate()) return "failed";
  await sandbox.exec(`${CONFIG.setup} || true`);
  return "merged";
}

// Run the local checks; the fixer gets the log. True when all checks pass.
async function checkAndFix(
  sandbox: sandcastle.Sandbox,
  args: Record<string, string>,
): Promise<boolean> {
  for (let attempt = 0; attempt <= MAX_FIX_ATTEMPTS; attempt++) {
    const result = await runChecks(sandbox);
    if (result.ok) return true;
    console.log(`Checks failed for #${args.ISSUE} (attempt ${attempt}).`);
    if (attempt === MAX_FIX_ATTEMPTS) break;
    await runPhase(sandbox, {
      name: `fixer-${attempt + 1}`,
      maxIterations: 1,
      promptFile: "./.sandcastle/fix-prompt.md",
      promptArgs: { ...args, CHECK_LOG: redact(result.log).slice(-12000) },
      checkLog: result.log.slice(-12000),
    });
  }
  return false;
}

// Bring an open PR up to date. BEHIND: GitHub "Update branch" (a new head commit, so CI runs).
// DIRTY: merge in a sandbox (merge-resolver on a conflict), run the checks, push.
// Returns false only when the branch cannot be brought up to date.
async function refreshPr(url: string, branch: string, issueNumber: number): Promise<boolean> {
  const st = prMergeState(url);
  if (st === "BEHIND") {
    const r = spawnSync("gh", ["pr", "update-branch", url], { stdio: "inherit" });
    if (r.status === 0) {
      console.log(`Updated ${url} with ${BASE_BRANCH}.`);
      return true;
    }
  } else if (st !== "DIRTY") {
    return true;
  }
  console.log(`${url} has a conflict with ${BASE_BRANCH} (state ${st}). Merge in a sandbox.`);
  const args = { PROJECT, ISSUE: String(issueNumber), BRANCH: branch };
  spawnSync("git", ["fetch", "origin", branch]);
  spawnSync("git", ["branch", "-f", branch, `origin/${branch}`]);
  const box = await sandcastle.createSandbox({
    branch,
    baseBranch: `origin/${BASE_BRANCH}`,
    sandbox: podman({ imageName: process.env.SANDCASTLE_IMAGE ?? "localhost/sandcastle:crap4blood" }),
    hooks,
  });
  let ok = false;
  try {
    ok = (await syncWithBase(box, args)) !== "failed" && (await checkAndFix(box, args));
  } finally {
    await box.close();
  }
  if (ok) sh("git", ["push", "origin", `${branch}:${branch}`]);
  return ok;
}


function openPrUrlForIssue(issueNumber: number): string | undefined {
  const prs: { url: string; headRefName: string }[] = JSON.parse(
    sh("gh", ["pr", "list", "--state", "open", "--json", "url,headRefName"]),
  );
  return prs.find((p) =>
    p.headRefName.startsWith(`sandcastle/issue-${issueNumber}-`),
  )?.url;
}

function issueIsOpen(issueNumber: number): boolean {
  const r = spawnSync(
    "gh",
    ["issue", "view", String(issueNumber), "--json", "state", "--jq", ".state"],
    { encoding: "utf8" },
  );
  return (r.stdout ?? "").trim() === "OPEN";
}

/** After the owner merges, drop that issue from waiting so dependents can be picked. */
function pruneWaitingAfterHumanMerge(): void {
  for (const n of [...waiting]) {
    if (!issueIsOpen(n)) {
      waiting.delete(n);
      console.log(`Waiting #${n} cleared (issue closed).`);
      continue;
    }
    const url = openPrUrlForIssue(n);
    // Merged PRs leave the open list, so url is undefined after the owner merges.
    if (url === undefined || prIsMerged(url)) {
      waiting.delete(n);
      console.log(`Waiting #${n} cleared after human merge.`);
    }
  }
}

/** Scan open sandcastle PRs; post pr_ready once for each fully green one (manual merge). */
function emitPrReadyForOpenGreenPrs(): void {
  if (AUTO_MERGE) return;
  const prs: { url: string; headRefName: string }[] = JSON.parse(
    sh("gh", ["pr", "list", "--state", "open", "--json", "url,headRefName"]),
  );
  for (const p of prs) {
    const n = Number(/^sandcastle\/issue-(\d+)-/.exec(p.headRefName)?.[1]);
    if (!n) continue;
    if (ciState(p.url) === "success" && requiredJobsGreen(p.url)) {
      waiting.add(n);
      notifyPrReady(p.url, n);
    }
  }
}

// Waiting PRs go behind when another PR merges. Update them, so that they stay mergeable.
// A conflicting PR leaves the waiting set; the main loop resumes it and calls refreshPr.
// When AUTO_MERGE is on, a green and up-to-date waiting PR is squash-merged here.
function refreshWaitingPrs(): void {
  const prs: { url: string; headRefName: string }[] = JSON.parse(
    sh("gh", ["pr", "list", "--state", "open", "--json", "url,headRefName"]),
  );
  for (const p of prs) {
    const n = Number(/^sandcastle\/issue-(\d+)-/.exec(p.headRefName)?.[1]);
    if (!n) continue;
    if (prIsMerged(p.url)) {
      waiting.delete(n);
      continue;
    }
    const st = prMergeState(p.url);
    if (st === "BEHIND") {
      console.log(`Updating behind PR ${p.url} (#${n}) from ${BASE_BRANCH}.`);
      spawnSync("gh", ["pr", "update-branch", p.url], { encoding: "utf8" });
      waiting.add(n);
    } else if (st === "DIRTY" && waiting.has(n)) {
      waiting.delete(n);
    } else if (AUTO_MERGE && ciState(p.url) === "success") {
      if (finishGreenPr(p.url, n, false) === "merged") waiting.delete(n);
    }
  }
}

function ciBlockerAnnotation(url: string): string | undefined {
  const sha = prHeadSha(url);
  if (!sha) return "Cannot read the head commit of " + url;
  let jobs: Job[] = [];
  try {
    jobs = jobsAt(sha);
  } catch {
    return "Cannot read the CI jobs for head commit " + sha;
  }
  if (jobs.length === 0) return "No GitHub Actions jobs started for head commit " + sha;
  for (const j of jobs) {
    if (j.conclusion === "success" || j.conclusion === "skipped") continue;
    const ann = spawnSync("gh", ["api", `repos/${REPO}/check-runs/${j.id}/annotations`], { encoding: "utf8" }).stdout ?? "";
    if (/billing|spending limit|account payments|plan limit|actions minutes|runner.*unavailable/i.test(ann)) {
      return `GitHub Actions blocker annotation on ${j.name}: ${ann.trim().slice(0, 400)}`;
    }
  }
  return undefined;
}

async function waitCiWithFixes(
  url: string,
  branch: string,
  issueNumber: number,
): Promise<boolean> {
  const args = { PROJECT, ISSUE: String(issueNumber), BRANCH: branch };
  for (let attempt = 0; attempt <= MAX_FIX_ATTEMPTS; attempt++) {
    // A PR with a conflict gets no CI run at all. Resolve it first.
    if (!(await refreshPr(url, branch, issueNumber))) return false;
    if (await waitCi(url)) return true;
    const blocker = ciBlockerAnnotation(url);
    if (blocker) {
      console.log(`CI blocker detected before fixer try: ${blocker}`);
      await giveUp(issueNumber, `Stopped before spending a fixer try: ${blocker}`, url);
      return false;
    }
    if (attempt === MAX_FIX_ATTEMPTS) break;
    console.log(`CI failed for ${url}. Fixer attempt ${attempt + 1}.`);
    spawnSync("git", ["fetch", "origin", branch]);
    spawnSync("git", ["branch", "-f", branch, `origin/${branch}`]);
    const fixBox = await sandcastle.createSandbox({
      branch,
      baseBranch: `origin/${BASE_BRANCH}`,
      sandbox: podman({ imageName: process.env.SANDCASTLE_IMAGE ?? "localhost/sandcastle:crap4blood" }),
      hooks,
    });
    try {
      await runPhase(fixBox, {
        name: `ci-fixer-${attempt + 1}`,
        maxIterations: 1,
        promptFile: "./.sandcastle/fix-prompt.md",
        promptArgs: { ...args, CHECK_LOG: redact(failedCiLog(url)).slice(-12000) },
      });
    } finally {
      await fixBox.close();
    }
    sh("git", ["push", "-f", "origin", branch]);
  }
  return false;
}

async function giveUp(issueNumber: number, text: string, pr?: string) {
  failed.add(issueNumber);
  spawnSync("gh", ["issue", "edit", String(issueNumber), "--add-label", "loop-failed"], { encoding: "utf8" });
  if (pr) {
    spawnSync("gh", ["pr", "edit", pr, "--add-label", "needs-validation"], {
      stdio: "inherit",
    });
  }
  spawnSync("gh", ["issue", "comment", String(issueNumber), "--body", redact(text)], {
    stdio: "inherit",
  });
  await postEvent("ci_failed", { issue: issueNumber, ...(pr ? { pr } : {}) });
}

async function mainLoop(): Promise<void> {
  console.log(CURSOR_ONLY ? `Agent: Cursor CLI (${CURSOR_MODEL})` : `Agent: Claude Code (${CLAUDE_MODEL})`);
  console.log(
    "Review model: " +
      (REVIEW_AGENT === "cursor"
        ? "Cursor CLI (" + REVIEW_CURSOR_MODELS[0] + ")"
        : CURSOR_ONLY
          ? "Cursor CLI (" + cursorReviewModel(CURSOR_MODEL) + ")"
          : REVIEW_MODEL),
  );
  console.log(`Base branch: ${BASE_BRANCH}`);
  console.log(
    AUTO_MERGE
      ? "AUTO_MERGE is on: squash-merge when all required checks are green."
      : "AUTO_MERGE is off: the loop does not merge.",
  );
  let idlePosted = false;
  let iteration = 0;
  // Catch PRs that went green before this process started (manual-merge mode).
  emitPrReadyForOpenGreenPrs();
  while (true) {
    sh("git", ["fetch", "origin", BASE_BRANCH]);
    sh("git", ["checkout", "--detach", `origin/${BASE_BRANCH}`]);
    redactLogDir(".sandcastle/logs");
    ensureProtection();
    refreshWaitingPrs();
    emitPrReadyForOpenGreenPrs();
    const skip = new Set<number>([...waiting, ...failed]);
    // nextIssue() treats numbers in its argument as closed. Pass an empty set, filter here,
    // so that waiting and failed issues still block their dependents.
    const issue = nextIssueSkipping(skip);
    if (!issue) {
      const openCount = openSandcastleCount();
      if (openCount === 0) {
        console.log("No open Sandcastle issue. Done.");
        await postEvent("done");
        return;
      }
      if (!idlePosted) {
        console.log(
          `No ready issue. Waiting PRs: ${[...waiting].join(",") || "none"}. Failed: ${[...failed].join(",") || "none"}.`,
        );
        await postEvent("loop_idle");
        idlePosted = true;
      }
      // Keep waiting so we do not re-enter a green PR every poll. Drop entries whose
      // issue closed or PR merged (owner OK) so dependents unblock on the next pick.
      pruneWaitingAfterHumanMerge();
      // Catch a PR that went green while we were idle (or before this process started).
      emitPrReadyForOpenGreenPrs();
      idleStatus(`no ready issue; open=${openCount}; failed=${[...failed].join(",")}; waiting=${[...waiting].join(",")}; poll every ${IDLE_POLL_MINUTES} min`);
      await sleepUntil(Date.now() + IDLE_POLL_MINUTES * 60_000);
      // failed issues stay failed until a restart of the loop.
      // Idle polls do not count toward MAX_ITERATIONS (no iteration++ here).
      continue;
    }
    idlePosted = false;
    if (iteration >= MAX_ITERATIONS) {
      console.log(`MAX_ITERATIONS (${MAX_ITERATIONS}) reached, but issue #${issue.number} is ready. Continue.`);
      iteration = 0;
    }
    iteration++;
    console.log(
      `\n=== Iteration ${iteration}/${MAX_ITERATIONS}: issue #${issue.number} ${issue.title} ===\n`,
    );
    currentIssue = issue.number;

    const existing = JSON.parse(
      sh("gh", ["pr", "list", "--state", "open", "--json", "url,headRefName"]),
    ).find((p: { headRefName: string }) =>
      p.headRefName.startsWith(`sandcastle/issue-${issue.number}-`),
    );
    const branch: string =
      existing?.headRefName ?? `sandcastle/issue-${issue.number}-${Date.now()}`;
    const args = { PROJECT, ISSUE: String(issue.number), BRANCH: branch };

    if (existing) {
      console.log(`Resume the open PR ${existing.url}.`);
      const st = prMergeState(existing.url);
      if (ciState(existing.url) === "success" && st !== "BEHIND" && st !== "DIRTY") {
        finishGreenPr(existing.url, issue.number, false);
        continue;
      }
      if (await waitCiWithFixes(existing.url, branch, issue.number)) {
        finishGreenPr(existing.url, issue.number, true);
      } else {
        await giveUp(
          issue.number,
          `Sandcastle stopped work on this issue. CI fails after ${MAX_FIX_ATTEMPTS} fix attempts. PR: ${existing.url}`,
          existing.url,
        );
      }
      continue;
    }

    let passed = false;
    let commits = 0;
    const sandbox = await sandcastle.createSandbox({
      branch,
      baseBranch: `origin/${BASE_BRANCH}`,
      sandbox: podman({ imageName: process.env.SANDCASTLE_IMAGE ?? "localhost/sandcastle:crap4blood" }),
      hooks,
    });
    try {
      const implement = await runPhase(sandbox, {
        name: "implementer",
        maxIterations: 1,
        promptFile: "./.sandcastle/implement-prompt.md",
        promptArgs: args,
      });
      commits = implement.commits.length;
      if (commits) {
        await runPhase(sandbox, {
          name: "reviewer",
          maxIterations: 1,
          promptFile: "./.sandcastle/review-prompt.md",
          promptArgs: args,
        });
        passed = await checkAndFix(sandbox, args);
        // Bring the branch up to date with BASE_BRANCH before the push, so that the PR has no
        // conflict and CI runs. After a merge, run the checks again.
        if (passed) {
          const sync = await syncWithBase(sandbox, args);
          if (sync === "failed") passed = false;
          else if (sync === "merged") passed = await checkAndFix(sandbox, args);
        }
      }
      if (!commits) {
        const dirty = await sandbox.exec("git status --porcelain --untracked-files=all -- . ':(exclude).sandcastle/context'");
        if (dirty.stdout.trim()) {
          await sandbox.exec(
            `git add -A -- . ':(exclude).sandcastle/context' && git -c user.name='Sandcastle loop' -c user.email=sandcastle@localhost commit -q -m 'RALPH: #${issue.number} Commit the remaining work'`,
          );
          const head = (await sandbox.exec("git rev-parse HEAD")).stdout.trim();
          const base = (await sandbox.exec(`git rev-parse origin/${BASE_BRANCH}`)).stdout.trim();
          if (head !== base) {
            commits = 1;
            await runPhase(sandbox, {
              name: "reviewer",
              maxIterations: 1,
              promptFile: "./.sandcastle/review-prompt.md",
              promptArgs: args,
            });
            passed = await checkAndFix(sandbox, args);
          }
        }
      }
    } finally {
      await sandbox.close();
    }

    if (!commits) {
      if (!noCommitRetried.has(issue.number)) {
        noCommitRetried.add(issue.number);
        console.log(`Issue #${issue.number}: the implementer made no commit. Retry one time.`);
        continue;
      }
      await giveUp(
        issue.number,
        "Sandcastle stopped work on this issue. The implementer made no commit. Read the issue comments for the reason.",
      );
      continue;
    }
    if (!passed) {
      sh("git", ["push", "-f", "origin", branch]);
      await giveUp(
        issue.number,
        `Sandcastle stopped work on this issue. The local checks fail after ${MAX_FIX_ATTEMPTS} fix attempts. Branch: \`${branch}\`.`,
      );
      continue;
    }

    sh("git", ["push", "-f", "origin", branch]);
    const url = sh("gh", [
      "pr",
      "create",
      "--base",
      BASE_BRANCH,
      "--head",
      branch,
      "--title",
      `#${issue.number}: ${issue.title}`,
      "--body",
      `Closes #${issue.number}. This PR implements #${issue.number}.\n\n${withVerification(sh("git", ["log", "--reverse", "--format=%B", `origin/${BASE_BRANCH}..${branch}`]))}\n\nThe local checks pass: ${CHECK_NAMES}.\n\n${AUTO_MERGE ? "The loop squash-merges this PR when all required checks are green (owner rule, 2026-12-06)." : "The loop does not merge. The owner gives the OK."}\n\nCloses #${issue.number}`,
    ]);
    console.log(`Opened ${url}.`);
    await postEvent("pr_opened", { issue: issue.number, pr: url });
    if (await waitCiWithFixes(url, branch, issue.number)) {
      finishGreenPr(url, issue.number, true);
    } else {
      await giveUp(
        issue.number,
        `Sandcastle stopped work on this issue. CI fails after ${MAX_FIX_ATTEMPTS} fix attempts. PR: ${url}`,
        url,
      );
    }
  }
  console.log(`MAX_ITERATIONS (${MAX_ITERATIONS}) reached. Stopping.`);
  await postEvent("loop_idle");
}

function nextIssueSkipping(skip: Set<number>): Issue | undefined {
  const saved = [...SKIP];
  for (const n of skip) SKIP.add(n);
  try {
    return nextIssue(new Set());
  } finally {
    SKIP.clear();
    for (const n of saved) SKIP.add(n);
  }
}

if (process.env.WEBHOOK_TEST === "1") {
  // One test event, then exit. Prints the HTTP status only (never the URL or the key).
  await postEvent("test");
  process.exit(0);
}

try {
  await mainLoop();
} catch (e) {
  console.log(`Loop crashed: ${`${e}`.slice(0, 500)}`);
  await postEvent("loop_crashed", currentIssue ? { issue: currentIssue } : {});
  process.exitCode = 1;
}
