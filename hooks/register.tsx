// The Carpool band above the prompt: plan usage (5-hour and weekly windows), this session's context and cost, and
// what Carpool's plan does here (its levers, this session's arm, and what the plan's sessions realized so far).
// The plan figures come from carpool/holdout_arm.py, the same code the hooks use; nothing leaves the machine.
import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Base, Deliver, Limit, Plan, Usage } from '../types'

const usage = atom({ plugin: 'carpool', key: 'usage' } as const, null)
const plan = atom({ plugin: 'carpool', key: 'plan' } as const, null)
const isHidden = atom({ plugin: 'carpool', key: 'isHidden' } as const, false)

const LABEL: Record<string, string> = { five_hour: '5-hour', seven_day: 'weekly', spend_limit: 'spend' }

export function bar(percent: number, width = 10): string {
  const full = Math.max(0, Math.min(width, Math.round((percent / 100) * width)))
  return '▰'.repeat(full) + '▱'.repeat(width - full)
}

function pct(x: number): string {
  return `${Math.round(x * 100)}%`
}

export const SIGN = '𝗖 𝗔 𝗥 𝗣 𝗢 𝗢 𝗟'

/** Letters and digits in Unicode's bold sans-serif, the look of the Carpool sign; other characters as they are. */
export function bold(text: string): string {
  let out = ''
  for (const ch of text) {
    const o = ch.codePointAt(0) ?? 0
    out += o >= 65 && o <= 90 ? String.fromCodePoint(0x1d5d4 + o - 65)
      : o >= 97 && o <= 122 ? String.fromCodePoint(0x1d5ee + o - 97)
        : o >= 48 && o <= 57 ? String.fromCodePoint(0x1d7ec + o - 48) : ch
  }
  return out
}

function share(x: number): string {
  return Math.abs(x) < 0.1 ? `${(x * 100).toFixed(1)}%` : `${Math.round(x * 100)}%` // as Python's .1% and .0%
}

function likely(r: [number, number] | null | undefined): string {
  return r ? `likely ${share(r[0])} to ${share(r[1])}` : 'range unknown'
}

/** `/carpool:status`, the same words as `carpool plan --now`: what this session cost with Carpool's plan and
 * without it, the saving always with its 90% range, and what could not be applied here. */
export const LEVERS_HINT = 'every lever and why: /carpool:status --levers'

/** This session's cost without Carpool's plan and with it, in any unit (dollars, a share of a usage limit), and the
 * note that says why: the policy arm paid `amount` with the plan, the control arm without it. */
export function compare(amount: number, p: Plan | null, isPlanMeter = false): { without: number; withPlan: number; note: string; isSaving: boolean } {
  const e0 = p?.estimate ?? null
  // On a claude.ai plan the saving in plan-meter units, the units its limits count, where the replay has it
  const e = e0 && isPlanMeter && e0.plan_saving != null ? { ...e0, saving: e0.plan_saving, range: e0.plan_range ?? null } : e0
  const live = p !== null && p.plan.length > 0 && !p.kill_switch && p.enabled
  if (!live || e === null || e.saving === null) {
    const note = p === null || !p.plan.length ? 'no saving found here yet: carpool plan --apply looks for one'
      : p.kill_switch ? 'kill switch on: plain Claude Code'
        : !p.enabled ? `plan off: ${p.reason || 'disabled'}` : 'no estimate for this plan yet'
    return { without: amount, withPlan: amount, note, isSaving: false }
  }
  if (p.arm === 'policy' && p.missing?.length) {
    const note = p.plan.every(n => p.missing?.includes(n)) ? 'saves 0%: the plan did not reach this session'
      : 'part of the plan did not reach this session; its saving here is not estimated'
    return { without: amount, withPlan: amount, note, isSaving: false }
  }
  if (p.arm === 'policy') {
    return { without: amount / (1 - e.saving), withPlan: amount, note: `saves ${share(e.saving)} (${likely(e.range)})`, isSaving: true }
  }
  return { without: amount, withPlan: amount * (1 - e.saving), note: `would save ${share(e.saving)} (${likely(e.range)})`, isSaving: true }
}

/** Where the saving comes from: measured on both arms, or replayed on your past chats, and in which units. */
export function source(p: Plan | null, isPlanMeter: boolean): string {
  const e = p?.estimate
  if (!e || e.saving === null) return ''
  const n = e.n ? ` ${e.n}` : ''
  const units = isPlanMeter && e.plan_saving != null ? 'counted the way your plan counts' : 'at list price'
  return e.source === 'measured' ? `measured on your last${n} chats with and without Carpool, ${units}`
    : `tested on your last${n} chats, ${units}`
}

export function statusText(usd: number | null, p: Plan | null, levers = false): string {
  const out = [SIGN]
  if (usd === null) return [...out, bold('no cost reported for this session yet')].join('\n')
  const { without, withPlan, note } = compare(usd, p)
  out.push(bold(`without   $${without.toFixed(2)}`), bold(`with      $${withPlan.toFixed(2)}   ${note}`))
  if (!levers) return (p?.view?.length ? [...out, '', bold(LEVERS_HINT)] : out).join('\n')
  for (const group of p?.view ?? []) {
    out.push('', bold(`${group.heading}:`))
    for (const i of group.items) {
      const amount = i.saving !== null ? `${share(i.saving)} (${likely(i.range)})` : 'not measured'
      out.push(bold(`· ${i.title}: ${amount}, ${i.why}`))
    }
  }
  return out.join('\n')
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const result = await next(e)
    await $.command.register({ name: 'carpool-band', description: 'Show or hide the Carpool usage band' })
    ready = planState($).catch(() => undefined)
    await Promise.allSettled([measure($), ready])
    const p = await read($, plan)
    const names = applies(p?.deliver)
    if (p?.files && names.length) {
      if ((await $.session.turns()) === 0) await record($, p.files.delivered, names, true)
      else pending = true // began before the plugin loaded: wait for the cache to expire
    }
    return result
  })

  // The levers the plugin applies (carpool/holdout_arm.py MOD) in the plan's policy arm: before a session's first
  // request, or in one that began earlier once its prompt cache has expired, when the rewrite is paid anyway.
  on('tool.offer', async ($, e, next) => {
    if (e.for === 'list' && (await delivery($))?.trim?.tools.includes(e.tool)) {
      return { isOffered: false, ...(breakCache ? { breakPromptCache: true } : {}) }
    }
    const r = await next(e) // a call the model makes anyway runs: trim only shortens the list
    return breakCache ? { ...r, breakPromptCache: true } : r
  })

  on('tool.describe', async ($, e, next) => {
    const r = await next(e)
    if (!e.tool.startsWith('mcp__') || e.isDeferred || r.isDeferred) return r
    const keep = (await delivery($))?.defer?.keep
    if (!keep || keep.includes(e.tool)) return r
    return { ...r, isDeferred: true, ...(breakCache ? { breakPromptCache: true } : {}) } // still found by ToolSearch
  })

  // `$.settings.read` is a plugin's own read: the engine's skillListingMaxDescChars never passes through it, so trim
  // cuts the listing the model is sent instead, each description to the same length the setting gives.
  on('prompt.attachment', { type: 'skill_listing' }, async ($, e, next) => {
    const r = await next(e)
    const t = (await delivery($))?.trim
    return t && typeof r.text === 'string' ? { ...r, text: cutSkills(r.text, t.skill_chars) } : r
  })

  on('prompt.submit', async ($, e, next) => {
    if (pending && (await $.session.usage()).promptCache?.isWarm === false) {
      pending = false
      breakCache = true
      $.ui.invalidate('tool.offer')
      $.ui.invalidate('tool.describe')
      const p = await read($, plan)
      if (p?.files) await record($, p.files.delivered, applies(p.deliver), false)
    }
    return next(e)
  })

  on('session.measure', async ($, e, next) => {
    await measure($)
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    if (e.agentId === undefined) breakCache = false // the main conversation's request went: the rewrite is done
    if (e.usage) { // every turn, an agent's too: this session's tokens in plan-meter units
      const [r, o] = (await read($, plan))?.plan_weights ?? [0.03, 4]
      const w = planUnits(e.usage, r, o)
      await update($, usage, old => (old ? { ...old, units: (old.units ?? 0) + w } : old))
    }
    await Promise.allSettled([measure($), planState($), measureStartup($)])
    return next(e)
  })

  on('command.run', { command: 'carpool-band' }, async ($, e, next) => {
    const hidden = await update($, isHidden, h => !h)
    return { text: hidden ? 'Carpool band hidden; /carpool-band shows it again.' : 'Carpool band shown.' }
  })

  on('command.run', { command: 'carpool:status' }, async ($, e, next) => {
    const [u] = await Promise.all([$.session.usage(), planState($)])
    const text = statusText(u.cost?.usd ?? null, await read($, plan), /(^|\s)-*levers?\b/.test(e.args))
    return { text, isTextDisplayOnly: true }
  }).catch(($, e, next) => next(e)) // a failure here runs the command's text version instead

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const u = await read($, usage)
    const p = await read($, plan)
    if (e.props.hasSurvey || (await read($, isHidden)) || u === null || u.usd === null) {
      return next(e)
    }
    const { Box, Button, Text } = $.ui.resolve(e)
    // On a claude.ai plan each row is this session's share of a limit, inferred once the limit moves (0.1 point); else
    // dollars at list price.
    const isPlanMeter = u.limits.length > 0
    const rows = isPlanMeter
      ? u.limits.flatMap(l => {
        const x = sessionShare(l, u.base?.[l.kind], u.units ?? null)
        return x === null ? [] : [{ key: l.kind, label: `${LABEL[l.kind] ?? l.kind} limit`, amount: x, unit: '%' }]
      })
      : [{ key: 'usd', label: 'cost', amount: u.usd, unit: '$' }]
    const head = compare(1, p, isPlanMeter)
    const from = source(p, isPlanMeter)
    return (
      <Box flexDirection="column" gap="sm">
        <Box gap="md">
          <Text bold color={WHITE}>{SIGN}</Text>
          <Text bold color={WHITE}>{head.note.toUpperCase()}</Text>
          <Button key="hide" label="HIDE" onPress={() => update($, isHidden, () => true)} />
        </Box>
        {from ? <Text bold color={WHITE}>{from.toUpperCase()}</Text> : null}
        {isPlanMeter && rows.length < u.limits.length
          ? <Text bold color={WHITE}>{`YOUR LIMITS' NUMBERS SHOW AFTER YOUR NEXT MESSAGE`}</Text> : null}
        {rows.map(r => {
          const c = compare(r.amount, p, isPlanMeter)
          const shown = (x: number) => amount(x, r.unit)
          return (
            <Box key={r.key} gap="md">
              <Text bold color={WHITE}>{`THIS CHAT, ${r.label.toUpperCase()}`}</Text>
              <Text bold color="error" strikethrough={c.without > c.withPlan}>
                {`WITHOUT CARPOOL ${bar(100, BAR)} ${shown(c.without)}`}
              </Text>
              <Text bold color="success">{`WITH CARPOOL ${bar((100 * c.withPlan) / c.without, BAR)} ${shown(c.withPlan)}`}</Text>
              {c.without > c.withPlan ? <Text bold color="success">{`${p?.arm === 'policy' ? 'SAVED' : 'WOULD SAVE'} ${shown(c.without - c.withPlan)}`}</Text> : null}
            </Box>
          )
        })}
      </Box>
    )
  })
}

const BAR = 12
const WHITE = '#ffffff'

/** Dollars, or a share of a usage limit (about: other sessions in the window count too). */
export function amount(x: number, unit: string): string {
  return unit === '$' ? `$${x.toFixed(2)}` : `≈${x < 1 ? x.toFixed(2) : x.toFixed(1)}%`
}

let ready: Promise<void> | null = null
let pending = false // the plan's levers wait for this session's cache to expire
let breakCache = false // they go out with the next request, which rewrites the cache anyway
let measured = false

/** A skill listing with each `- name: description` line's description cut to `chars` characters. */
export function cutSkills(text: string, chars: number): string {
  return text.split('\n').map(line => {
    const m = /^(\s*- [^:\n]+: )(.*)$/.exec(line)
    const [, head = '', desc = ''] = m ?? []
    return m && desc.length > chars ? head + desc.slice(0, chars - 1).trimEnd() + '…' : line
  }).join('\n')
}

/** The plan's levers as the plugin applies them: trim, and startup-audit when it has tools to keep loaded. */
export function applies(d: Deliver | undefined): string[] {
  return [d?.trim ? 'trim' : '', d?.defer ? 'startup-audit' : ''].filter(Boolean)
}

async function delivery($: EngineInterface): Promise<Deliver | undefined> {
  if (ready) await ready
  return (await read($, plan))?.deliver
}

async function record($: EngineInterface, path: string, levers: string[], fromStart: boolean): Promise<void> {
  await $.fs.write(path, JSON.stringify({ levers, from_start: fromStart, at: await $.clock.now() }) + '\n')
}

/** Once a session: the MCP tool tokens every call carries, and those of tools your history never called (what
 * startup-audit would move behind ToolSearch), for `carpool plan --apply` to replay. Not while deferring. */
async function measureStartup($: EngineInterface): Promise<void> {
  const p = await read($, plan)
  if (measured || !p?.files || !p.startup_used || p.deliver?.defer) return
  const tools = (await $.session.usage({ breakdown: 'summary' })).context.breakdown?.mcpTools
  if (!tools?.length) return
  measured = true
  const keep = new Set(p.startup_used)
  let loaded = 0
  let deferrable = 0
  for (const t of tools) {
    if (!t.isLoaded) continue
    loaded += t.tokens
    if (!keep.has(t.name)) deferrable += t.tokens
  }
  await $.fs.write(p.files.app, JSON.stringify({ mcp_tools: loaded, deferrable, at: await $.clock.now() }) + '\n')
}

async function measure($: EngineInterface): Promise<void> {
  const u = await $.session.usage()
  const usd = u.cost?.usd ?? null
  await update($, usage, old => {
    const units = old?.units ?? 0
    const base = { ...(old?.base ?? {}) }
    for (const l of u.rateLimits) { // a new window, or the first look at this one: count from here
      const b = base[l.kind]
      if (!b || b.w0 === undefined || b.resetsAt !== l.resetsAt || l.percentUsed < b.p0) {
        base[l.kind] = { p0: l.percentUsed, w0: units, resetsAt: l.resetsAt }
      }
    }
    return {
      limits: u.rateLimits.map(l => ({ kind: l.kind, percentUsed: l.percentUsed, resetsAt: l.resetsAt })),
      contextPercent: u.context.percent ?? null,
      usd,
      units,
      base,
    }
  })
}

/** One turn's tokens in plan-meter units: input and cache writes count 1, a cache read `r`, an output token `o`. */
export function planUnits(t: { input_tokens: number; output_tokens: number; cache_read_input_tokens: number; cache_creation_input_tokens: number }, r: number, o: number): number {
  return t.input_tokens + t.cache_creation_input_tokens + r * t.cache_read_input_tokens + o * t.output_tokens
}

/** This session's share of a usage limit: how far the limit moved per plan unit since the session first saw it, times
 * the session's plan units. Null until it moved; other sessions running at the same time count in, so it is inferred. */
export function sessionShare(l: Limit, b: Base | undefined, units: number | null): number | null {
  if (!b || units === null || b.w0 === undefined) return null
  const dp = l.percentUsed - b.p0
  const dw = units - b.w0
  return dp > 0 && dw > 0 ? (dp * units) / dw : null
}

async function planState($: EngineInterface): Promise<void> {
  const root = $.plugin.root
  const [id, cwd] = await Promise.all([$.session.id(), $.session.cwd()])
  for (const script of [`${root}/carpool/holdout_arm.py`, `${root}/holdout_arm.py`]) {
    if (!(await $.fs.exists(script))) continue
    const r = await $.process.run(['python3', '-I', script, id, cwd], { timeoutMs: 5000 })
    if (r.exitCode === 0) {
      const p = JSON.parse(r.stdout) as Plan
      await update($, plan, () => p)
    }
    return
  }
}
