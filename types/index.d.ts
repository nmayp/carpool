/** What the Carpool band keeps in `$.state` (hooks/register.tsx). */
export type Limit = { kind: string; percentUsed: number; resetsAt?: string }

export type Arm = { sessions: number; tasks: number; checked: number; passed: number; usd: number }

/** carpool/holdout_arm.py's `status()`: this session's arm and the plan, counts and dollars only. */
export type Plan = {
  project: string
  arm: 'policy' | 'control' | 'none'
  plan: string[]
  /** The plan's levers for this session (policy arm only), those the launcher applies too, such as cache-5m. */
  levers?: string[]
  trial: string[]
  enabled: boolean
  share_pct: number | null
  reason: string
  arms: { policy?: Arm; control?: Arm }
  saving: number | null
  kill_switch: boolean
  /** The plan's saving with its 90% range: measured on both arms, or replayed on past chats until then. */
  /** The plan's levers this session cannot get: it was not started by Carpool's launcher. */
  missing?: string[]
  /** The levers wait for this chat's prompt cache to go cold: they reach it with the request after a pause. */
  waiting?: boolean
  /** Every lever of the replay, grouped (applied, not applied, off, not measured), each with its share, range and why. */
  view?: { heading: string; items: { title: string; saving: number | null; range: [number, number] | null; why: string }[] }[]
  estimate?: {
    saving: number | null; range: [number, number] | null; source: 'measured' | 'replay' | 'start'; n: number | null
    /** The same replay in plan-meter units, what a claude.ai plan's limits count; absent once measured. */
    plan_saving?: number | null; plan_range?: [number, number] | null
  } | null
  /** The plan meter's weights for a cache read and an output token; input and 5-minute cache writes count 1. */
  plan_weights?: [number, number]
  /** The plan meter's weight for a 1-hour cache write, with the range the readings fit: [point, low, high]
   * (results/plan-meter). */
  plan_write_1h?: [number, number, number]
  /** Every (cache read, output) weight pair the plan-meter readings fit: the range of the plan's counting. */
  plan_weight_set?: [number, number][]
  /** The tokens trim's hidden tools add to every request. */
  trim_tool_tokens?: number
  /** Each left-out tool's part of trim_tool_tokens. */
  trim_tool_each?: Record<string, number>
  /** Characters a token in the text Carpool takes out, measured on real requests. */
  chars_per_token?: number
  /** What the plugin applies here (policy arm only): trim's tools and skill limit, and the MCP tools kept loaded. */
  deliver?: Deliver
  /** The MCP tools your last 30 days called, when `carpool plan --apply` recorded them. */
  startup_used?: string[] | null
  /** The MCP servers and skills your last 30 days used, when `carpool plan --apply` recorded them. */
  text_used?: TextUsed | null
  /** Where the plugin records the levers it applied and what it measured of the app's start-up. */
  files?: { delivered: string; app: string }
}

/** The servers and skills your last 30 days used (startup-text cuts the start-up text of the others). */
export type TextUsed = { servers: string[]; skills: string[] }

export type Deliver = { trim?: { tools: string[]; skill_chars: number }; defer?: { keep: string[] };
  text?: TextUsed & { skill_chars: number }; clear_cold?: { at: number; keep: number };
  keep_warm?: { max: number; lead_s: number } }

/** Where this session first saw a usage limit: its percent and the session's plan units then (a new window resets it). */
export type Base = { p0: number; w0: number; resetsAt?: string }

/** Counted on this session's own requests, kept apart by price so any plan-meter weights can price them: input and
 * 5-minute cache-write tokens `a`, 1-hour cache writes `a1`, cache reads `cr`, output `o`; the tokens Carpool took out
 * that would have been written `cw` (on a 5-minute cache) or `cw1` (on the 1-hour one) or read `cr2`; the same at list
 * price, used `wu` and taken out `su`; over `n` requests; `f`, what the chat's first request read from the cache.
 * The 5-minute cache lever, request by request: with Carpool's lifetime, the main conversation's writes `wW5` and
 * reads `wR`; without it, on the hour-long cache, `oW1` and `oR`; keep-warm's refreshes `kw` (input, write, read,
 * output); `t5` and `c5`, when the last main request went and what it left cached; `l1`, whether the chat's own
 * lifetime without Carpool is an hour; `tl`, the main conversation's last cache lifetime the API named; `rr`, a cache
 * read's list price on the main conversation's model, as a share of its input price. */
export type Meas = { a: number; cr: number; o: number; cw: number; cr2: number; wu: number; su: number; n: number; f?: number; b?: string
  a1?: number; cw1?: number; wW5?: number; wR?: number; oW1?: number; oR?: number; kw?: [number, number, number, number]
  t5?: number; c5?: number; l1?: boolean; tl?: '5m' | '1h'; rr?: number }

/** `units`: this session's tokens, every agent's too, in plan-meter units (input tokens at the plan's weights).
 * `onPlan`: the session counts against a claude.ai plan's limits (a reading had them, or the login says so): the band
 * keeps the plan's unit from then on, with or without a reading of the limits. */
export type Usage = {
  limits: Limit[]; contextPercent: number | null; usd: number | null; units?: number; base?: Record<string, Base>; meas?: Meas
  onPlan?: boolean
}

/** The sizes, in tokens, of the text Carpool took out of this chat (or would, in the control arm), and the MCP tools it
 * could move and moved. */
export type Cuts = { skill: number; text: { skills: number; deferred: number; instructions: number }; canDefer: string[]; deferredHere: string[];
  by?: { deferred: Record<string, number>; instructions: Record<string, number> } }

declare module 'claude-code' {
  interface PluginState {
    carpool: { usage: Usage | null; plan: Plan | null; isHidden: boolean; isApplied: boolean; isDemo: boolean
      /** what Carpool took out of this chat's text, kept across a reload of the plugin */
      cuts: Cuts | null
      /** the newer build this chat last reloaded its plugins for, so it reloads once a build */
      reloadedFor: string | null }
  }
}
