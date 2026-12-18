/** What the Carpool band keeps in `$.state` (hooks/register.tsx). */
export type Limit = { kind: string; percentUsed: number; resetsAt?: string }

export type Arm = { sessions: number; tasks: number; checked: number; passed: number; usd: number }

/** carpool/holdout_arm.py's `status()`: this session's arm and the plan, counts and dollars only. */
export type Plan = {
  project: string
  arm: 'policy' | 'control' | 'none'
  plan: string[]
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
  /** Every lever of the replay, grouped (applied, not applied, off, not measured), each with its share, range and why. */
  view?: { heading: string; items: { title: string; saving: number | null; range: [number, number] | null; why: string }[] }[]
  estimate?: { saving: number | null; range: [number, number] | null; source: 'measured' | 'replay'; n: number | null } | null
  /** What the plugin applies here (policy arm only): trim's tools and skill limit, and the MCP tools kept loaded. */
  deliver?: Deliver
  /** The MCP tools your last 30 days called, when `carpool plan --apply` recorded them. */
  startup_used?: string[] | null
  /** Where the plugin records the levers it applied and what it measured of the app's start-up. */
  files?: { delivered: string; app: string }
}

export type Deliver = { trim?: { tools: string[]; skill_chars: number }; defer?: { keep: string[] } }

/** Where this session first saw a usage limit: its percent and the session's dollars then (a new window resets it). */
export type Base = { p0: number; u0: number; resetsAt?: string }

export type Usage = { limits: Limit[]; contextPercent: number | null; usd: number | null; base?: Record<string, Base> }

declare module 'claude-code' {
  interface PluginState {
    carpool: { usage: Usage | null; plan: Plan | null; isHidden: boolean }
  }
}
