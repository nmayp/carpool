// The Carpool band above the prompt: plan usage (5-hour and weekly windows), this session's context and cost, and
// what Carpool's plan does here (its levers, this session's arm, and what the plan's sessions realized so far).
// The plan figures come from carpool/holdout_arm.py, the same code the hooks use; nothing leaves the machine.
import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register, SessionMessage } from 'claude-code'

import type { Base, Deliver, Limit, Meas, Plan, TextUsed, Usage } from '../types'

const usage = atom({ plugin: 'carpool', key: 'usage' } as const, null)
const plan = atom({ plugin: 'carpool', key: 'plan' } as const, null)
const isHidden = atom({ plugin: 'carpool', key: 'isHidden' } as const, false)
// the plan's levers are in this session's requests (policy arm, from its start or since its cache expired)
const isApplied = atom({ plugin: 'carpool', key: 'isApplied' } as const, false)
// `/carpool-band demo`: the band shows invented figures, to see how it looks
const demo = atom({ plugin: 'carpool', key: 'isDemo' } as const, false)
// what Carpool took out of this chat's text, kept across a reload of the plugin (its module's own variables start over,
// and a chat's skill listing, connector notes and tool list are sent once)
const cuts = atom({ plugin: 'carpool', key: 'cuts' } as const, null)
const reloadedFor = atom({ plugin: 'carpool', key: 'reloadedFor' } as const, null)

const LABEL: Record<string, string> = { five_hour: '5-Hour', seven_day: 'weekly', spend_limit: 'spend' }

export function bar(percent: number, width = 10): string {
  const full = Math.max(0, Math.min(width, Math.round((percent / 100) * width)))
  return '▰'.repeat(full) + '▱'.repeat(width - full)
}

function pct(x: number): string {
  return `${Math.round(x * 100)}%`
}

function share(x: number): string {
  return Math.abs(x) < 0.1 ? `${(x * 100).toFixed(1)}%` : `${Math.round(x * 100)}%` // as Python's .1% and .0%
}

function likely(r: [number, number] | null | undefined): string {
  return r ? `likely ${share(r[0])} to ${share(r[1])}` : 'range unknown'
}

/** `/carpool:status`, the same words as `carpool plan --now`: what this session cost with Carpool's plan and
 * without it, the saving always with its 90% range, and what could not be applied here. */
export const LEVERS_HINT = '/carpool:status --levers'
const MARK = 'C: CARPOOL'

/** This session's cost without Carpool's plan and with it, in any unit (dollars, a share of a usage limit), and the
 * note that says why: the policy arm paid `amount` with the plan, the control arm without it. */
export function compare(amount: number, p: Plan | null, isPlanMeter = false): { without: number; withPlan: number; note: string; isSaving: boolean } {
  const e0 = p?.estimate ?? null
  // On a claude.ai plan the saving in plan-meter units, the units its limits count, where the replay has it
  const e = e0 && isPlanMeter && e0.plan_saving != null ? { ...e0, saving: e0.plan_saving, range: e0.plan_range ?? null } : e0
  const live = p !== null && p.plan.length > 0 && !p.kill_switch && p.enabled
  if (!live || e === null || e.saving === null) {
    const note = p === null || !p.plan.length ? 'getting ready: reading your past chats'
      : p.kill_switch ? 'kill switch on: plain Claude Code'
        : !p.enabled ? `plan off: ${p.reason || 'disabled'}` : 'no estimate for this plan yet'
    return { without: amount, withPlan: amount, note, isSaving: false }
  }
  if (p.arm === 'policy' && p.missing?.length && p.waiting) {
    return { without: amount, withPlan: amount, note: 'saving starts after your next pause, so the cache is not paid twice', isSaving: false }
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

/** 'S% ± u' to 0.1 point, as `carpool savings` prints it (carpool/savings.py plus_minus_text): u rounded up, so the
 * printed range never leaves out part of the 90% range. */
export function plusMinus(saving: number, range: [number, number] | null | undefined): string {
  const s = Math.round(1000 * saving) / 10
  if (!range) return `${s.toFixed(1)}%`
  const u = Math.ceil(10 * Math.max(100 * range[1] - s, s - 100 * range[0]) - 1e-6) / 10
  return `${s.toFixed(1)}% ± ${u.toFixed(1)}`
}

/** Where the replayed saving comes from, as a title. */
export function sourceTitle(p: Plan | null): string {
  const e = p?.estimate
  const n = e?.n ? ` ${e.n}` : ''
  return e?.source === 'start' ? 'tested on other chats, as this machine has too few of its own yet'
    : e?.source === 'measured' ? `measured on your last${n} chats with and without Carpool` : `tested on your last${n} chats`
}

/** Where the saving comes from: measured on both arms, or replayed on your past chats, and in which units. */
export function source(p: Plan | null, isPlanMeter: boolean): string {
  const e = p?.estimate
  if (!e || e.saving === null) return ''
  const n = e.n ? ` ${e.n}` : ''
  const units = isPlanMeter && e.plan_saving != null ? 'counted the way your plan counts' : 'at list price'
  if (e.source === 'start') return `tested on other chats, as this machine has too few of its own yet, ${units}`
  return e.source === 'measured' ? `measured on your last${n} chats with and without Carpool, ${units}`
    : `tested on your last${n} chats, ${units}`
}

export function statusText(usd: number | null, p: Plan | null, levers = false): string {
  if (usd === null) return `${MARK}\n\n${caps('no cost reported for this session yet')}`
  const { without, withPlan, note } = compare(usd, p)
  const cut = note.indexOf(' (likely ')
  const head = cut > 0 ? `${caps(note.slice(0, cut))} · ${caps(note.slice(cut + 2, -1))}` : caps(note)
  const out = [`${MARK}   ${head}`, '', `Without   $${without.toFixed(2)}`, `With      $${withPlan.toFixed(2)}`]
  if (!levers) return (p?.view?.length ? [...out, '', `${DOT} ${LEVERS_HINT}`] : out).join('\n')
  for (const group of p?.view ?? []) {
    out.push('', `${caps(group.heading)}:`)
    for (const i of group.items) {
      const amount = i.saving !== null ? `${share(i.saving)} (${likely(i.range)})` : 'not measured'
      out.push(`· ${caps(`${i.title}: ${amount}, ${i.why}`)}`)
    }
  }
  return out.join('\n')
}

/** Takes the plan's levers into this session, where it has them to deliver. `late`: the plan came after the session
 * began (the plugin's first plan), so the first request's tool list is asked for again. */
async function takeUp($: EngineInterface, late: boolean): Promise<void> {
  const p = await read($, plan)
  const names = applies(p?.deliver)
  if (!p?.files || !names.length) return
  const u = await $.session.usage()
  // nothing sent yet (a slash command such as /reload-plugins can count as a turn): the levers go from the start
  const isFresh = (await $.session.turns()) === 0 || !(u.cost?.usd ?? 0)
  if (!isFresh && !late && !names.some(n => p.missing?.includes(n))) {
    await update($, isApplied, () => true) // a reload: the session has had the levers from its start
  } else if (isFresh || u.promptCache?.isWarm === false) { // nothing cached to lose: take them up now
    await record($, p.files.delivered, names, isFresh)
    await update($, isApplied, () => true)
    // the status was read before this record: these levers reach the session after all
    await update($, plan, old => old && { ...old, missing: (old.missing ?? []).filter(n => !names.includes(n)), waiting: false })
    if (late || !isFresh) { // the lists were already asked for: ask again, with the request that writes the cache anyway
      breakCache = true
      $.ui.invalidate('tool.offer')
      $.ui.invalidate('tool.describe')
    }
  } else { // its cache warm, or not known to be cold (no reading yet after a reload): wait until it is known cold
    pending = true
    await update($, plan, old => old && { ...old, waiting: true })
  }
}

/** clear-cold's mark on the compaction it starts, so its own hook answers that one and no other. */
export const CLEAR_MARK = 'carpool:clear-cold'
/** clear-cold keeps this many of the latest tool results whole. */
export const CLEAR_KEEP = 3
/** A result shorter than this many characters stays: a stub would save next to nothing. */
const CLEAR_MIN_CHARS = 600
/** Context, in tokens, past which a cold cache is cleared (the replay's best rules cleared past 30k to 60k). */
const CLEAR_AT = 60000
const CLEAR_STUB = '[Old tool output cleared by Carpool to save tokens. Run the tool again if you need it.]'

/** The transcript with tool results older than the last `keep` replaced by a stub; messages left whole keep their
 * handle (the engine's own), a changed one is rebuilt from its role, text and tool results. */
export function clearOld(messages: readonly SessionMessage[], keep: number): { messages: SessionMessage[]; cleared: number } {
  const ids: string[] = []
  for (const m of messages) for (const r of m.toolResults ?? []) ids.push(r.tool_use_id)
  const old = new Set(ids.slice(0, Math.max(0, ids.length - keep)))
  let cleared = 0
  const out = messages.map(m => {
    const rs = m.toolResults ?? []
    if (!rs.some(r => old.has(r.tool_use_id) && r.text.length >= CLEAR_MIN_CHARS)) return m
    const toolResults = rs.map(r => {
      if (!old.has(r.tool_use_id) || r.text.length < CLEAR_MIN_CHARS) return { tool_use_id: r.tool_use_id, text: r.text, isError: r.isError }
      cleared += 1
      return { tool_use_id: r.tool_use_id, text: CLEAR_STUB, isError: r.isError }
    })
    return { role: m.role, text: m.text, toolUses: [], toolResults }
  })
  return { messages: out, cleared }
}

/** clear-cold: once the main conversation's cache has expired, the next request writes the whole context anyway, so
 * Carpool clears old tool output first (its own compaction, no model call: nothing is paid for it). After each turn a
 * timer waits for the expiry; it clears then if no turn is running and the context is past CLEAR_AT tokens. Off
 * unless the plan delivers it. `~/.carpool/clear-next` holding `clear` clears at once at the end of a turn, whatever
 * the cache: the paired check's switch; its control arm writes `keep`, removed alike. */
async function clearCold($: EngineInterface, from: 'turn' | 'timer'): Promise<void> {
  const p = await read($, plan)
  if (!p?.files) return
  if (from === 'turn') {
    coldTimer?.cancel()
    coldTimer = undefined
    const flag = p.files.app.replace(/[^/]*$/, 'clear-next')
    const said = String(await $.fs.read(flag).catch(() => '')).trim()
    if (said) {
      await $.fs.remove(flag).catch(() => undefined)
      await logLine($, `clear-cold: switch says ${said}`).catch(() => undefined)
      if (said === 'clear') return compactCold($)
      return
    }
  }
  const rule = (await delivery($))?.clear_cold
  if (!rule) return
  const u = await $.session.usage()
  const at = u.promptCache?.expiresAt
  if (u.promptCache?.isWarm !== false) { // not expired yet: look again just after it does
    const left = at === undefined ? -1 : at - (await $.clock.now())
    if (left >= 0) coldTimer = $.clock.after(left + 5000, () => { void clearCold($, 'timer').catch(() => undefined) })
    return
  }
  if ((u.context.tokens ?? 0) < (rule.at || CLEAR_AT)) return
  await compactCold($)
}

async function compactCold($: EngineInterface): Promise<void> {
  const before = (await $.session.usage()).context.tokens ?? 0
  // queued, and run once the session is idle; the compaction it starts reaches this plugin's session.compact hook
  const r = await $.command.run({ command: 'compact', args: CLEAR_MARK }).catch(async (err: unknown) => {
    await logLine($, `clear-cold: refused (${String(err).slice(0, 160)})`).catch(() => undefined)
    return null
  })
  if (r) await logLine($, `clear-cold: ran, ${before} tokens before`).catch(() => undefined)
}
let coldTimer: { cancel: () => void } | undefined

/** keep-warm's request: a fork over the conversation as the main thread last sent it, which reads it all from the
 * cache and so starts its 5 minutes again. Named effort would rewrite the cache on some models: it asks for haste. */
export const WARM_PROMPT = 'Automatic cache check from the Carpool plugin, not from the person. You have no tools. '
  + 'Reply with the single word ok, at once, without thinking it over.'
/** At most this many refreshes in one tool call (about 59 minutes on the 5-minute cache), unless the plan says otherwise.
 * At list price a read is 0.05 of input a token and a 5-minute write 1.25, so twelve refreshes and the next request's
 * read cost about half of writing the conversation again: a call that outlasts them loses at most that. */
export const WARM_MAX = 12
/** A refresh goes this long before the cache would expire. */
const WARM_LEAD_S = 30
const FIVE_MIN = 300_000
const HOUR = 3_600_000

/** Whether keep-warm refreshes now: the plan delivers it, the cache is the 5-minute one and still warm, a tool call of
 * the main thread is still running, and this call has refreshes left. Only a tool call: its result always comes back
 * to the conversation, so a refresh is never paid for a chat nobody returns to. Refreshing an idle chat was measured
 * and lost (results/keep-warm): a terminal left open pays them for nothing, and a plugin cannot tell which chat will
 * be left. */
export function warmNext(s: { ttl?: string; isWarm?: boolean; tool?: boolean; count: number; max: number }): string {
  if (s.ttl !== '5m') return 'not the 5-minute cache'
  if (s.isWarm === false) return 'cache already expired'
  if (!s.tool) return 'no tool call running'
  if (s.count >= s.max) return 'call past its refreshes'
  return ''
}

/** keep-warm: on the 5-minute cache, while the main thread waits on a long tool call (a test run, a build, a helper
 * agent), one fork just before the cache expires reads the conversation, which keeps it cached for 5 more minutes; at
 * most `max` in one call. A call that ends sooner costs nothing; a fork that reads nothing is the last. */
async function keepWarm($: EngineInterface, from: 'tool' | 'timer'): Promise<void> {
  warmTimer?.cancel()
  warmTimer = undefined
  if (from === 'tool') warmCount = warmUntil = 0
  const rule = (await delivery($))?.keep_warm
  if (!rule) return
  const pc = (await $.session.usage()).promptCache
  // the engine's expiry moves with the chat's own requests; a refresh's is kept here
  let at = Math.max(pc?.expiresAt ?? 0, warmUntil)
  if (from === 'timer') {
    const isWarm = at > (await $.clock.now()) && (warmUntil > 0 || pc?.isWarm !== false)
    const why = warmNext({ ttl: pc?.ttl, isWarm, tool: warmTools > 0, count: warmCount, max: rule.max || WARM_MAX })
    if (why) return void await warmLog($, { stop: why, n: warmCount })
    const sent = await $.clock.now()
    const r = await $.model.fork({ prompt: WARM_PROMPT })
    warmCount += 1
    const u = 'usage' in r ? r.usage : undefined
    if (u) await countWarm($, u).catch(() => undefined)
    await warmLog($, { n: warmCount, read: u?.cache_read_input_tokens ?? 0, write: u?.cache_creation_input_tokens ?? 0,
      in: u?.input_tokens ?? 0, out: u?.output_tokens ?? 0, ...(r.isAnswered ? {} : { reason: r.reason }) })
    if (!u || u.cache_read_input_tokens === 0) return // nothing read: the cache was gone, or a fork cannot read it here
    at = warmUntil = Math.max(at, sent + FIVE_MIN)
  } else if (pc?.ttl !== '5m') return
  const left = at - (await $.clock.now()) - (rule.lead_s || WARM_LEAD_S) * 1000
  if (at > 0) warmTimer = $.clock.after(Math.max(0, left), () => { void keepWarm($, 'timer').catch(() => undefined) })
}

/** keep-warm's own trace, beside the band's: one line a refresh or stop (token counts only), the last 200 kept. */
async function warmLog($: EngineInterface, line: Record<string, unknown>): Promise<void> {
  const p = await read($, plan)
  if (!p?.files) return
  const file = p.files.app.replace(/[^/]*$/, 'keep-warm-log.jsonl')
  const old = String(await $.fs.read(file).catch(() => '')).split('\n').filter(Boolean).slice(-199)
  await $.fs.write(file, [...old, JSON.stringify({ at: new Date(await $.clock.now()).toISOString(), ...line })].join('\n') + '\n')
}

let warmTimer: { cancel: () => void } | undefined
let warmCount = 0 // refreshes in this tool call
let warmUntil = 0 // when the last refresh's read runs out
let warmTools = 0 // the main thread's tool calls running now

/** The plugin's first plan on a machine with none (carpool.plan.first): replayed from this machine's Claude Code
 * history, or the starting plan where there is none. Then this session takes it up. */
async function firstPlan($: EngineInterface, call = 'first()'): Promise<void> {
  const root = $.plugin.root
  if (!(await $.fs.exists(`${root}/carpool/plan.py`))) return
  const r = await $.process.run(['python3', '-I', '-c', `import sys; sys.path.insert(0, sys.argv[1]); from carpool.plan import first, auto; print(${call})`, root], { timeoutMs: 180000 })
  if (r.exitCode !== 0 || r.stdout.trim() === '0') return // a re-plan that changed nothing: nothing to take up
  await planState($)
  await takeUp($, true)
  await measure($, 'plan')
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const result = await next(e)
    await $.command.register({ name: 'carpool-band', description: 'Show or hide the Carpool band; "demo" shows invented figures' })
    ready = planState($).catch(() => undefined)
    await Promise.allSettled([measure($, 'start'), ready])
    await takeUp($, false)
    // no plan on this machine yet: the plugin makes the first one itself, in the background, so installing it is the
    // whole setup. A chat that has sent nothing by then gets the levers at once; one that has waits for a cold cache.
    if ((await read($, plan))?.arm === 'none') void firstPlan($).catch(() => undefined)
    // a plan made under older rules (or over a day ago) is re-planned in the background; quick when it is current
    else void firstPlan($, 'len(auto())').catch(() => undefined)
    const p = await read($, plan)
    const kept = await read($, cuts)
    if (kept) {
      skillCut = kept.skill
      textCut.skills = kept.text.skills
      // sizes per server; a count kept by an earlier build summed every copy Claude Code re-sent, so it starts over
      for (const [k, v] of Object.entries(kept.by?.deferred ?? {})) cutBy.deferred.set(k, v)
      for (const [k, v] of Object.entries(kept.by?.instructions ?? {})) cutBy.instructions.set(k, v)
      sumCuts(p?.chars_per_token ?? CHARS_PER_TOKEN)
      for (const n of kept.canDefer) canDefer.add(n)
      for (const n of kept.deferredHere) deferredHere.add(n)
    } else { // a new chat: nothing cut yet
      named.clear()
      skillCut = 0
      textCut.skills = 0
      cutBy.deferred.clear()
      cutBy.instructions.clear()
      sumCuts(CHARS_PER_TOKEN)
    }
    await sizeChunk($).catch(() => undefined)
    void follow($).catch(() => undefined) // Carpool's own copy looks for a newer commit, in the background
    return result
  })

  // The levers the plugin applies (carpool/holdout_arm.py MOD) in the plan's policy arm: before a session's first
  // request, or in one that began earlier once its prompt cache has expired, when the rewrite is paid anyway.
  on('tool.offer', async ($, e, next) => {
    if (e.for === 'list' && !named.has(e.tool) && (await delivery($))?.trim?.tools.includes(e.tool)) {
      return { isOffered: false, ...(breakCache ? { breakPromptCache: true } : {}) }
    }
    const r = await next(e) // a call the model makes anyway runs: trim only shortens the list
    return breakCache ? { ...r, breakPromptCache: true } : r
  })

  on('tool.describe', async ($, e, next) => {
    const r = await next(e)
    if (e.tool.startsWith('mcp__')) seenServers.add(e.tool.split('__')[1] ?? '')
    if (!e.tool.startsWith('mcp__') || e.isDeferred || r.isDeferred) return r
    if (!canDefer.has(e.tool)) { canDefer.add(e.tool); await saveCuts($) }
    canDefer.add(e.tool) // one Claude Code keeps in front (a server's always-load tool): the only kind the deferral moves
    const keep = (await delivery($))?.defer?.keep
    if (!keep || keep.includes(e.tool)) return r
    if (!deferredHere.has(e.tool)) { deferredHere.add(e.tool); await saveCuts($) }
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
    await saveCuts($)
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
    for (const [k, v] of deferredSizes(r.text, used.servers)) cutBy.deferred.set(k, v)
    sumCuts(p?.chars_per_token ?? CHARS_PER_TOKEN)
    await saveCuts($)
    return (await delivery($))?.text ? { ...r, text: cut } : r
  })

  on('prompt.attachment', { type: 'mcp_instructions_delta' }, async ($, e, next) => {
    const r = await next(e)
    if (typeof r.text !== 'string') return r
    const p = await read($, plan)
    const used = textUsed(p)
    if (!used) return r
    const cut = cutInstructions(r.text, used.servers, seenServers)
    for (const [k, v] of instructionSizes(r.text, cut)) cutBy.instructions.set(k, v)
    sumCuts(p?.chars_per_token ?? CHARS_PER_TOKEN)
    await saveCuts($)
    if (!(await delivery($))?.text) return r
    for (const [k, v] of leftOut(r.text, cut)) leftNotes.set(k, v) // given back when a chat reaches for the server
    return { ...r, text: cut }
  })

  // startup-text left a server's notes out because your recent chats never used it: the first time a chat reaches for
  // that server (ToolSearch names it, or one of its tools is called), its notes follow the result, once a thread.
  // keep-warm also bridges a long tool call of the main thread: its request waits for the result, and its cache could
  // expire meanwhile. A call that ends sooner costs nothing: the timer goes with it.
  on('tool.call', async ($, e, next) => {
    const main = e.agentId === undefined
    if (main && warmTools++ === 0) void keepWarm($, 'tool').catch(() => undefined)
    let r: Awaited<ReturnType<typeof next>>
    try {
      r = await next(e)
    } finally {
      if (main && --warmTools === 0) {
        warmTimer?.cancel() // the request that carries the result reads the cache itself
        warmTimer = undefined
      }
    }
    if (!leftNotes.size || typeof r.deny === 'string') return r
    const query = e.tool === 'ToolSearch' ? String((e as { query?: unknown }).query ?? '') : ''
    const thread = e.agentId ?? 'main'
    const give = reached(e.tool, query, [...leftNotes.keys()]).filter(s => !notesGiven.has(`${thread}:${s}`))
    if (!give.length) return r
    for (const s of give) notesGiven.add(`${thread}:${s}`)
    const notes = `Notes of the ${give.join(', ')} MCP server, left out at start-up because your recent chats never `
      + `used it:\n\n${give.map(s => leftNotes.get(s)).join('\n\n')}`
    return { ...r, context: [...(r.context ?? []), notes] }
  }).catch(($, e, next) => next(e)) // a failure here passes the call on as it settled: nothing runs twice

  on('prompt.submit', async ($, e, next) => {
    const asked = ((await delivery($))?.trim?.tools ?? []).filter(t => !named.has(t) && NAMES[t]?.test(e.text ?? ''))
    if (asked.length) { // the person asks for what trim left out: it comes back, even where that rewrites the cache
      for (const t of asked) named.add(t)
      if ((await $.session.turns()) > 0) breakCache = true
      $.ui.invalidate('tool.offer')
      await sizeChunk($).catch(() => undefined)
    }
    if (pending && (await $.session.usage()).promptCache?.isWarm === false) {
      pending = false
      breakCache = true
      $.ui.invalidate('tool.offer')
      $.ui.invalidate('tool.describe')
      const p = await read($, plan)
      if (p?.files) await record($, p.files.delivered, applies(p.deliver), false)
      await update($, isApplied, () => true)
      await planState($).catch(() => undefined) // the record is read back: the band stops saying it waits
    }
    return next(e)
  })

  // clear-cold: Carpool's own compaction, no model call. Every message stays; tool results older than the last few are
  // replaced by a line saying how to get them again. Only the compactions clearCold starts are answered here.
  on('session.compact', async ($, e, next) => {
    // never the user's own /compact text: the trace holds no prompts, only whether this is clear-cold's compaction
    await logLine($, `compact: ${e.trigger} ${e.instructions?.trim() === CLEAR_MARK ? 'clear-cold' : 'other'} ${e.agentId ?? 'main'} ${e.messages.length}`).catch(() => undefined)
    // started by clearCold through /compact (a plugin's own $.session.compact skips that plugin's own hooks)
    if (e.agentId === undefined) for (const k of [...notesGiven]) if (k.startsWith('main:')) notesGiven.delete(k)
    if (e.instructions?.trim() !== CLEAR_MARK || e.agentId !== undefined) return next(e)
    const out = clearOld(e.messages, (await delivery($))?.clear_cold?.keep ?? CLEAR_KEEP)
    await logLine($, `clear-cold: ${out.cleared} old tool results cleared`).catch(() => undefined)
    if (!out.cleared) return { skip: 'Carpool: no old tool output to clear' }
    return { messages: out.messages }
  })

  on('session.measure', async ($, e, next) => {
    await measure($, 'measure')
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
    await Promise.allSettled([measure($, 'turn'), planState($), measureStartup($)])
    const r = await next(e)
    if (e.agentId === undefined) void clearCold($, 'turn').catch(() => undefined)
    // a newer build installed: reload once the turn has ended, never inside it
    if (e.agentId === undefined) $.clock.after(3000, () => {
      void reloadForNewer($).catch(() => undefined)
      void follow($).catch(() => undefined)
    })
    return r
  })

  on('command.run', { command: 'carpool-band' }, async ($, e, next) => {
    if (e.args.trim().toLowerCase() === 'demo') {
      const isOn = await update($, demo, d => !d)
      await update($, isHidden, () => false)
      return { text: isOn ? 'Carpool band: the demo, invented figures. /carpool-band demo again for this chat.' : 'Carpool band: this chat.' }
    }
    const hidden = await update($, isHidden, h => !h)
    return { text: hidden ? 'Carpool band hidden; /carpool-band shows it again.' : 'Carpool band shown.' }
  })

  on('command.run', { command: 'carpool:status' }, async ($, e, next) => {
    const [u] = await Promise.all([$.session.usage(), planState($)])
    const text = statusText(u.cost?.usd ?? null, await read($, plan), /(^|\s)-*levers?\b/.test(e.args))
    return { text, isTextDisplayOnly: true }
  }).catch(($, e, next) => next(e)) // a failure here runs the command's text version instead

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    if (e.props.hasSurvey) return next(e)
    if (await read($, isHidden)) {
      await logLine($, 'not drawn: hidden with /carpool-band').catch(() => undefined)
      return next(e)
    }
    const isDemo = await read($, demo)
    const other = isDemo ? null : await newerCopy($, await read($, plan)).catch(() => null)
    if (other) {
      await logLine($, `not drawn: a newer copy of the band (${other}) runs in this chat`).catch(() => undefined)
      return next(e)
    }
    // no reading kept yet (a reload, or a start whose reading failed): read one now rather than draw nothing
    if (!isDemo && (await read($, usage)) === null) await measure($, 'render').catch(() => undefined)
    const p = isDemo ? DEMO_PLAN : await read($, plan)
    let u = isDemo ? DEMO_USAGE : await read($, usage)
    // a draw that sees no limits (the desktop app's after a reload) takes the last ones a reading saved, while they
    // last: a plan's band must not turn to dollars for want of a reading
    if (!isDemo && u && !u.limits.length) {
      const kept = await keptLimits($, p)
      const login = await planLogin($)
      if (kept.limits.length) u = { ...u, limits: kept.limits }
      // a plan's band stays one with no reading: the login says so, or (where the engine withholds the login) an
      // earlier reading on this machine had the limits
      if (!u.onPlan && (login === true || (login === undefined && kept.onPlan))) u = { ...u, onPlan: true }
    }
    if (u === null || (u.usd === null && !isPlan(u))) {
      await logLine($, u === null ? 'not drawn: no reading' : 'not drawn: no cost or limits reported yet').catch(() => undefined)
      return next(e)
    }
    const { Box, Button, Text } = $.ui.resolve(e)
    const v = simple(u, p)
    const demoWords = isDemo ? 'Demo, Invented Data' : ''
    const it = v.bars
    const cols = Math.max(20, Math.min(140, e.props.bodyColumns || 40))
    // a thin bar: the filled part in its blue, the rest a dim track
    const gauge = (key: string, percent: number, cells: number, color: string, size?: 'footnote') => {
      const [fill, rest] = thin(percent, cells)
      return (
        <Box key={key} flexWrap="nowrap">
          {fill ? <Text bold weight="bold" size={size} color={color}>{fill}</Text> : null}
          {rest ? <Text dimColor size={size}>{rest}</Text> : null}
        </Box>
      )
    }
    // a bar's figure, with ± the saving's 90% range beside the one that range moves
    const figure = (i: Item, side: 'without' | 'withPlan') =>
      `${i[side].text}${side === (i === v.app ? appRangeOn : v.rangeOn) && i.pm ? ` ${i.pm} (90% Range)` : ''}`
    // the app's pair: the ± on the side moved by this chat's saving (the reading itself is the other)
    const appRangeOn = p?.arm === 'policy' ? 'without' : 'withPlan'
    const art = (drawing: string[], size?: 'caption' | 'footnote') => (
      <Box key="art" mono flexDirection="column" flexShrink={0}>
        {drawing.map((row, i) => <Text key={`art${i}`} bold weight="bold" size={size} color={BLUE}>{row}</Text>)}
      </Box>
    )

    // The rows it may take: fewer while the prompt grows as it is typed in. What goes first as they shrink: the cars and
    // the big mark (the mark joins the title line), then the app's pair, then the note; the saving and the bars stay.
    const rows = Math.max(1, e.props.maxRows || 3)
    const unit = isPlan(u) ? 'plan' : 'usd'
    const drew = (q: typeof e.props) => ({ surface: e.surface, maxRows: q.maxRows, bodyRows: q.scroll?.bodyRows,
      isWorking: q.isWorking, isCollapsed: q.isCollapsed, keys: Object.keys(q) })
    lastRoom = { surface: e.surface, maxRows: e.props.maxRows, bodyColumns: e.props.bodyColumns, unit }
    if (e.surface !== 'terminal') {
      // The apps: the mark with the cars, what the bars count, the two bars (labels, bars and figures each a column, so
      // they line up), the saving with its range and the note; no Hide button (the apps draw every Button in their
      // own accent colour): /carpool-band hides the band everywhere.
      const wide = cols >= 50
      const cells = wide ? 20 : 12
      const bars = !!it && rows >= 3
      const showNote = !!v.note && rows >= 4
      const app = bars && v.app && rows >= 8 ? v.app : null // the lead-in note, its title, its pair and its note
      const full = rows >= (app ? 10 : 7)
      const drawnRows = bars && it ? [it.key, ...(app ? [app.key] : [])] : []
      await seen($, { ...lastRoom, isDemo, rows: drawnRows, showNote, drawn: full })
      await logLine($, 'render', { ...drew(e.props), shown: unit, isDemo, rows: drawnRows, note: showNote, cars: full }).catch(() => undefined)
      const mark = (size?: 'heading') => (
        <Box key="mark" flexShrink={0}>
          <Text size={size} weight="bold">C</Text>
          <Text size={size} weight="bold" color={BLUE}>:</Text>
          <Text size={size} weight="bold"> CARPOOL</Text>
        </Box>
      )
      const heading = [v.title, v.saving, demoWords].filter(Boolean).join(' · ')
      // two bars, labels, bars and figures each a column, so they line up
      const pair = (key: string, i: Item) => (
        <Box key={key} columnGap="sm" flexWrap="nowrap" alignItems="flex-start">
          <Box flexDirection="column" flexShrink={0}>
            <Text weight="bold">Without Carpool</Text>
            <Text weight="bold">With Carpool</Text>
          </Box>
          <Box mono flexDirection="column" flexShrink={0}>
            {gauge(`${key}-w`, i.without.percent, cells, SKY)}
            {gauge(`${key}-p`, i.withPlan.percent, cells, BLUE)}
          </Box>
          <Box flexDirection="column" flexShrink={0}>
            <Text weight="bold">{figure(i, 'without')}</Text>
            <Text weight="bold">{figure(i, 'withPlan')}</Text>
          </Box>
        </Box>
      )
      return (
        <Box flexDirection="column" gap={full ? 'sm' : 'xs'}>
          {full ? (
            <Box key="top" alignItems="flex-start" justifyContent="space-between" flexWrap="nowrap" columnGap="lg">
              <Box flexDirection="column" gap="xs" flexShrink={1}>
                {mark('heading')}
                <Text key="title" weight="bold">{heading}</Text>
              </Box>
              {art(wide ? CONVOY : CAR, 'footnote')}
            </Box>
          ) : (
            <Box key="top" columnGap="md" flexWrap="nowrap">
              {mark()}
              <Text key="title" weight="bold" wrap="truncate-end">{heading}</Text>
            </Box>
          )}
          {bars && it ? pair('bars', it) : null}
          {showNote ? <Text key="note" size="footnote" weight="bold">{v.note}</Text> : null}
          {app ? <Text key="app-title" weight="bold">{app.label}</Text> : null}
          {app ? pair('app', app) : null}
          {app && v.appNote ? <Text key="app-note" size="footnote" weight="bold">{v.appNote}</Text> : null}
        </Box>
      )
    }

    // The terminal, most needed first: the header with the saving, the bars with the range beside their figure, then
    // the note that leads into the app's pair, then that pair under its title with its own note (eight rows in all);
    // the cars (three rows beside the bars) only where a wide terminal has a row for them too, or beside both pairs.
    const bars = it && rows >= 3
    const showNote = !!v.note && rows >= 4
    const app = bars && v.app && rows >= 8 ? v.app : null
    const drawn = bars && cols >= 84 && rows >= (v.note ? 5 : 4)
    const cells = Math.max(10, Math.min(BAR, cols - 36 - (drawn ? CONVOY[0]!.length + 4 : 0)))
    const head = [v.title, v.saving, demoWords].filter(Boolean).join(' · ')
    const drawnRows = bars && it ? [it.key, ...(app ? [app.key] : [])] : []
    await seen($, { ...lastRoom, isDemo, rows: drawnRows, showNote, drawn })
    await logLine($, 'render', { ...drew(e.props), shown: unit, isDemo, rows: drawnRows, note: showNote, cars: !!drawn }).catch(() => undefined)
    const line = (key: string, name: string, i: Item, side: 'without' | 'withPlan', color: string) => (
      <Box key={key} paddingLeft={3}>
        <Text bold>{name.padEnd(18)}</Text>
        {gauge(`${key}-g`, i[side].percent, cells, color)}
        <Text bold wrap="truncate-end">{`  ${figure(i, side)}`}</Text>
      </Box>
    )
    const body = bars && it
      ? [line('without', 'Without Carpool', it, 'without', SKY), line('with', 'With Carpool', it, 'withPlan', BLUE),
        ...(showNote ? [<Text key="note" bold wrap="truncate-end">{v.note}</Text>] : []),
        ...(app ? [<Box key="app-title" paddingLeft={3}><Text bold wrap="truncate-end">{app.label}</Text></Box>,
          line('app-without', 'Without Carpool', app, 'without', SKY), line('app-with', 'With Carpool', app, 'withPlan', BLUE)] : [])]
      : []
    return (
      <Box flexDirection="column">
        <Box key="head" gap="lg">
          <Box flexShrink={0}>
            <Text bold weight="bold">C</Text>
            <Text bold weight="bold" color={BLUE}>:</Text>
            <Text bold weight="bold"> CARPOOL</Text>
          </Box>
          <Text bold wrap="truncate-end">{head}</Text>
          <Box flexGrow={1} />
          <Button key="hide" label="Hide" onPress={() => update($, isHidden, () => true)} />
        </Box>
        {drawn ? (
          <Box key="body" flexWrap="nowrap">
            <Box flexDirection="column" flexGrow={1} flexShrink={1}>{body}</Box>
            <Box flexShrink={0} paddingLeft={4}>{art(CONVOY)}</Box>
          </Box>
        ) : body}
        {app && v.appNote ? <Text key="app-note" bold wrap="truncate-end">{v.appNote}</Text> : null}
      </Box>
    )
  })
}

/** The look Onism's band set, kept to its bones: every word bold and capitalized in the theme's own black or white, no
 * ground of its own, blank space between the parts, and Carpool's blue only for a few marks: the colon of C:, the rows' numbers,
 * the dot before the command to run next, and two small cars (a carpool) drawn in blue braille in the band's corner. */
export const BLUE = '#1840ff' // Carpool's own blue (docs/assets/social-preview.svg)
const DOT = '●'
const BAR = 24
/** The two blues of the bars: Without Carpool a light sky blue, With Carpool Carpool's own. */
export const SKY = '#7db4ff'
/** A thin bar: the filled part and the track, as line characters, whole cells. */
export function thin(percent: number, cells: number): [string, string] {
  // anything above nothing shows at least one cell, so a small share of a limit is still seen
  const full = Math.max(percent > 0 ? 1 : 0, Math.min(cells, Math.round((percent / 100) * cells)))
  return ['━'.repeat(full), '─'.repeat(cells - full)]
}

const E = '⠀'
const BIG_CAR = ['⠀⢀⣀⣤⣒⣉⣉⣹⣉⣉⣉⣒⣤⣀⡀⠀', '⠾⠿⣟⣛⣻⠿⠿⠿⠿⠿⠿⣟⣛⣻⠷⠶', '⠀⠘⠿⠿⠿⠃⠀⠀⠀⠀⠘⠿⠿⠿⠃⠀']
const SMALL_CAR = ['⣠⣴⣮⣭⣽⣭⣥⣶⣄', '⠉⠳⠶⠞⠉⠳⠶⠞⠉']
/** A small car following a big one, three rows, every row the same number of cells. */
export const CONVOY = [E.repeat(11) + BIG_CAR[0], SMALL_CAR[0] + E.repeat(2) + BIG_CAR[1], SMALL_CAR[1] + E.repeat(2) + BIG_CAR[2]]
/** One car, for a narrow band. */
export const CAR = BIG_CAR

/** Every word with its first letter in capitals, as the band writes its words. Words with a digit, a command
 * (`/carpool:status`, `carpool plan --apply`) and flags stay as they are typed. */
export function caps(text: string): string {
  const parts = text.split(/(\bcarpool [a-z]+(?: --?[\w-]+)*|\/\S+|--?[\w-]+)/)
  return parts.map((part, i) => i % 2 ? part
    : part.replace(/(^'|\s'|^|[\s("≈])([a-z][^\s]*)/g, (_, before: string, word: string) =>
      before + (/\d/.test(word) ? word : word[0]!.toUpperCase() + word.slice(1)))).join('')
}

/** Words in lines of at most `n` characters. */
export function wrap(text: string, n: number): string[] {
  const out: string[] = []
  let cur = ''
  for (const word of text.split(/\s+/).filter(Boolean)) {
    if (cur && (cur + ' ' + word).length > n) { out.push(cur); cur = word } else cur = cur ? cur + ' ' + word : word
  }
  if (cur) out.push(cur)
  return out
}

/** One row of the band: a chat or a limit, what it cost without Carpool and with it, and what was saved. */
export type Item = { key: string; label: string; savedText: string; without: Level; withPlan: Level; pm?: string
  /** The figures themselves, and the saved part's 90% range. */
  raw?: { without: number; withPlan: number; saved?: [number, number] } }
/** The saving in one currency: its name, 'S% ± u', and the prices or weights it is counted at. */
export type Currency = { name: string; value: string; unit: string }
/** One of the account's limits, all its chats: how full it is, with a bar, and a note when this chat's part waits. */
export type Total = { key: string; text: string; label: string; short: string; percent: number; used: string; after: string }
/** One bar: its share of the row's full bar, in whole percent, and the figure it stands for. */
export type Level = { percent: number; text: string }

/** What the band says, in its own words: the saving and its range, where it comes from, a row per chat or limit, the
 * command to run next and what the account's limits read. */
export function model(u: Usage, p: Plan | null, isDemo = false) {
  // Counted on this chat's own requests once one went: the share Carpool saved, a row for the chat, and on a claude.ai
  // plan a row for each limit once it moves (this chat's share of it is inferred); else dollars. Before that, the
  // replay on your past chats.
  const isPlanMeter = isPlan(u)
  const k = counted(u.meas, p?.arm, isPlanMeter, p?.plan_weights, p?.plan_weight_set, p?.plan_write_1h)
  // The saving in both currencies, as `carpool savings` gives it: API dollars at list prices and plan usage at the
  // plan's weights, each with ± its 90% range, both from the same count (or the same replay before one)
  const kD = counted(u.meas, p?.arm, false)
  const kP = counted(u.meas, p?.arm, true, p?.plan_weights, p?.plan_weight_set, p?.plan_write_1h)
  const est = p?.estimate
  const isSaved = p?.arm === 'policy'
  const verb = isSaved ? 'saved' : 'would save'
  const weights = p?.plan_weight_set && p.plan_weight_set.length > 1 ? 'weights fit to your limits' : 'inferred weights'
  const live = compare(100, p, isPlanMeter)
  const isEst = !k && live.isSaving && est != null && est.saving != null
  const note = caps(k ? `${verb} by Carpool's plan, counted on this chat's ${k.n} requests`
    : isEst ? `${isSaved ? 'saves' : 'would save'}, ${sourceTitle(p)}` : live.note)
  const currency: Currency[] = k ? [
    { name: 'API Dollars', value: kD ? plusMinus(kD.share, kD.range) : 'Not Counted', unit: 'List Prices' },
    { name: 'Plan Usage', value: kP ? plusMinus(kP.share, kP.range) : 'Not Counted', unit: caps(weights) }]
    : isEst ? [
      { name: 'API Dollars', value: plusMinus(est!.saving!, est!.range), unit: 'List Prices' },
      { name: 'Plan Usage', value: est!.plan_saving != null ? plusMinus(est!.plan_saving, est!.plan_range ?? null) : 'Not Measured',
        unit: caps(weights) }]
      : []
  const lines = currency.map(c => `${c.name.padEnd(13)}${c.value} (${c.unit})`)
  const likely = ''
  const from = lines.length ? 'The ± Is A 90% Range. Negative Savings Mean Higher Cost.' : ''
  const rg = k?.range ?? (isPlanMeter && est?.plan_range ? est.plan_range : est?.range) ?? undefined
  const savedRange = (used: number): [number, number] | undefined => rg ? (isSaved
    ? [used * rg[0] / (1 - rg[0]), used * rg[1] / (1 - rg[1])]
    : [used * rg[0], used * rg[1]]) : undefined
  const items: Item[] = []
  const item = (key: string, label: string, without: number, withPlan: number, text: (x: number) => string, saved?: [number, number]) => {
    const plain = (x: number) => text(x).replace('≈', '')
    // ± as `carpool savings` gives it: from the saving as printed, rounded up to the printed precision
    const v = without - withPlan
    const step = 10 ** -((/\.(\d+)/.exec(plain(v))?.[1] ?? '').length)
    const shown = Math.round(v / step) * step
    const u = saved ? Math.ceil(Math.max(saved[1] - shown, shown - saved[0]) / step - 1e-6) * step : 0
    items.push({ key, label, without: { percent: 100, text: text(without) },
      withPlan: { percent: Math.round((100 * withPlan) / without), text: text(withPlan) },
      savedText: without > withPlan
        ? `${isSaved ? 'Saved' : 'Would Save'} ${text(v)}${saved ? ` ± ${plain(u)}` : ''}`
        : 'Nothing Saved Here',
      // the figure the saving's range moves: without Carpool where it was inferred (policy), with it (control)
      ...(saved ? { pm: `± ${plain(u)}` } : {}), raw: { without, withPlan, ...(saved ? { saved } : {}) } })
  }
  if (k && isPlanMeter) item('chat', 'This Chat', 100, 100 * (1 - k.share), x => `${x.toFixed(1)}%`, [100 * k.range[0], 100 * k.range[1]])
  const totals: Total[] = []
  for (const l of isPlanMeter ? u.limits : []) {
    const name = LABEL[l.kind] ?? l.kind
    const x = sessionShare(l, u.base?.[l.kind], u.units ?? null)
    const after = x === null ? "This Chat's Part Shows Once This Limit Moves" : ''
    totals.push({ key: l.kind, text: `${caps(`your ${name} limit, all your chats`)}: ${bar(l.percentUsed, 10)} ${l.percentUsed.toFixed(1)}% Used`
      + (after ? ` · ${after}` : ''), label: caps(`your ${name} limit`), short: caps(name), percent: l.percentUsed,
      used: `${l.percentUsed.toFixed(1)}% Used, All Chats`, after })
    if (x === null) continue
    const c = k ? { without: x * k.without, withPlan: x * k.withPlan } : compare(x, p, true)
    item(l.kind, `This Chat, ${caps(name)} Limit`, c.without, c.withPlan, y => amount(y, '%'), savedRange(isSaved ? c.withPlan : c.without))
  }
  if (!isPlanMeter && (k || u.usd! > 0)) { // before a first request nothing is known: not even whether it is billed in dollars
    const c = k ? { without: u.usd! * k.without, withPlan: u.usd! * k.withPlan } : compare(u.usd!, p)
    item('usd', "This Chat's Cost", c.without, c.withPlan, y => amount(y, '$'), savedRange(isSaved ? c.withPlan : c.without))
  }
  // Until this chat has a row of its own: the replay on your past chats, so the bars show from the start
  const pe = est && isPlanMeter && est.plan_saving != null ? { saving: est.plan_saving, range: est.plan_range ?? null } : est
  if (!items.length && live.isSaving && pe && pe.saving !== null && pe.saving !== undefined) {
    const sv = pe.saving
    items.push({ key: 'replay', label: caps(`your last ${est?.n ?? ''} chats, tested with and without Carpool`).replace('  ', ' '),
      without: { percent: 100, text: '100%' }, withPlan: { percent: Math.round(100 * (1 - sv)), text: share(1 - sv) },
      savedText: `${isSaved ? 'Saves' : 'Would Save'} ${pe.range ? plusMinus(sv, pe.range) : share(sv)}`,
      ...(pe.range ? { pm: `± ${Number(plusMinus(sv, pe.range).split(' ± ')[1])}%` } : {}) })
  }
  return { note, likely, lines, currency, from, items, totals, next: '/carpool:status --levers', isDemo }
}

/** What the band shows: one line that says what the bars count and what Carpool saved, and one pair of bars, without
 * Carpool and with it. On a claude.ai plan this chat's share of the 5-hour limit (until the limit moves, the bars in
 * the saving's proportion, their figures 'Counting'); with no plan limits this chat's cost in API dollars. Counted on
 * the chat's own requests; before the first one, what the replay on your past chats expects. */
/** The ± of a saved part `v` with its range, rounded up to the precision its figure prints at. */
function plusMinusOf(v: number, saved: [number, number], text: (x: number) => string): string {
  const plain = (x: number) => text(x).replace('≈', '')
  const step = 10 ** -((/\.(\d+)/.exec(plain(v))?.[1] ?? '').length)
  const shown = Math.round(v / step) * step
  return `± ${plain(Math.ceil(Math.max(saved[1] - shown, shown - saved[0]) / step - 1e-6) * step)}`
}

/** The 5-hour limit as the app shows it, every chat on the account: the reading itself on the side this chat used,
 * and on the other side that reading moved by what Carpool saved (or would have) in this chat; never this chat's saving
 * spread over the other chats, which may run without Carpool. The saved part is inferred from whole-point steps of the
 * limit, so its range widens by one step over the points moved. Until this chat's part is known that side reads
 * 'Counting' over an empty track. */
export function appPair(u: Usage, it: Item | null, isSaved: boolean): Item | null {
  const l = u.limits.find(x => x.kind === 'five_hour')
  if (!l) return null
  const now = l.percentUsed
  const reading = `${Number(now.toFixed(1))}%`
  const b = u.base?.five_hour
  const q = Number.isInteger(now) && Number.isInteger(b?.p0 ?? 0) ? 1 : 0.1 // the step the limit is read in
  const dp = b ? now - b.p0 : 0
  const r = it?.key === 'five_hour' ? it.raw : undefined
  const pct = (x: number) => Math.max(0, Math.min(100, x))
  const label = 'Your 5-Hour Limit In The App, All Chats'
  if (!r || dp <= 0) {
    const counting = { percent: 0, text: 'Counting' } // an empty track, as this chat's own pair: no level drawn yet
    const read = { percent: pct(now), text: reading }
    return { key: 'app-counting', label, savedText: '', without: isSaved ? counting : read, withPlan: isSaved ? read : counting }
  }
  const v = r.without - r.withPlan
  const [lo, hi] = r.saved ?? [v, v]
  const saved: [number, number] = [Math.max(0, lo * (1 - q / dp)), hi * (1 + q / dp)]
  const other = isSaved ? now + v : Math.max(0, now - v)
  const text = (x: number) => amount(x, '%')
  const otherLevel = { percent: pct(other), text: text(other) }
  const readLevel = { percent: pct(now), text: reading }
  return { key: 'app', label, savedText: '', pm: plusMinusOf(v, saved, text),
    without: isSaved ? otherLevel : readLevel, withPlan: isSaved ? readLevel : otherLevel }
}

export function simple(u: Usage, p: Plan | null): { title: string; saving: string; note: string; appNote: string; bars: Item | null;
  rangeOn: 'without' | 'withPlan'; app: Item | null } {
  const m = model(u, p)
  const isPlanMeter = isPlan(u)
  const k = counted(u.meas, p?.arm, isPlanMeter, p?.plan_weights, p?.plan_weight_set, p?.plan_write_1h)
  const by = (key: string) => m.items.find(i => i.key === key)
  // on a plan, the 5-hour limit only: before this chat's part of it is known, the bars keep the saving's proportion
  // and their figures say it is still counting
  const near = by('chat') ?? by('replay')
  // on the limit's own scale, as the app's pair below it: short bars on a long track (empty until this chat's part is known)
  const five = by('five_hour')
  const onLimit = (i: Item): Item => i.raw ? { ...i, without: { ...i.without, percent: Math.min(100, i.raw.without) },
    withPlan: { ...i.withPlan, percent: Math.min(100, i.raw.withPlan) } } : i
  const it = isPlanMeter ? (five && onLimit(five)) ?? (near && { ...near, key: 'five_hour-counting',
    without: { percent: 0, text: 'Counting' }, withPlan: { percent: 0, text: 'Counting' }, pm: undefined })
    : by('usd') ?? by('replay')
  const isSaved = p?.arm === 'policy'
  const est = p?.estimate
  const sv = isPlanMeter && est?.plan_saving != null ? est.plan_saving : est?.saving
  // the saving always with ± its 90% range, as `carpool savings` gives it
  const saving = k ? `${isSaved ? 'Saved' : 'Would Save'} ${(100 * k.share).toFixed(1)}%`
    : it && sv != null ? `Expected To Save ${share(sv)}` : ''
  // the ± goes beside the figure the saving's range moves: the one without Carpool where it was inferred (the policy
  // arm's limit or dollars), else the one with it
  const rangeOn = isSaved && it && (it.key === 'five_hour' || it.key === 'usd') ? 'without' : 'withPlan'
  if (!it) return { title: m.note, saving: '', note: '', appNote: '', bars: null, rangeOn, app: null }
  const title = isPlanMeter ? "This Chat's Part Of Your 5-Hour Limit" : it.key === 'usd' ? "This Chat's Cost" : 'This Chat'
  // the app's figure is the whole account's: every chat on it counts there, with Carpool or without
  const note = isPlanMeter ? "If This Differs From The App's, Your Other Chats Count There Too" : ''
  // under the app's pair: its saving is a smaller share, as the chats without Carpool count there too
  const appNote = isPlanMeter ? 'If These Savings Are Smaller, Remember That Not All Your Chats Have Carpool' : ''
  return { title, saving, note, appNote, bars: it, rangeOn, app: isPlanMeter ? appPair(u, it, isSaved) : null }
}

/** `/carpool-band demo`: invented figures, for a look at the band before a chat has any. */
const DEMO_PLAN = {
  format: 'carpool-band/1', project: 'demo', arm: 'policy', workflow: 'claude-code:*',
  levers: ['clear-cold', 'startup-audit', 'startup-text', 'trim'],
  plan: ['clear-cold', 'startup-audit', 'startup-text', 'trim'], trial: [], enabled: true, share_pct: 95, reason: '', saving: null,
  kill_switch: false, arms: {}, missing: [], estimate: { saving: 0.19, range: [0.18, 0.27], source: 'replay', n: 17, plan_saving: 0.23, plan_range: [0.21, 0.37] },
} as unknown as Plan
const DEMO_USAGE: Usage = {
  limits: [{ kind: 'five_hour', percentUsed: 23 }, { kind: 'seven_day', percentUsed: 41 }], contextPercent: 30, usd: 1.2, units: 400000,
  base: { five_hour: { p0: 20, w0: 100000 }, seven_day: { p0: 40, w0: 100000 } },
  // 38 requests: 400k plan units of which Carpool took out what would have been 93k more
  meas: { a: 250000, cr: 2500000, o: 18000, cw: 30000, cr2: 2100000, wu: 600000, su: 90000, n: 38, f: 20000 },
}

/** Dollars, or a share of a usage limit (about: other sessions in the window count too). */
export function amount(x: number, unit: string): string {
  return unit === '$' ? `$${x.toFixed(2)}` : `≈${x < 1 ? x.toFixed(2) : x.toFixed(1)}%`
}

let ready: Promise<void> | null = null
let pending = false // the plan's levers wait for this session's cache to expire
/** A paired benchmark's arm, read at session start from the checkout it runs (BENCH_ARM); null in ordinary use. */
let bench: { arm: 'policy' | 'control'; levers: string[] } | null = null
/** Only a benchmark's own commits carry this file: one names the policy arm (and, after it, the levers it tests; every
 * lever when none is named), the other the control arm. `plan` after the arm keeps the arm only: the levers and the
 * usage profile are the chat's own plan's, as a fresh chat with no history gets them. It is read at session start,
 * before any request, as a plan is, so both arms start the way a chat with a plan does. */
export const BENCH_ARM = 'bench/claude-code/arm'
/** What a benchmark's arm file sets for carpool/holdout_arm.py: the arm, and unless the file says `plan`, the levers
 * it tests with the benchmark's own usage profile. */
export function benchEnv(b: { arm: 'policy' | 'control'; levers: string[] }, root: string): Record<string, string> {
  if (b.levers.includes('plan')) return { CARPOOL_ARM: b.arm }
  return { CARPOOL_ARM: b.arm, CARPOOL_BENCH: b.levers.join('+') || '1', CARPOOL_BENCH_USED: `${root}/bench/claude-code/used.json` }
}
async function benchArm($: EngineInterface): Promise<{ arm: 'policy' | 'control'; levers: string[] } | null> {
  const f = `${$.plugin.root}/${BENCH_ARM}`
  if (!(await $.fs.exists(f))) return null
  const [a, ...levers] = String(await $.fs.read(f).catch(() => '')).trim().split(/\s+/)
  return a === 'policy' || a === 'control' ? { arm: a, levers: a === 'policy' || levers.includes('plan') ? levers : [] } : null
}
let breakCache = false // they go out with the next request, which rewrites the cache anyway
let measured = false
// The tools trim leaves out, by the words that ask for them; named: those asked for in this chat, offered again
const NAMES: Record<string, RegExp> = {
  Workflow: /\bultracode\b|\bworkflow tool\b|\b(dynamic|multi-agent) workflows?\b|\b(run|start|use|launch|write) an? workflow\b/i,
  ScheduleWakeup: /(^|\s)\/loop\b|\bschedule ?wake-?up\b/i,
  ReportFindings: /(^|\s)\/(code-)?review\b|\breport ?findings\b/i,
  ListAgents: /\blist ?agents\b/i,
}
const named = new Set<string>()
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

async function saveCuts($: EngineInterface): Promise<void> {
  await update($, cuts, () => ({ skill: skillCut, text: { ...textCut }, canDefer: [...canDefer], deferredHere: [...deferredHere],
    by: { deferred: Object.fromEntries(cutBy.deferred), instructions: Object.fromEntries(cutBy.instructions) } }))
}

/** What startup-text cuts, in characters, by the servers an attachment names. Claude Code sends a server's tool list
 * and notes again after a compaction or a reconnect: the newest size replaces the old, never adds to it, since the
 * prompt holds the text once. */
const cutBy = { deferred: new Map<string, number>(), instructions: new Map<string, number>() }

/** The characters startup-text takes out of a deferred tool list, by server: a server your history never used keeps
 * one line in place of its tools; one it used keeps them all (0, in case an earlier copy was cut). */
export function deferredSizes(text: string, used: string[]): Map<string, number> {
  const out = new Map<string, number>()
  const counts = new Map<string, number>()
  for (const line of text.split('\n')) {
    const s = DEFERRED_LINE.exec(line)?.[1]
    if (!s) continue
    out.set(s, (out.get(s) ?? 0) + (used.includes(s) ? 0 : line.length + 1))
    counts.set(s, (counts.get(s) ?? 0) + 1)
  }
  for (const [s, n] of out) {
    if (!used.includes(s)) out.set(s, Math.max(0, n - (`mcp__${s}__* (${counts.get(s)} tools; ToolSearch "+${s}" lists them)`.length + 1)))
  }
  return out
}

/** The characters startup-text takes out of the connectors' notes, by server: the `## Server` part it leaves out. */
export function instructionSizes(text: string, cut: string): Map<string, number> {
  const out = new Map<string, number>()
  const kept = new Set([...cut.matchAll(/^## (.+)/gm)].map(x => x[1]))
  for (const part of text.split(/^(?=## )/m)) {
    const name = /^## (.+)/.exec(part)?.[1]
    if (name) out.set(serverOf(name), kept.has(name) ? 0 : part.length)
  }
  return out
}

function sumCuts(cpt: number): void {
  const sum = (m: Map<string, number>) => [...m.values()].reduce((a, b) => a + b, 0) / cpt
  textCut.deferred = sum(cutBy.deferred)
  textCut.instructions = sum(cutBy.instructions)
}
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
  if (names.includes('trim')) {
    n += p?.trim_tool_tokens ?? TRIM_TOOL_TOKENS
    for (const t of named) n -= p?.trim_tool_each?.[t] ?? 0
  }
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
  const [h] = p?.plan_write_1h ?? W1H
  const on = isMain && (p?.arm === 'control' || (p?.arm === 'policy' && (await read($, isApplied))))
  const c = on ? chunk : 0
  const ls = levers(p)
  const k = on ? (ls.includes('trim') ? skillCut : 0)
    + (ls.includes('startup-text') ? textCut.skills + textCut.deferred + textCut.instructions : 0) : 0
  const cr = t.cache_read_input_tokens
  const cw = t.cache_creation_input_tokens
  const h1 = t.ephemeral_1h_input_tokens ?? 0
  const is1h = h1 > 0
  const rr = readRatio(t.model)
  // the 5-minute cache lever: in the policy arm where this chat writes for 5 minutes (the launcher set it), in the
  // control arm where it writes for an hour (the lever would make it 5 minutes); a request that wrote nothing is the same
  // the request's lifetime, where the API named it (absent where it names none: then the lever is not counted)
  const ttl = h1 > 0 ? '1h' : (t.ephemeral_5m_input_tokens ?? 0) > 0 ? '5m' : undefined
  const isPolicy = p?.arm === 'policy'
  const u1 = await read($, usage)
  const tl = isMain ? ttl ?? u1?.meas?.tl : u1?.meas?.tl
  const five = on && [...ls, ...(isPolicy ? p?.levers ?? [] : [])].some(n => n === 'cache-5m' || n === 'keep-warm')
    && tl === (isPolicy ? '5m' : '1h')
  const now = await $.clock.now()
  // a count that starts after the chat's first turn (the band loaded late, or a new build) finds the text in the cache
  const u0 = await read($, usage)
  const isLate = isMain && !(u0?.meas?.a !== undefined && sameCount(u0.meas.b)) && (await $.session.turns()) > 0
  await update($, usage, old => {
    if (!old) return old
    // a count an earlier build of the band made starts over: its rules may have been wrong
    const m: Meas = old.meas?.a !== undefined && sameCount(old.meas.b) ? old.meas
      : { a: 0, cr: 0, o: 0, cw: 0, cr2: 0, wu: 0, su: 0, n: 0, b: COUNT }
    // the tool definitions are read whenever the request read the cache; the skill text once the cache reaches past
    // it, past what the cache held when the text was last sent (Test 2: the rule that matched real runs). The text
    // goes out again on a chat's first request and after a compaction, when the cache holds less than it did: from
    // there it is written once and then read, never written on every request.
    const isNew = isMain && !isLate && (m.f === undefined || cr < m.f)
    const f = isNew ? cr : isLate && m.f === undefined ? Math.max(0, cr - k - 1) : m.f
    const kRead = isMain && !isNew && f !== undefined && cr > f + k
    const written = (cr > 0 ? 0 : c) + (kRead ? 0 : k)
    const read = (cr > 0 ? c : 0) + (kRead ? k : 0)
    // the lifetime the text would have been written on without Carpool: an hour where this request wrote for an hour,
    // or where Carpool's own lever made it five minutes; else the chat's last known one
    const l1 = !isMain ? false : cw > 0 ? is1h || (five && isPolicy) : m.l1 ?? false
    // the 5-minute lever, this main request on both lifetimes: a pause over five minutes and under an hour finds the
    // 5-minute cache gone and the hour-long one still holding what the last request left
    let [wW5, wR, oW1, oR] = [m.wW5 ?? 0, m.wR ?? 0, m.oW1 ?? 0, m.oR ?? 0]
    if (five) {
      const gap = m.t5 !== undefined ? now - m.t5 : undefined
      const lapse = gap !== undefined && gap > FIVE_MIN && gap <= HOUR && (m.c5 ?? 0) > 0
      if (isPolicy) {
        // with Carpool: what went, on the 5-minute cache; without: the hour-long cache read what the last request left
        const r1 = lapse ? Math.max(cr, m.c5 ?? 0) : cr
        wW5 += cw; wR += cr; oW1 += lapse ? Math.max(0, cr + cw - r1) : cw; oR += r1
      } else {
        // without Carpool: what went, on the hour-long cache; with: the 5-minute one would have written it all again.
        // The text Carpool would take out is left out of both: its saving is counted above, whole
        const [w, r] = [Math.max(0, cw - written), Math.max(0, cr - read)]
        oW1 += w; oR += r; wW5 += lapse ? w + r : w; wR += lapse ? 0 : r
      }
    }
    const meas: Meas = { a: m.a + t.input_tokens + cw - h1, a1: (m.a1 ?? 0) + h1, cr: m.cr + cr, o: m.o + t.output_tokens,
      cw: m.cw + (l1 ? 0 : written), cw1: (m.cw1 ?? 0) + (l1 ? written : 0), cr2: m.cr2 + read, wu: m.wu + listUnits(t),
      su: m.su + rr * read + (l1 ? 2 : 1.25) * written, n: m.n + (on ? 1 : 0), f, b: COUNT, rr: isMain ? rr : m.rr ?? rr,
      wW5, wR, oW1, oR, kw: m.kw, t5: isMain ? now : m.t5, c5: isMain ? cr + cw : m.c5, l1: isMain ? l1 : m.l1,
      tl: isMain ? ttl ?? m.tl : m.tl }
    return { ...old, units: (old.units ?? 0) + planUnits(t, rw, ow, h), meas }
  })
  await trace($, 'request').catch(() => undefined)
}

/** keep-warm's refresh, counted against the 5-minute lever: the hour-long cache would not have needed it. */
async function countWarm($: EngineInterface, u: { input_tokens: number; cache_creation_input_tokens: number;
  cache_read_input_tokens: number; output_tokens: number }): Promise<void> {
  const p = await read($, plan)
  const [rw, ow] = p?.plan_weights ?? [0.03, 4]
  await update($, usage, old => {
    if (!old?.meas || !sameCount(old.meas.b)) return old
    const [i, w, r, o] = old.meas.kw ?? [0, 0, 0, 0]
    return { ...old, units: (old.units ?? 0) + planUnits({ ...u }, rw, ow),
      meas: { ...old.meas, kw: [i + u.input_tokens, w + u.cache_creation_input_tokens, r + u.cache_read_input_tokens, o + u.output_tokens] as [number, number, number, number] } }
  })
}

/** The plan's levers in this session's requests: what the plugin applies (policy arm), or would (control arm). */
function levers(p: Plan | null): string[] {
  return !p ? [] : p.arm === 'policy' ? applies(p.deliver) : p.arm === 'control' ? p.plan : []
}

type TurnTokens = { input_tokens: number; output_tokens: number; cache_read_input_tokens: number;
  cache_creation_input_tokens: number; ephemeral_1h_input_tokens?: number; ephemeral_5m_input_tokens?: number; model?: string }

/** A cache read at list price, as a share of the model's input price (platform.claude.com pricing, read 2026-12-23):
 * 0.025 on Claude Fable and Mythos 5.1 and 5.2, 0.05 on Claude Opus and Sonnet 5.5 and 5.6, 0.1 on every other model.
 * Every model writes the 5-minute cache at 1.25, the hour-long one at 2, and outputs at 5. carpool/claude_prices.py is the same
 * table. A model this table does not name is priced at 0.1, the standard rate. */
export function readRatio(model: string | undefined): number {
  if (/claude-(fable|mythos)-5-[12](?![0-9])/.test(model ?? '')) return 0.025
  if (/claude-(opus|sonnet)-5-[56](?![0-9])/.test(model ?? '')) return 0.05
  return 0.1
}

/** One request's tokens at list price, in units of its model's input price. */
export function listUnits(t: TurnTokens): number {
  const h = t.ephemeral_1h_input_tokens ?? 0
  return t.input_tokens + 1.25 * (t.cache_creation_input_tokens - h) + 2 * h + readRatio(t.model) * t.cache_read_input_tokens
    + 5 * t.output_tokens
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
  point: [number, number] = [0.03, 4], set: [number, number][] = [point], w1h: [number, number, number] = W1H) {
  if (!m || m.n === 0 || m.a === undefined) return null
  const isPolicy = arm === 'policy'
  const [ki, kw, kr, ko] = m.kw ?? [0, 0, 0, 0]
  const rr = m.rr ?? 0.1 // the chat's model's read price: keep-warm's refreshes and the 5-minute lever's reads
  const at = (r: number, o: number, f: number, h: number) => {
    // used: what this chat's requests and keep-warm's refreshes cost; text: what the text taken out would have cost;
    // cache: what the 5-minute lever saved (or cost) against the hour-long cache, keep-warm's refreshes paid out of it
    const [w, text, cache] = isPlanMeter
      ? [m.a + h * (m.a1 ?? 0) + r * m.cr + o * m.o + ki + kw + r * kr + o * ko,
        f * (m.cw + h * (m.cw1 ?? 0) + r * m.cr2),
        h * (m.oW1 ?? 0) + r * (m.oR ?? 0) - (m.wW5 ?? 0) - r * (m.wR ?? 0) - (ki + kw + r * kr + o * ko)]
      : [m.wu + ki + 1.25 * kw + rr * kr + 5 * ko, f * m.su,
        2 * (m.oW1 ?? 0) + rr * (m.oR ?? 0) - 1.25 * (m.wW5 ?? 0) - rr * (m.wR ?? 0) - (ki + 1.25 * kw + rr * kr + 5 * ko)]
    const s = text + cache
    return w > 0 && (!isPolicy || w + s > 0) ? (isPolicy ? s / (w + s) : s / w) : null
  }
  const share = at(point[0], point[1], 1, w1h[0])
  // a saving of all the chat or more cannot be: the count went wrong, so the band shows the replay instead
  if (share === null || share >= 1) return null
  const hs = isPlanMeter ? w1h : [w1h[0]]
  const all = (isPlanMeter ? set : [point]).flatMap(([r, o]) => SIZE.flatMap(f => hs.map(h => at(r, o, f, h) ?? share)))
  // plus Claude's own run-to-run variation: 2 points each side (Test 2b: 9 of 10 fresh paired real runs inside); a
  // saving that may be a cost keeps its range below zero
  const low = Math.min(share, ...all) - VARY
  const range: [number, number] = [low < 0 && Math.min(share, ...all) < 0 ? low : Math.max(0, low), Math.max(share, ...all) + VARY]
  if (range[1] >= 1) return null // nor can its range reach all of it
  return isPolicy
    ? { share, range, without: 1 / (1 - share), withPlan: 1, isSaved: true, n: m.n }
    : { share, range, without: 1, withPlan: 1 - share, isSaved: false, n: m.n }
}

/** A skill listing with each `- name: description` line's description cut to `chars` characters. */
export function cutSkills(text: string, chars: number): string {
  return text.split('\n').map(line => {
    const m = SKILL_LINE.exec(line)
    const [, head = '', , desc = ''] = m ?? []
    return m && desc.length > chars ? head + shorten(desc, chars) : line
  }).join('\n')
}

// "Use this skill whenever the user wants to " and the like: dropped before a description is cut, so the characters
// kept say what the skill is for (the PDF skill kept "Use this skill whenever the user wants to do anything with P…")
const USE_WHEN = /^(?:Use|Read|Invoke|Load|Call|Apply|Trigger)\b[^.:;]{0,80}?\b(?:whenever|when|any time|anytime|if|for|before)\b\s*(?:the user|users|a user|someone|you)?\s*(?:wants?|asks?|needs?|is|are)?\s*(?:to|for|about)?\s*/i

/** A description cut to `chars` characters, its opening use-when phrase dropped first (carpool/start_text.py alike). */
export function shorten(desc: string, chars: number): string {
  const rest = desc.replace(USE_WHEN, '')
  const s = rest !== desc && rest.length >= 20 ? rest.charAt(0).toUpperCase() + rest.slice(1) : desc
  return s.length > chars ? s.slice(0, chars - 1).trimEnd() + '…' : s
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
    return !skillUsed(name.trim(), used) && desc.length > chars ? head + shorten(desc, chars) : line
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

/** startup-text's left-out notes, by server, and the threads (`agentId:server`, `main:server`) they were given to. */
const leftNotes = new Map<string, string>()
const notesGiven = new Set<string>()

/** The `## Server` sections of `text` that `cut` left out, by server. */
export function leftOut(text: string, cut: string): Map<string, string> {
  const out = new Map<string, string>()
  for (const part of text.split(/^(?=## )/m)) {
    const name = /^## (.+)/.exec(part)?.[1]
    if (name && !cut.includes(part.trim())) out.set(serverOf(name), part.trim())
  }
  return out
}

/** The servers among `servers` a tool call reaches: an MCP tool's own server, or those a ToolSearch query names. */
export function reached(tool: string, query: string, servers: string[]): string[] {
  if (tool.startsWith('mcp__')) return servers.filter(s => s === tool.split('__')[1])
  if (!query) return []
  const q = query.toLowerCase()
  return servers.filter(s => q.includes(`mcp__${s.toLowerCase()}__`) || q.includes(`+${s.toLowerCase()}`)
    || new RegExp(`(^|[^a-z0-9_])${s.toLowerCase().replace(/[^a-z0-9_]/g, '.')}([^a-z0-9_]|$)`).test(q))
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
  return [d?.trim ? 'trim' : '', d?.defer ? 'startup-audit' : '', d?.text ? 'startup-text' : '',
    d?.clear_cold ? 'clear-cold' : '', d?.keep_warm ? 'keep-warm' : ''].filter(Boolean)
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
  const old = await $.fs.read(p.files.app).then(t => JSON.parse(String(t)) as { deferrable?: number }).catch(() => null)
  if (old && Math.abs((old.deferrable ?? 0) - deferrable) <= 0.05 * Math.max(deferrable, 1)) return // nothing new to plan on
  await $.fs.write(p.files.app, JSON.stringify({ mcp_tools: loaded, deferrable, at: await $.clock.now() }) + '\n')
  // a new measurement is what the plan waits for to weigh startup-audit: re-plan now, not at a session end a day on
  if (deferrable > 0) void firstPlan($, 'len(auto())').catch(() => undefined)
}

/** Bumped with each change to what the band counts or shows, so the trace says which code a chat runs. */
export const BUILD = '2026-12-23.13'
/** Bumped only when the rule that counts a chat's requests changes: a count made under another rule starts over. A new
 * look or new diagnostics bump BUILD alone, so the saving the person watches is not reset. */
export const COUNT = '2026-12-23.2'
/** Builds whose count follows the same rule as COUNT (made before COUNT was kept apart from BUILD). */
const SAME_COUNT = new Set([COUNT])
/** The plan meter's weight for a 1-hour cache write, where a 5-minute write and an input token count 1: the point, at
 * a steady rate of the use the block did not log, and the range every reading fits if that rate changed once
 * (results/plan-meter: 1.86; 0.57 to 2.29; list price is 1.6). */
export const W1H: [number, number, number] = [1.86, 0.57, 2.29]
const sameCount = (b: string | undefined) => b !== undefined && SAME_COUNT.has(b)

/** What the band last saw and showed, beside the plan's own files (~/.carpool/band-trace.json): the code it runs, the
 * arm, the limits Claude Code reported, the requests counted, and each row's figures. Nothing private: no paths,
 * prompts or ids. Read it to tell which fallback a chat shows and why. */
async function trace($: EngineInterface, why: string): Promise<void> {
  const [u, p] = await Promise.all([read($, usage), read($, plan)])
  if (!u || !p?.files) return
  const m = model(u, p)
  const out = { build: BUILD, count: COUNT, why, at: await $.clock.now(), arm: p.arm ?? null, levers: levers(p),
    cut: { tools: Math.round(chunk), skills: Math.round(skillCut), text: Object.fromEntries(Object.entries(textCut).map(([k, v]) => [k, Math.round(v)])) },
    room: lastRoom, unit: await unitOf($, u), view: lastView, limits: u.limits, rateLimitsSeen: lastRateLimits, usd: u.usd, counted: u.meas?.n ?? 0, hasMeas: u.meas !== undefined,
    note: m.note, likely: m.likely, from: m.from,
    rows: m.items.map(i => ({ key: i.key, without: i.without.text, withPlan: i.withPlan.text, saved: i.savedText })),
    totals: m.totals.map(t => t.text) }
  await $.fs.write(p.files.app.replace(/[^/]*$/, 'band-trace.json'), JSON.stringify(out, null, 1) + '\n')
  if (why !== 'render') await logLine($, why)
}

/** The last 40 things the band did, one line each, in ~/.carpool/band-trace-log.jsonl: a draw between turns writes there
 * too, so what an idle band showed can be read on the next turn. A line like the one before it is not written again. */
async function logLine($: EngineInterface, why: string, drew: Record<string, unknown> = {}): Promise<void> {
  const [u, p] = await Promise.all([read($, usage), read($, plan)])
  if (!p?.files) return
  const entry = { why, build: BUILD, load: LOAD, unit: await unitOf($, u), limits: u?.limits.length ?? 0,
    rateLimitsRead: Array.isArray(lastRateLimits) ? lastRateLimits.length : null, ...drew }
  const key = JSON.stringify(entry)
  if (key === lastLine) return
  lastLine = key
  const file = p.files.app.replace(/[^/]*$/, 'band-trace-log.jsonl')
  if (!ringRead) { // the lines an earlier load wrote: a reload keeps them rather than start the file over
    ringRead = true
    const old = await $.fs.read(file).catch(() => '')
    ring.unshift(...String(old).split('\n').filter(Boolean).slice(-40))
  }
  ring.push(JSON.stringify({ at: await $.clock.now(), ...entry }))
  ring.splice(0, Math.max(0, ring.length - 40))
  await $.fs.write(file, ring.join('\n') + '\n')
}
const ring: string[] = []
/** This load of the module, in each log line: two loads writing one log (a reload, or the app's own copy) tell apart. */
const LOAD = Math.random().toString(36).slice(2, 6)
let ringRead = false
let lastLine = ''
let lastRateLimits: unknown = null
/** Whether the login is a claude.ai plan's (true), billed in dollars (false), or not known (undefined, as when the
 * engine withholds it): read once a module load. */
let loginPlan: Promise<boolean | undefined> | undefined

/** A build is newer than another: its date, then its number of that day ('2026-12-23.1'). */
export function newerBuild(a: string, b: string): boolean {
  const [da = '', na = '0'] = a.split('.')
  const [db = '', nb = '0'] = b.split('.')
  return da !== db ? da > db : Number(na) > Number(nb)
}

const newestOf = (...builds: string[]) => builds.reduce((a, b) => (newerBuild(b, a) ? b : a))
/** The newest build of the band any chat on this machine has loaded, as the copies file last said. */
let newestSeen: string | undefined

/** After a main turn, at a quiet moment: where a chat on this machine has loaded a newer build of the band than this
 * chat runs (an update was installed), this chat runs /reload-plugins itself, once for that build. A reload costs no
 * model tokens and keeps the conversation; so an update reaches every open chat that runs the band, not only new
 * ones. A chat whose reload cannot load that build (it runs from another folder) tries once and stays as it is. */
export async function reloadForNewer($: EngineInterface): Promise<string | null> {
  // read the copies file here too: a chat no screen draws (the app closed) still hears of an update
  await newerCopy($, await read($, plan)).catch(() => null)
  const n = newestSeen
  if (!n || !newerBuild(n, BUILD) || (await read($, reloadedFor)) === n) return null
  const info = await $.session.info().catch(() => undefined)
  if (info?.state?.status && info.state.status !== 'idle') return null
  await update($, reloadedFor, () => n)
  // over a remote connection (a cloud chat, Remote Control) Claude Code offers no /reload-plugins: there a watched
  // plugin folder updates the band, or a new chat does (tested in a cloud chat: the command says it is not available)
  const offered = await $.command.list().then(l => l.some(c => c.name === 'reload-plugins')).catch(() => true)
  if (!offered) {
    await logLine($, `reload: build ${n} is installed, this chat runs ${BUILD}; /reload-plugins is not offered here`)
      .catch(() => undefined)
    return null
  }
  await logLine($, `reload: build ${n} is installed, this chat runs ${BUILD}`).catch(() => undefined)
  const r = await $.command.run({ command: 'reload-plugins' }).catch(err => {
    void logLine($, `reload: refused (${String(err).slice(0, 160)})`).catch(() => undefined)
    return undefined
  })
  if (r?.text && /not available|isn't available/i.test(r.text)) {
    await logLine($, 'reload: not available in this chat (a remote connection)').catch(() => undefined)
    return null
  }
  return r ? n : null
}

/** How long Carpool's own copy waits between looks for a newer commit, after the look at a chat's start. */
export const FOLLOW_MS = 30 * 60_000
let followedAt = -Infinity

/** Carpool's own copy (the one a cloud environment's setup script clones to /opt/carpool, marked by .carpool-follow)
 * follows its branch with scripts/follow.sh: at a chat's start and at most every FOLLOW_MS after a main turn. A newer
 * commit lands in the watched plugin folder, which reloads the band, so a container restored from a saved setup and a
 * chat open for days both run the newest build. A checkout someone works in carries no mark and is never touched. */
export async function follow($: EngineInterface): Promise<string | null> {
  const now = await $.clock.now()
  if (now - followedAt < FOLLOW_MS) return null
  followedAt = now
  const root = $.plugin.root
  if (!(await $.fs.exists(`${root}/.carpool-follow`)) || !(await $.fs.exists(`${root}/scripts/follow.sh`))) return null
  const r = await $.process.run(['bash', `${root}/scripts/follow.sh`], { timeoutMs: 120000 })
  const moved = r.stdout.trim().split('\n').pop() ?? ''
  if (r.exitCode !== 0) await logLine($, 'follow: could not fetch the branch; the band stays as it is').catch(() => undefined)
  else if (moved) await logLine($, `follow: moved to ${moved}; the watched folder reloads the band`).catch(() => undefined)
  return r.exitCode === 0 && moved ? moved : null
}

/** Copies of the band seen this long ago still count as running. */
const ALIVE_MS = 120_000
/** Which copy draws, kept a little so a draw does not read the file each time. */
let copyCheck: { at: number; other: string | null } | undefined

/** The newer copy of the band in this same chat, if one runs: then this copy draws nothing, so a chat with two copies
 * loaded (an installed plugin and a plugin folder, or two versions) shows one band, the newest, never older wording
 * by turns. Each copy names itself in ~/.carpool/band-copies.json (its build, its load and the chat, no path) every
 * half minute; of two copies of one build the first loaded draws. Null when this copy draws. */
export async function newerCopy($: EngineInterface, p: Plan | null): Promise<string | null> {
  if (!p?.files) return null
  const now = await $.clock.now()
  if (copyCheck && now - copyCheck.at < 30_000) return copyCheck.other
  const file = p.files.app.replace(/[^/]*$/, 'band-copies.json')
  const chat = await $.session.id().catch(() => '')
  type Copy = { s: string; b: string; l: string; at: number; f: number }
  let copies: Copy[] = []
  let seenNewest = BUILD
  try {
    const f = JSON.parse(String(await $.fs.read(file))) as { copies?: Copy[]; newest?: string }
    copies = f.copies ?? []
    seenNewest = typeof f.newest === 'string' ? f.newest : BUILD
  } catch { /* none yet */ }
  newestSeen = newestOf(seenNewest, ...copies.map(c => c.b))
  const alive = copies.filter(c => now - c.at < ALIVE_MS && !(c.s === chat && c.l === LOAD))
  const mine = copies.find(c => c.s === chat && c.l === LOAD)
  const first = mine?.f ?? now
  const rival = alive.find(c => c.s === chat && (newerBuild(c.b, BUILD) || (c.b === BUILD && c.f < first)))
  const other = rival ? rival.b : null
  const kept = copies.filter(c => now - c.at < 10 * 60_000 && !(c.s === chat && c.l === LOAD))
  await $.fs.write(file, JSON.stringify({ copies: [...kept, { s: chat, b: BUILD, l: LOAD, at: now, f: first }],
    newest: newestOf(seenNewest, BUILD) }) + '\n').catch(() => undefined)
  copyCheck = { at: now, other }
  return other
}

/** The band's unit: a plan's limits once the session is known to count against them, else dollars. Kept once known, so
 * a draw or reading with no limits (before the first, or after the kept ones reset) never turns the band to dollars. */
export const isPlan = (u: Usage | null | undefined): boolean => !!u && (u.limits.length > 0 || u.onPlan === true)
/** The unit the band draws in, for the log and the trace: a plan's login counts before its first reading, as in the draw. */
async function unitOf($: EngineInterface, u: Usage | null | undefined): Promise<'plan' | 'usd'> {
  return isPlan(u) || (await planLogin($)) === true ? 'plan' : 'usd'
}

async function planLogin($: EngineInterface): Promise<boolean | undefined> {
  loginPlan ??= $.session.identity().then(i => {
    const kind = i?.kind ?? ''
    return kind === 'claude.ai' || kind === 'oauth-token' ? true
      : ['console', 'api-key', 'bedrock', 'vertex', 'foundry'].includes(kind) ? false : undefined
  }).catch(() => undefined)
  return loginPlan
}
let lastView: Record<string, unknown> | null = null
/** The room the band was last given (surface, rows, columns) and its unit, in every trace write. */
let lastRoom: Record<string, unknown> | null = null

/** What room the band was given and what it drew there, in the trace when that changes (not on every draw). */
async function seen($: EngineInterface, view: Record<string, unknown>): Promise<void> {
  if (JSON.stringify(view) === JSON.stringify(lastView)) return
  lastView = view
  await trace($, 'render').catch(() => undefined)
}

async function measure($: EngineInterface, from: string): Promise<void> {
  const u = await $.session.usage()
  lastRateLimits = u.rateLimits
  const usd = u.cost?.usd ?? null
  const login = await planLogin($)
  await update($, usage, old => {
    const units = old?.units ?? 0
    const base = { ...(old?.base ?? {}) }
    for (const l of u.rateLimits) { // a new window, or the first look at this one: count from here
      const b = base[l.kind]
      if (!b || b.w0 === undefined || b.resetsAt !== l.resetsAt || l.percentUsed < b.p0) {
        base[l.kind] = { p0: l.percentUsed, w0: units, resetsAt: l.resetsAt }
      }
    }
    return { // keep the rest, the running count of this chat's requests (meas) above all
      ...old,
      // a reading with no limits keeps the last ones: one empty read (while the prompt is typed in) must not flip the
      // band from the plan's limits to dollars
      limits: u.rateLimits.length ? u.rateLimits.map(l => ({ kind: l.kind, percentUsed: l.percentUsed, resetsAt: l.resetsAt }))
        : old?.limits ?? [],
      contextPercent: u.context.percent ?? null,
      usd,
      units,
      base,
      ...(old?.onPlan || u.rateLimits.length > 0 || login === true ? { onPlan: true } : {}),
    }
  })
  if (u.rateLimits.length) await keepLimits($).catch(() => undefined)
  await trace($, `measure:${from}`).catch(() => undefined)
}

/** The last limits a reading gave, in ~/.carpool/band-limits.json: written only by a reading that had them, so a draw
 * elsewhere (another copy of the module, a reload) can show the plan's limits until they reset. */
async function keepLimits($: EngineInterface): Promise<void> {
  const [u, p] = await Promise.all([read($, usage), read($, plan)])
  if (!u?.limits.length || !p?.files) return
  await $.fs.write(p.files.app.replace(/[^/]*$/, 'band-limits.json'), JSON.stringify({ limits: u.limits, on_plan: true }) + '\n')
}

/** The kept limits that have not reset, and whether a reading on this machine ever had a plan's limits (kept after
 * they reset: the plan does not end with its window). */
async function keptLimits($: EngineInterface, p: Plan | null): Promise<{ limits: Limit[]; onPlan: boolean }> {
  if (!p?.files) return { limits: [], onPlan: false }
  try {
    const raw = await $.fs.read(p.files.app.replace(/[^/]*$/, 'band-limits.json'))
    const now = await $.clock.now()
    const kept = JSON.parse(String(raw)) as { limits?: Limit[]; on_plan?: boolean }
    const limits = kept.limits ?? []
    return { limits: limits.filter(l => !l.resetsAt || Date.parse(l.resetsAt) > now), onPlan: kept.on_plan === true || limits.length > 0 }
  } catch {
    return { limits: [], onPlan: false }
  }
}

/** One turn's tokens in plan-meter units: input and 5-minute cache writes count 1, a 1-hour write `h`, a cache read `r`,
 * an output token `o`. */
export function planUnits(t: { input_tokens: number; output_tokens: number; cache_read_input_tokens: number;
  cache_creation_input_tokens: number; ephemeral_1h_input_tokens?: number }, r: number, o: number, h = W1H[0]): number {
  const h1 = t.ephemeral_1h_input_tokens ?? 0
  return t.input_tokens + t.cache_creation_input_tokens - h1 + h * h1 + r * t.cache_read_input_tokens + o * t.output_tokens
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
  bench = await benchArm($)
  for (const script of [`${root}/carpool/holdout_arm.py`, `${root}/holdout_arm.py`]) {
    if (!(await $.fs.exists(script))) continue
    const env = bench ? benchEnv(bench, root) : undefined
    const r = await $.process.run(['python3', '-I', script, id, cwd], { timeoutMs: 5000, ...(env ? { env } : {}) })
    if (r.exitCode === 0) {
      const p = JSON.parse(r.stdout) as Plan
      await update($, plan, () => (pending ? { ...p, waiting: true } : p))
    }
    return
  }
}
