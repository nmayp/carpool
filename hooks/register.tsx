// The Carpool band above the prompt: plan usage (5-hour and weekly windows), this session's context and cost, and
// what Carpool's plan does here (its levers, this session's arm, and what the plan's sessions realized so far).
// The plan figures come from carpool/holdout_arm.py, the same code the hooks use; nothing leaves the machine.
import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Base, Deliver, Limit, Meas, Plan, TextUsed, Usage } from '../types'

const usage = atom({ plugin: 'carpool', key: 'usage' } as const, null)
const plan = atom({ plugin: 'carpool', key: 'plan' } as const, null)
const isHidden = atom({ plugin: 'carpool', key: 'isHidden' } as const, false)
// the plan's levers are in this session's requests (policy arm, from its start or since its cache expired)
const isApplied = atom({ plugin: 'carpool', key: 'isApplied' } as const, false)

const LABEL: Record<string, string> = { five_hour: '5-hour', seven_day: 'weekly', spend_limit: 'spend' }

export function bar(percent: number, width = 10): string {
  const full = Math.max(0, Math.min(width, Math.round((percent / 100) * width)))
  return '▰'.repeat(full) + '▱'.repeat(width - full)
}

function pct(x: number): string {
  return `${Math.round(x * 100)}%`
}

export const SIGN = '𝗖 𝗔 𝗥 𝗣 𝗢 𝗢 𝗟'
// the band's sign in plain capitals, drawn bold: terminals differ on the width of the math letters above, and one
// (JetBrains') cut the sign to C A R P O
const BAND_SIGN = 'C A R P O O L'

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
      if ((await $.session.turns()) === 0) {
        await record($, p.files.delivered, names, true)
        await update($, isApplied, () => true)
        // the status was read before this record: these levers reach the session after all
        await update($, plan, old => old && { ...old, missing: (old.missing ?? []).filter(n => !names.includes(n)) })
      } else if (!names.some(n => p.missing?.includes(n))) {
        await update($, isApplied, () => true) // a reload: the session has had the levers from its start
      } else pending = true // began before the plugin loaded: wait for the cache to expire
    }
    await sizeChunk($).catch(() => undefined)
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
    if (e.tool.startsWith('mcp__')) seenServers.add(e.tool.split('__')[1] ?? '')
    if (!e.tool.startsWith('mcp__') || e.isDeferred || r.isDeferred) return r
    canDefer.add(e.tool) // one Claude Code keeps in front (a server's always-load tool): the only kind the deferral moves
    const keep = (await delivery($))?.defer?.keep
    if (!keep || keep.includes(e.tool)) return r
    deferredHere.add(e.tool) // Carpool's own deferral: one Claude Code already defers is not counted as saved
    return { ...r, isDeferred: true, ...(breakCache ? { breakPromptCache: true } : {}) } // still found by ToolSearch
  })

  // `$.settings.read` is a plugin's own read: the engine's skillListingMaxDescChars never passes through it, so trim
  // cuts the listing the model is sent instead, each description to the same length the setting gives.
  on('prompt.attachment', { type: 'skill_listing' }, async ($, e, next) => {
    const r = await next(e)
    if (typeof r.text !== 'string') return r
    const d = await delivery($)
    const p = await read($, plan)
    const cut = cutSkills(r.text, d?.trim?.skill_chars ?? SKILL_CHARS)
    const cpt = p?.chars_per_token ?? CHARS_PER_TOKEN
    skillCut = Math.max(0, r.text.length - cut.length) / cpt // tokens: what it cut, or what it would cut
    const base = d?.trim || levers(p).includes('trim') ? cut : r.text
    const used = textUsed(p)
    const cut2 = used ? cutUnusedSkills(base, used.skills, d?.text?.skill_chars ?? TEXT_SKILL_CHARS) : base
    textCut.skills = Math.max(0, base.length - cut2.length) / cpt
    return { ...r, text: d?.text ? cut2 : d?.trim ? cut : r.text }
  })

  // startup-text: the app's connector notes and deferred tool list, cut for servers your history never called
  on('prompt.attachment', { type: 'deferred_tools_delta' }, async ($, e, next) => {
    const r = await next(e)
    if (typeof r.text !== 'string') return r
    for (const s of serversIn(r.text)) seenServers.add(s)
    const p = await read($, plan)
    const used = textUsed(p)
    if (!used) return r
    const cut = cutDeferred(r.text, used.servers)
    textCut.deferred += Math.max(0, r.text.length - cut.length) / (p?.chars_per_token ?? CHARS_PER_TOKEN)
    return (await delivery($))?.text ? { ...r, text: cut } : r
  })

  on('prompt.attachment', { type: 'mcp_instructions_delta' }, async ($, e, next) => {
    const r = await next(e)
    if (typeof r.text !== 'string') return r
    const p = await read($, plan)
    const used = textUsed(p)
    if (!used) return r
    const cut = cutInstructions(r.text, used.servers, seenServers)
    textCut.instructions += Math.max(0, r.text.length - cut.length) / (p?.chars_per_token ?? CHARS_PER_TOKEN)
    return (await delivery($))?.text ? { ...r, text: cut } : r
  })

  on('prompt.submit', async ($, e, next) => {
    if (pending && (await $.session.usage()).promptCache?.isWarm === false) {
      pending = false
      breakCache = true
      $.ui.invalidate('tool.offer')
      $.ui.invalidate('tool.describe')
      const p = await read($, plan)
      if (p?.files) await record($, p.files.delivered, applies(p.deliver), false)
      await update($, isApplied, () => true)
    }
    return next(e)
  })

  on('session.measure', async ($, e, next) => {
    await measure($)
    return next(e)
  })

  // Every request, an agent's too, as the API counted it: what this session used, and on the main conversation's
  // requests what the text Carpool takes out would have added (read from the cache, or written where nothing was read).
  on('turn.step', async function* ($, e, next) {
    const r = yield* next(e)
    if (r.usage) await count($, r.usage, e.agentId === undefined)
    return r
  })

  on('turn.complete', async ($, e, next) => {
    if (e.agentId === undefined) breakCache = false // the main conversation's request went: the rewrite is done
    if (e.agentId === undefined) await sizeChunk($).catch(() => undefined) // a tool ToolSearch loaded is no longer saved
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
    // Counted on this chat's own requests once one went: the share Carpool saved, a row for the chat, and on a
    // claude.ai plan a row for each limit once it moves (this chat's share of it is inferred); else dollars. Before
    // that, the replay on your past chats.
    const isPlanMeter = u.limits.length > 0
    const k = counted(u.meas, p?.arm, isPlanMeter, p?.plan_weights, p?.plan_weight_set)
    const one = (x: number) => `${(100 * x).toFixed(1)}%` // the same figure the chat's row shows
    const head = k ? { note: `${k.isSaved ? 'saved' : 'would save'} ${one(k.share)} in this chat (likely ${one(k.range[0])} to ${one(k.range[1])})` }
      : compare(1, p, isPlanMeter)
    const from = k ? `counted on this chat's ${k.n} requests to Claude, ${isPlanMeter ? 'the way your plan counts' : 'at list price'}`
      : source(p, isPlanMeter)
    type Row = { key: string; label: string; without: number; withPlan: number; text: (x: number) => string; saved?: [number, number] }
    // the saved amount at each end of the share's range, for a chat that used `used`
    // (before a counted request, the replay's range)
    const est = p?.estimate
    const rg = k?.range ?? (isPlanMeter && est?.plan_range ? est.plan_range : est?.range) ?? undefined
    const savedRange = (used: number): [number, number] | undefined => rg ? (p?.arm === 'policy'
      ? [used * rg[0] / (1 - rg[0]), used * rg[1] / (1 - rg[1])]
      : [used * rg[0], used * rg[1]]) : undefined
    const rows: Row[] = []
    if (k && isPlanMeter) {
      rows.push({ key: 'chat', label: 'this chat', without: 100, withPlan: 100 * (1 - k.share), text: x => `${x.toFixed(1)}%`,
        saved: [100 * k.range[0], 100 * k.range[1]] })
    }
    const totals: { key: string; label: string; percent: number; isKnown: boolean }[] = []
    for (const l of isPlanMeter ? u.limits : []) {
      const x = sessionShare(l, u.base?.[l.kind], u.units ?? null)
      totals.push({ key: l.kind, label: `your ${LABEL[l.kind] ?? l.kind} limit, all your chats`, percent: l.percentUsed, isKnown: x !== null })
      if (x === null) continue
      const c = k ? { without: x * k.without, withPlan: x * k.withPlan } : compare(x, p, true)
      rows.push({ key: l.kind, label: `this chat, ${LABEL[l.kind] ?? l.kind} limit`, ...c, text: y => amount(y, '%'),
        saved: savedRange(p?.arm === 'policy' ? c.withPlan : c.without) })
    }
    if (!isPlanMeter && (k || u.usd > 0)) { // before a first request nothing is known: not even whether it is billed in dollars
      const c = k ? { without: u.usd * k.without, withPlan: u.usd * k.withPlan } : compare(u.usd, p)
      rows.push({ key: 'usd', label: "this chat's cost", ...c, text: y => amount(y, '$'),
        saved: savedRange(p?.arm === 'policy' ? c.withPlan : c.without) })
    }
    const isSaved = p?.arm === 'policy'
    // in the apps a black card, Carpool's black, so the white capitals read on a light theme too
    const card = e.surface === 'terminal' ? {} : { borderStyle: 'round', borderColor: BLACK, backgroundColor: BLACK, padding: 'md' } as const
    // the theme's own red and green in the terminal; on the black card fixed ones, as a light theme's are too dark there
    const [red, green] = e.surface === 'terminal' ? ['error', 'success'] : [RED, GREEN]
    // white on the apps' black card; in the terminal the theme's own text colour, white on a dark theme and dark on
    // a light one, where white would not show
    const ink = e.surface === 'terminal' ? 'text' : WHITE
    return (
      <Box flexDirection="column" gap="sm" {...card}>
        <Box gap="md" flexWrap="wrap">
          <Box flexShrink={0}><Text bold color={ink}>{BAND_SIGN}</Text></Box>
          <Box flexShrink={0}><Text bold color={ink}>{head.note.toUpperCase()}</Text></Box>
          <Button key="hide" label="HIDE" onPress={() => update($, isHidden, () => true)} />
        </Box>
        {from ? <Text bold color={ink}>{from.toUpperCase()}</Text> : null}
        {totals.map(t => ( // what the account's limit reads, as claude.ai's usage page shows it: every chat counts
          <Box key={`total-${t.key}`} gap="md" flexWrap="wrap">
            <Box flexShrink={0}><Text bold color={ink}>{t.label.toUpperCase()}</Text></Box>
            <Box flexShrink={0}><Text bold color={ink}>{`${bar(t.percent, BAR)} ${t.percent.toFixed(1)}% USED`}</Text></Box>
            {t.isKnown ? null : <Box flexShrink={0}><Text bold color={ink}>{"THIS CHAT'S PART SHOWS AFTER YOUR NEXT MESSAGE"}</Text></Box>}
          </Box>
        ))}
        {rows.map(r => (
          <Box key={r.key} gap="md" flexWrap="wrap">
            <Box flexShrink={0}><Text bold color={ink}>{r.label.toUpperCase()}</Text></Box>
            <Box flexShrink={0}><Text bold color={red} strikethrough={r.without > r.withPlan}>
              {`WITHOUT CARPOOL ${bar(100, BAR)} ${r.text(r.without)}`}
            </Text></Box>
            <Box flexShrink={0}><Text bold color={green}>{`WITH CARPOOL ${bar((100 * r.withPlan) / r.without, BAR)} ${r.text(r.withPlan)}`}</Text></Box>
            {r.without > r.withPlan
              ? <Box flexShrink={0}><Text bold color={green}>{`${isSaved ? 'SAVED' : 'WOULD SAVE'} ${r.text(r.without - r.withPlan)}${
                r.saved ? ` (LIKELY ${r.text(r.saved[0]).replace('≈', '')} TO ${r.text(r.saved[1]).replace('≈', '')})` : ''}`}</Text></Box> : null}
          </Box>
        ))}
      </Box>
    )
  })
}

const BAR = 12
const WHITE = '#ffffff'
const BLACK = '#000000'
const RED = '#ff5c5c'
const GREEN = '#3ddc84'

/** Dollars, or a share of a usage limit (about: other sessions in the window count too). */
export function amount(x: number, unit: string): string {
  return unit === '$' ? `$${x.toFixed(2)}` : `≈${x < 1 ? x.toFixed(2) : x.toFixed(1)}%`
}

let ready: Promise<void> | null = null
let pending = false // the plan's levers wait for this session's cache to expire
let breakCache = false // they go out with the next request, which rewrites the cache anyway
let measured = false
// tokens Carpool takes out of every main-conversation request here (or would, in the control arm): `chunk` sits in the
// part every chat starts with (tool definitions), cached across chats; the cut skill text sits in the chat's first
// message, after the part a new chat finds cached, so each chat writes it once
let chunk = 0
let skillCut = 0
// startup-text's part of the chat's first message, in tokens: what it cut (policy arm) or would cut (control arm)
const textCut = { skills: 0, deferred: 0, instructions: 0 }
const seenServers = new Set<string>()
const TEXT_SKILL_CHARS = 60
const deferredHere = new Set<string>()
// Claude Code already defers an MCP tool unless its server asks to always load it, and in auto or off mode loads them
// all whatever a hook answers: only an always-load tool can be moved, so the control arm counts only those
const canDefer = new Set<string>()
const SKILL_CHARS = 150
const TRIM_TOOL_TOKENS = 5070
const CHARS_PER_TOKEN = 2.97 // measured on real requests (carpool/holdout_arm.py)

/** The tokens the plan's levers take out of each request: trim's tools and cut skill descriptions, and the MCP tools
 * the start-up audit keeps behind ToolSearch until one is searched for. The control arm counts what they would. */
async function sizeChunk($: EngineInterface): Promise<void> {
  const p = await read($, plan)
  const isPolicy = p?.arm === 'policy'
  const names = levers(p)
  let n = 0
  if (names.includes('trim')) n += p?.trim_tool_tokens ?? TRIM_TOOL_TOKENS
  const keep = isPolicy ? p?.deliver?.defer?.keep : p?.startup_used
  if (names.includes('startup-audit') && keep) {
    const tools = (await $.session.usage({ breakdown: 'summary' })).context.breakdown?.mcpTools ?? []
    for (const t of tools) {
      if (isPolicy ? deferredHere.has(t.name) && !t.isLoaded : canDefer.has(t.name) && !keep.includes(t.name) && t.isLoaded) n += t.tokens
    }
  }
  chunk = n
}

async function count($: EngineInterface, t: TurnTokens, isMain: boolean): Promise<void> {
  const p = await read($, plan)
  const [rw, ow] = p?.plan_weights ?? [0.03, 4]
  const on = isMain && (p?.arm === 'control' || (p?.arm === 'policy' && (await read($, isApplied))))
  const c = on ? chunk : 0
  const ls = levers(p)
  const k = on ? (ls.includes('trim') ? skillCut : 0)
    + (ls.includes('startup-text') ? textCut.skills + textCut.deferred + textCut.instructions : 0) : 0
  const cr = t.cache_read_input_tokens
  const is1h = (t.ephemeral_1h_input_tokens ?? 0) > 0
  await update($, usage, old => {
    if (!old) return old
    const m: Meas = old.meas?.a !== undefined ? old.meas : { a: 0, cr: 0, o: 0, cw: 0, cr2: 0, wu: 0, su: 0, n: 0 }
    // the tool definitions are read whenever the request read the cache; the skill text once the cache reaches past
    // it, past what the chat's first request found cached (Test 2: the rule that matched real runs)
    const f = isMain && m.f === undefined ? cr : m.f
    const kRead = isMain && f !== undefined && m.f !== undefined && cr > f + k
    const written = (cr > 0 ? 0 : c) + (kRead ? 0 : k)
    const read = (cr > 0 ? c : 0) + (kRead ? k : 0)
    const meas = { a: m.a + t.input_tokens + t.cache_creation_input_tokens, cr: m.cr + cr, o: m.o + t.output_tokens,
      cw: m.cw + written, cr2: m.cr2 + read, wu: m.wu + listUnits(t),
      su: m.su + 0.1 * read + (is1h ? 2 : 1.25) * written, n: m.n + (on ? 1 : 0), f }
    return { ...old, units: (old.units ?? 0) + planUnits(t, rw, ow), meas }
  })
}

/** The plan's levers in this session's requests: what the plugin applies (policy arm), or would (control arm). */
function levers(p: Plan | null): string[] {
  return !p ? [] : p.arm === 'policy' ? applies(p.deliver) : p.arm === 'control' ? p.plan : []
}

type TurnTokens = { input_tokens: number; output_tokens: number; cache_read_input_tokens: number;
  cache_creation_input_tokens: number; ephemeral_1h_input_tokens?: number }

/** One request's tokens at list price, in input-price units (Claude's price ratios). */
export function listUnits(t: TurnTokens): number {
  const h = t.ephemeral_1h_input_tokens ?? 0
  return t.input_tokens + 1.25 * (t.cache_creation_input_tokens - h) + 2 * h + 0.1 * t.cache_read_input_tokens + 5 * t.output_tokens
}

/** The size of the text Carpool takes out, in tokens: trim's part measured on real requests (2.97 characters a token);
 * how that splits between tools and skill text, and Claude Code's own estimate for MCP tools, are not, so the count
 * is taken as right to within these factors. */
const SIZE = [0.9, 1.1]
const VARY = 0.02

/** Counted on this session's requests: the share Carpool saved (policy arm) or would save (control arm) with its range,
 * and the factors that turn what was used into without and with. The range runs over every weight pair the plan-meter
 * readings fit (on a claude.ai plan) and the size of the text taken out, widened by Claude's own variation from one run
 * to the next. Null before a counted request. */
export function counted(m: Meas | undefined, arm: string | undefined, isPlanMeter: boolean,
  point: [number, number] = [0.03, 4], set: [number, number][] = [point]) {
  if (!m || m.n === 0 || m.a === undefined) return null
  const isPolicy = arm === 'policy'
  const at = (r: number, o: number, f: number) => {
    const [w, s] = isPlanMeter ? [m.a + r * m.cr + o * m.o, f * (m.cw + r * m.cr2)] : [m.wu, f * m.su]
    return w > 0 ? (isPolicy ? s / (w + s) : s / w) : null
  }
  const share = at(point[0], point[1], 1)
  if (share === null) return null
  const all = (isPlanMeter ? set : [point]).flatMap(([r, o]) => SIZE.map(f => at(r, o, f) ?? share))
  // plus Claude's own run-to-run variation: 2 points each side (Test 2b: 9 of 10 fresh paired real runs inside)
  const range: [number, number] = [Math.max(0, Math.min(share, ...all) - VARY), Math.max(share, ...all) + VARY]
  return isPolicy
    ? { share, range, without: 1 / (1 - share), withPlan: 1, isSaved: true, n: m.n }
    : { share, range, without: 1, withPlan: 1 - share, isSaved: false, n: m.n }
}

/** A skill listing with each `- name: description` line's description cut to `chars` characters. */
export function cutSkills(text: string, chars: number): string {
  return text.split('\n').map(line => {
    const m = SKILL_LINE.exec(line)
    const [, head = '', , desc = ''] = m ?? []
    return m && desc.length > chars ? head + desc.slice(0, chars - 1).trimEnd() + '…' : line
  }).join('\n')
}

// `- name: description`, the name a plugin's `plugin:skill` too (carpool/start_text.py reads it the same way)
const SKILL_LINE = /^(\s*- ([^:\n]+(?::[^:\s]+)?): )(.*)$/

function skillUsed(name: string, used: string[]): boolean {
  const short = name.split(':').pop()
  return used.some(u => u === name || u.split(':').pop() === short)
}

/** startup-text: a skill your history never used keeps its name and `chars` characters of its description. */
export function cutUnusedSkills(text: string, used: string[], chars: number): string {
  return text.split('\n').map(line => {
    const m = SKILL_LINE.exec(line)
    if (!m) return line
    const [, head = '', name = '', desc = ''] = m
    return !skillUsed(name.trim(), used) && desc.length > chars ? head + desc.slice(0, chars - 1).trimEnd() + '…' : line
  }).join('\n')
}

const DEFERRED_LINE = /^mcp__([^_\s]+(?:_[^_\s]+)*?)__\S/

function serversIn(text: string): string[] {
  return text.split('\n').map(l => DEFERRED_LINE.exec(l)?.[1]).filter((s): s is string => !!s)
}

/** startup-text: the deferred tool list keeps your servers' tools by name and gives every other server one line. */
export function cutDeferred(text: string, servers: string[]): string {
  const out: (string | null)[] = []
  const counts = new Map<string, number>()
  const at = new Map<string, number>()
  for (const line of text.split('\n')) {
    const s = DEFERRED_LINE.exec(line)?.[1]
    if (s && !servers.includes(s)) {
      if (!at.has(s)) { at.set(s, out.length); out.push(null) }
      counts.set(s, (counts.get(s) ?? 0) + 1)
      continue
    }
    out.push(line)
  }
  for (const [s, i] of at) out[i] = `mcp__${s}__* (${counts.get(s)} tools; ToolSearch "+${s}" lists them)`
  return out.join('\n')
}

/** A server's name as its tools carry it. */
export function serverOf(name: string): string {
  return name.trim().replace(/[^A-Za-z0-9_-]/g, '_')
}

/** startup-text: the `## Server` notes of servers your history never called left out, with one line naming them;
 * only servers with tools here (`known`), so a section that names no server stays. */
export function cutInstructions(text: string, servers: string[], known: Set<string>): string {
  const parts = text.split(/^(?=## )/m)
  const left: string[] = []
  const kept = parts.filter(p => {
    const name = /^## (.+)/.exec(p)?.[1]
    const s = name ? serverOf(name) : ''
    if (name && !servers.includes(s) && known.has(s)) { left.push(name.trim()); return false }
    return true
  })
  if (!left.length) return text
  return kept.join('').replace(/\n+$/, '') + '\n\n## Left out\nNotes of servers your recent chats never used: '
    + left.join(', ') + '. Their tools still work; ToolSearch finds them.\n'
}

/** The servers and skills your history used: as the plugin applies startup-text (policy arm), or would (control). */
function textUsed(p: Plan | null): TextUsed | null {
  if (!p || !levers(p).includes('startup-text')) return null
  return p.arm === 'policy' ? p.deliver?.text ?? null : p.text_used ?? null
}

/** The plan's levers as the plugin applies them: trim, startup-audit when it has tools to keep loaded, startup-text
 * when the servers and skills your history used are recorded. */
export function applies(d: Deliver | undefined): string[] {
  return [d?.trim ? 'trim' : '', d?.defer ? 'startup-audit' : '', d?.text ? 'startup-text' : ''].filter(Boolean)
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
    if (canDefer.has(t.name) && !keep.has(t.name)) deferrable += t.tokens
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
