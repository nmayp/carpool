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
// `/carpool-band demo`: the band shows invented figures, to see how it looks
const demo = atom({ plugin: 'carpool', key: 'isDemo' } as const, false)
// what Carpool took out of this chat's text, kept across a reload of the plugin (its module's own variables start over,
// and a chat's skill listing, connector notes and tool list are sent once)
const cuts = atom({ plugin: 'carpool', key: 'cuts' } as const, null)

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

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const result = await next(e)
    await $.command.register({ name: 'carpool-band', description: 'Show or hide the Carpool band; "demo" shows invented figures' })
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
      skillCut = 0
      textCut.skills = 0
      cutBy.deferred.clear()
      cutBy.instructions.clear()
      sumCuts(CHARS_PER_TOKEN)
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
    if (e.props.hasSurvey || (await read($, isHidden))) return next(e)
    const isDemo = await read($, demo)
    const u = isDemo ? DEMO_USAGE : await read($, usage)
    const p = isDemo ? DEMO_PLAN : await read($, plan)
    if (u === null || u.usd === null) return next(e)
    const m = model(u, p, isDemo)
    const { Box, Button, Text } = $.ui.resolve(e)
    const art = (drawing: string[], size?: 'caption' | 'footnote') => (
      <Box key="art" mono flexDirection="column" flexShrink={0}>
        {drawing.map((row, i) => <Text key={`art${i}`} bold weight="bold" size={size} color={BLUE}>{row}</Text>)}
      </Box>
    )
    const dot = <Text key="dot" bold weight="bold" color={BLUE}>{DOT}</Text>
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

    if (e.surface !== 'terminal') {
      // A card in the app's own theme, no ground of its own: every word bold in the theme's text colour, the saving
      // large, blue only for the colon, the rows' numbers, the dot and the cars. No Hide button: the apps draw every
      // Button as their own control in their accent colour; /carpool-band hides the band everywhere.
      const appMark = (
        <Box key="mark" flexShrink={0}>
          <Text size="heading" weight="bold">C</Text>
          <Text size="heading" weight="bold" color={BLUE}>:</Text>
          <Text size="heading" weight="bold"> CARPOOL</Text>
        </Box>
      )
      const cells = Math.max(16, e.props.bodyColumns || 40)
      const wide = cells >= 50
      const tall = Math.max(8, e.props.maxRows || 12)
      // Rows each part takes, as the apps draw them: a body line about 0.9 of a row, a title 1.2, small type 0.8.
      const fits = (text: string, width: number, scale = 1) => Math.max(1, Math.ceil((text.length * scale) / (width * 1.15)))
      const beside = wide ? Math.max(16, cells - CONVOY[0]!.length - 4) : cells
      const room = tall - 1 // a row spare: the apps' text wraps a little wider than this estimate
      const itemRows = (i: Item) => 0.9 * fits(i.label, cells - 3) + 2 * 1.1 + 0.9 * fits(i.savedText, cells - 3) + 0.25
      // The bars as solid blocks in a monospaced column, the With Carpool one in Carpool's blue: the apps did not draw
      // a level made of filled Boxes here (seen in the Claude app); labels, bars and figures each a column, so they line up
      const barCells = wide ? 20 : 12
      const levels = (i: Item) => (
        <Box key={`${i.key}-bars`} columnGap="sm" flexWrap="nowrap" alignItems="flex-start">
          <Box flexDirection="column" flexShrink={0}>
            <Text size="footnote" weight="bold">Without Carpool</Text>
            <Text size="footnote" weight="bold">With Carpool</Text>
          </Box>
          <Box mono flexDirection="column" flexShrink={0}>
            {gauge(`${i.key}-gw`, i.without.percent, barCells, SKY, 'footnote')}
            {gauge(`${i.key}-gp`, i.withPlan.percent, barCells, BLUE, 'footnote')}
          </Box>
          <Box flexDirection="column" flexShrink={0}>
            <Text size="footnote" weight="bold">{i.without.text}</Text>
            <Text size="footnote" weight="bold">{i.withPlan.text}</Text>
          </Box>
        </Box>
      )
      let used = 1 + 1.2 * fits(m.note, beside, 1.3) + m.lines.length * 0.9 + 0.9 + 1 // mark, title, both currencies, next, apart
      const fromRows = m.from ? 0.8 * fits(m.from, beside) : 0
      const shown: Item[] = []
      if (m.items[0]) { shown.push(m.items[0]); used += itemRows(m.items[0]) }
      // the account's limits, as bars, right after the first row: what the band is for
      const waits = m.totals.some(t => t.after)
      const totalsRows = m.totals.length * 0.9 + (waits ? 0.8 : 0)
      used += totalsRows
      const said = m.from && used + fromRows <= room ? m.from : ''
      if (said) used += fromRows
      for (const i of m.items.slice(1)) {
        if (used + itemRows(i) > room) break
        shown.push(i)
        used += itemRows(i)
      }
      let drawn = true
      if (!wide) {
        drawn = used + 1.6 <= tall - 0.3
        if (drawn) used += 1.6
      }
      const parts = 1 + (shown.length || m.totals.length ? 1 : 0) + 1
      const gap = Math.max(0.3, Math.min(2.5, Math.floor(((room - used) / Math.max(1, parts - 1)) * 4) / 4))
      await seen($, { surface: e.surface, maxRows: e.props.maxRows, bodyColumns: e.props.bodyColumns, isDemo,
        rows: shown.map(i => i.key), limits: m.totals.length })
      const answer = (
        <Box key="answer" flexDirection="column" gap="xs">
          <Text size="title" weight="bold">{m.note}</Text>
          {m.lines.length ? (
            <Box key="cur" mono flexDirection="column">
              {m.lines.map((t, i) => <Text key={`cur${i}`} weight="bold">{t}</Text>)}
            </Box>
          ) : null}
          {said ? <Text size="footnote" weight="bold">{said}</Text> : null}
        </Box>
      )
      const top = !drawn ? [appMark, answer] : wide ? [(
        <Box key="top" columnGap="lg" alignItems="flex-start" justifyContent="space-between" flexWrap="nowrap">
          <Box flexDirection="column" gap={gap} flexGrow={1} flexShrink={1}>{appMark}{answer}</Box>
          {art(CONVOY, 'footnote')}
        </Box>
      )] : [(
        <Box key="head" alignItems="flex-start" justifyContent="space-between" flexWrap="nowrap">
          {appMark}
          {art(CAR, 'caption')}
        </Box>
      ), answer]
      return (
        <Box flexDirection="column" gap={gap + 1}>
          <Box key="main" flexDirection="column" gap={gap}>
            {top}
            {shown.length ? (
              <Box key="rows" flexDirection="column" gap="sm">
                {shown.map((i, n) => (
                  <Box key={i.key} gap="sm" alignItems="flex-start" flexWrap="nowrap">
                    <Box flexShrink={0}><Text size="footnote" weight="bold" color={BLUE}>{String(n + 1)}</Text></Box>
                    <Box flexDirection="column" flexShrink={1}>
                      <Text weight="bold">{i.label}</Text>
                      {levels(i)}
                      <Text weight="bold">{i.savedText}</Text>
                    </Box>
                  </Box>
                ))}
              </Box>
            ) : null}
            {m.totals.length ? (
              <Box key="limits" flexDirection="column" gap="xs">
                <Box columnGap="sm" flexWrap="nowrap" alignItems="flex-start">
                  <Box flexDirection="column" flexShrink={0}>
                    {m.totals.map(t => <Text key={`tl-${t.key}`} size="footnote" weight="bold">{t.label}</Text>)}
                  </Box>
                  <Box mono flexDirection="column" flexShrink={0}>
                    {m.totals.map(t => gauge(`tb-${t.key}`, t.percent, barCells, STEEL, 'footnote'))}
                  </Box>
                  <Box flexDirection="column" flexShrink={0}>
                    {m.totals.map(t => <Text key={`tu-${t.key}`} size="footnote" weight="bold">{t.used}</Text>)}
                  </Box>
                </Box>
                {waits ? <Text key="waits" size="footnote" weight="bold">{"This Chat's Part Of A Limit Shows Once It Moves"}</Text> : null}
              </Box>
            ) : null}
          </Box>
          <Box key="tail" flexDirection="column" gap={gap}>
            <Box key="next" gap="sm" alignItems="center" flexWrap="nowrap">
              <Box flexShrink={0}>{dot}</Box>
              <Box flexShrink={1}><Text size="footnote" mono weight="bold">{m.next}</Text></Box>
            </Box>
          </Box>
        </Box>
      )
    }

    // The terminal: whatever fits the rows the band is given, most needed first: the first row, the next command, where
    // the saving comes from, a blank row between the parts, the other rows, the account's limits, and last a second
    // blank row in each gap. The cars go beside the rows under the header, where a wide, tall terminal has room.
    const cols = Math.max(20, Math.min(140, e.props.bodyColumns))
    const drawnT = cols >= 84 && e.props.maxRows >= 8
    const width = Math.max(20, Math.min(84, cols - (drawnT ? CONVOY[0]!.length + 4 : 0)))
    // The range always shows: what does not fit beside the mark and Hide goes on a line of its own under it.
    const headWords = [m.note, m.likely, ...(isDemo ? ['Demo, Invented Data'] : [])].filter(Boolean)
    const moved: string[] = []
    while (headWords.length > 1 && 'C: CARPOOL'.length + 3 + headWords.join(' · ').length + 16 > cols) moved.unshift(headWords.pop()!)
    const header = (
      <Box key="head" gap="lg">
        <Box flexShrink={0}>
          <Text bold weight="bold">C</Text>
          <Text bold weight="bold" color={BLUE}>:</Text>
          <Text bold weight="bold"> CARPOOL</Text>
        </Box>
        <Text bold wrap="truncate-end">{headWords.join(' · ')}</Text>
        <Box flexGrow={1} />
        <Button key="hide" label="Hide" onPress={() => update($, isHidden, () => true)} />
      </Box>
    )
    let left = Math.max(0, e.props.maxRows - 1)
    const take = (n: number) => (left >= n ? ((left -= n), true) : false)
    const rangeLines = moved.length ? wrap(moved.join(' · '), width) : []
    take(rangeLines.length) // right under the header, before anything else: a saving never shows without its range
    // the saving in both currencies, each with its ± range; on one line where the bars and limits would not fit
    const isSqueezed = m.lines.length > 1 && left < m.lines.length + (m.items[0] ? 2 : 0) + (m.totals.length ? 1 : 0)
    const curLines = isSqueezed ? [m.currency.map(c => `${c.name} ${c.value}`).join(' · ')] : m.lines
    const showLines = take(curLines.length)
    // then the saving's bars and the account's limits, bars too: with too few rows the first row drops its title (the
    // header says it) and the limits share one line
    const fit: Item[] = []
    const nT = m.totals.length
    const isTight = m.items[0] !== undefined && nT > 0 && left < 3 + nT
    let isCompact = false
    if (m.items[0]) {
      if (!isTight && take(3)) fit.push(m.items[0])
      else if (take(2)) { fit.push(m.items[0]); isCompact = true }
    }
    const limitRows = nT === 0 ? 0 : take(nT) ? nT : take(1) ? 1 : 0
    const showNext = take(1)
    const fromLines = m.from ? wrap(m.from, width) : []
    const showFrom = fromLines.length > 0 && take(fromLines.length)
    const parts = 1 + (showFrom ? 1 : 0) + (fit.length || limitRows ? 1 : 0) + (showNext ? 1 : 0)
    const gaps = Array.from({ length: parts }, (_, i) => i > 0 && take(1))
    for (const i of m.items.slice(1)) {
      if (!take(3)) break
      fit.push(i)
    }
    const barCells = Math.max(10, Math.min(BAR, width - 34))
    const line = (key: string, name: string, l: Level, color: string, after = '') => (
      <Box key={key} paddingLeft={3}>
        <Text bold>{name.padEnd(19)}</Text>
        {gauge(`${key}-g`, l.percent, barCells, color)}
        <Text bold>{`  ${l.text}`}</Text>
        {after ? <Text bold wrap="truncate-end">{`   ${after}`}</Text> : null}
      </Box>
    )
    const row = (i: Item, n: number) => [
      ...(n === 0 && isCompact ? [] : [<Box key={`${i.key}-a`}>
        <Text bold color={BLUE}>{String(n + 1).padEnd(3)}</Text>
        <Text bold wrap="truncate-end">{i.label}</Text>
      </Box>]),
      line(`${i.key}-b`, 'Without Carpool', i.without, SKY),
      line(`${i.key}-c`, 'With Carpool', i.withPlan, BLUE, i.savedText),
    ]
    const groups: JSX.Element[][] = [[header, ...rangeLines.map((t, i) => <Text key={`range${i}`} bold>{t}</Text>),
      ...(showLines ? curLines.map((t, i) => <Text key={`cur${i}`} bold wrap="truncate-end">{t}</Text>) : [])]]
    const limitEls = limitRows === nT
      ? m.totals.map(t => line(`total-${t.key}`, t.label, { percent: t.percent, text: t.used }, STEEL, t.after))
      : limitRows ? [(
        <Box key="totals" paddingLeft={3}>
          {m.totals.flatMap((t, n) => [
            <Text key={`ts-${t.key}`} bold>{`${n ? '   ' : ''}${t.short} `}</Text>,
            gauge(`tg-${t.key}`, t.percent, 10, STEEL),
            <Text key={`tp-${t.key}`} bold>{` ${Math.round(t.percent)}%`}</Text>])}
        </Box>
      )] : []
    if (fit.length || limitEls.length) groups.push([...fit.flatMap(row), ...limitEls])
    if (showNext) groups.push([<Box key="next" gap="sm">{dot}<Text bold>{m.next}</Text></Box>])
    if (showFrom) groups.push(fromLines.map((t, i) => <Text key={`from${i}`} bold wrap="truncate-end">{t}</Text>)) // the footnote, last
    await seen($, { surface: e.surface, maxRows: e.props.maxRows, bodyColumns: e.props.bodyColumns, isDemo,
      rows: fit.map(i => i.key), limits: limitRows, isCompact, showNext })
    const blanks = gaps.filter(Boolean).length
    const twice = blanks > 0 && take(blanks)
    const out: JSX.Element[] = []
    groups.forEach((g, i) => {
      if (gaps[i]) out.push(<Text key={`gap${i}`}> </Text>)
      if (gaps[i] && twice) out.push(<Text key={`gap${i}b`}> </Text>)
      out.push(...g)
    })
    if (drawnT && out.length >= 4) {
      return (
        <Box flexDirection="column">
          {out[0]}
          <Box key="body" flexWrap="nowrap">
            <Box flexDirection="column" flexGrow={1} flexShrink={1}>{out.slice(1, 4)}</Box>
            <Box flexShrink={0} paddingLeft={4}>{art(CONVOY)}</Box>
          </Box>
          {out.slice(4)}
        </Box>
      )
    }
    return <Box flexDirection="column">{out}</Box>
  })
}

/** The look Onism's band set, kept to its bones: every word bold and capitalized in the theme's own black or white, no
 * ground of its own, blank space between the parts, and Carpool's blue only for a few marks: the colon of C:, the rows' numbers,
 * the dot before the command to run next, and two small cars (a carpool) drawn in blue braille in the band's corner. */
export const BLUE = '#1840ff' // Carpool's own blue (docs/assets/social-preview.svg)
const DOT = '●'
const BAR = 24
/** The three blues of the bars: Without Carpool a light sky blue, With Carpool Carpool's own, the limits a steel blue
 * (a navy does not show on a dark theme). */
export const SKY = '#7db4ff'
export const STEEL = '#4a6fc0'
/** A thin bar: the filled part and the track, as line characters, whole cells. */
export function thin(percent: number, cells: number): [string, string] {
  const full = Math.max(0, Math.min(cells, Math.round((percent / 100) * cells)))
  return ['━'.repeat(full), '─'.repeat(cells - full)]
}
const E = '⠀'
const BIG_CAR = ['⠀⢀⣀⣤⣒⣉⣉⣹⣉⣉⣉⣒⣤⣀⡀⠀', '⠾⠿⣟⣛⣻⠿⠿⠿⠿⠿⠿⣟⣛⣻⠷⠶', '⠀⠘⠿⠿⠿⠃⠀⠀⠀⠀⠘⠿⠿⠿⠃⠀']
const SMALL_CAR = ['⣠⣴⣮⣭⣽⣭⣥⣶⣄', '⠉⠳⠶⠞⠉⠳⠶⠞⠉']
/** A small car following a big one, three rows, every row the same number of cells. */
export const CONVOY = [E.repeat(11) + BIG_CAR[0], SMALL_CAR[0] + E.repeat(2) + BIG_CAR[1], SMALL_CAR[1] + E.repeat(2) + BIG_CAR[2]]
/** One car, for VS Code's narrow side bar. */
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
export type Item = { key: string; label: string; savedText: string; without: Level; withPlan: Level }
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
  const isPlanMeter = u.limits.length > 0
  const k = counted(u.meas, p?.arm, isPlanMeter, p?.plan_weights, p?.plan_weight_set)
  // The saving in both currencies, as `carpool savings` gives it: API dollars at list prices and plan usage at the
  // plan's weights, each with ± its 90% range, both from the same count (or the same replay before one)
  const kD = counted(u.meas, p?.arm, false)
  const kP = counted(u.meas, p?.arm, true, p?.plan_weights, p?.plan_weight_set)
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
        : 'Nothing Saved Here' })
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
      savedText: `${isSaved ? 'Saves' : 'Would Save'} ${pe.range ? plusMinus(sv, pe.range) : share(sv)}` })
  }
  return { note, likely, lines, currency, from, items, totals, next: '/carpool:status --levers', isDemo }
}

/** `/carpool-band demo`: invented figures, for a look at the band before a chat has any. */
const DEMO_PLAN = {
  format: 'carpool-band/1', project: 'demo', arm: 'policy', workflow: 'claude-code:*', levers: ['trim', 'startup-audit', 'startup-text'],
  plan: ['trim', 'startup-audit', 'startup-text'], trial: ['startup-text'], enabled: true, share_pct: 50, reason: '', saving: null,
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
  // a count that starts after the chat's first turn (the band loaded late, or a new build) finds the text in the cache
  const u0 = await read($, usage)
  const isLate = isMain && !(u0?.meas?.a !== undefined && u0.meas.b === BUILD) && (await $.session.turns()) > 0
  await update($, usage, old => {
    if (!old) return old
    // a count an earlier build of the band made starts over: its rules may have been wrong
    const m: Meas = old.meas?.a !== undefined && old.meas.b === BUILD ? old.meas
      : { a: 0, cr: 0, o: 0, cw: 0, cr2: 0, wu: 0, su: 0, n: 0, b: BUILD }
    // the tool definitions are read whenever the request read the cache; the skill text once the cache reaches past
    // it, past what the cache held when the text was last sent (Test 2: the rule that matched real runs). The text
    // goes out again on a chat's first request and after a compaction, when the cache holds less than it did: from
    // there it is written once and then read, never written on every request.
    const isNew = isMain && !isLate && (m.f === undefined || cr < m.f)
    const f = isNew ? cr : isLate && m.f === undefined ? Math.max(0, cr - k - 1) : m.f
    const kRead = isMain && !isNew && f !== undefined && cr > f + k
    const written = (cr > 0 ? 0 : c) + (kRead ? 0 : k)
    const read = (cr > 0 ? c : 0) + (kRead ? k : 0)
    const meas = { a: m.a + t.input_tokens + t.cache_creation_input_tokens, cr: m.cr + cr, o: m.o + t.output_tokens,
      cw: m.cw + written, cr2: m.cr2 + read, wu: m.wu + listUnits(t),
      su: m.su + 0.1 * read + (is1h ? 2 : 1.25) * written, n: m.n + (on ? 1 : 0), f, b: BUILD }
    return { ...old, units: (old.units ?? 0) + planUnits(t, rw, ow), meas }
  })
  await trace($, 'request').catch(() => undefined)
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
  // a saving of all the chat or more cannot be: the count went wrong, so the band shows the replay instead
  if (share === null || share >= 1) return null
  const all = (isPlanMeter ? set : [point]).flatMap(([r, o]) => SIZE.map(f => at(r, o, f) ?? share))
  // plus Claude's own run-to-run variation: 2 points each side (Test 2b: 9 of 10 fresh paired real runs inside)
  const range: [number, number] = [Math.max(0, Math.min(share, ...all) - VARY), Math.max(share, ...all) + VARY]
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

/** Bumped with each change to what the band counts or shows, so the trace says which code a chat runs. */
export const BUILD = '2026-12-19.5'

/** What the band last saw and showed, beside the plan's own files (~/.carpool/band-trace.json): the code it runs, the
 * arm, the limits Claude Code reported, the requests counted, and each row's figures. Nothing private: no paths,
 * prompts or ids. Read it to tell which fallback a chat shows and why. */
async function trace($: EngineInterface, why: string): Promise<void> {
  const [u, p] = await Promise.all([read($, usage), read($, plan)])
  if (!u || !p?.files) return
  const m = model(u, p)
  const out = { build: BUILD, why, at: await $.clock.now(), arm: p.arm ?? null, levers: levers(p),
    cut: { tools: Math.round(chunk), skills: Math.round(skillCut), text: Object.fromEntries(Object.entries(textCut).map(([k, v]) => [k, Math.round(v)])) },
    view: lastView, limits: u.limits, rateLimitsSeen: lastRateLimits, usd: u.usd, counted: u.meas?.n ?? 0, hasMeas: u.meas !== undefined,
    note: m.note, likely: m.likely, from: m.from,
    rows: m.items.map(i => ({ key: i.key, without: i.without.text, withPlan: i.withPlan.text, saved: i.savedText })),
    totals: m.totals.map(t => t.text) }
  await $.fs.write(p.files.app.replace(/[^/]*$/, 'band-trace.json'), JSON.stringify(out, null, 1) + '\n')
}
let lastRateLimits: unknown = null
let lastView: Record<string, unknown> | null = null

/** What room the band was given and what it drew there, in the trace when that changes (not on every draw). */
async function seen($: EngineInterface, view: Record<string, unknown>): Promise<void> {
  if (JSON.stringify(view) === JSON.stringify(lastView)) return
  lastView = view
  await trace($, 'render').catch(() => undefined)
}

async function measure($: EngineInterface): Promise<void> {
  const u = await $.session.usage()
  lastRateLimits = u.rateLimits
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
    return { // keep the rest, the running count of this chat's requests (meas) above all
      ...old,
      limits: u.rateLimits.map(l => ({ kind: l.kind, percentUsed: l.percentUsed, resetsAt: l.resetsAt })),
      contextPercent: u.context.percent ?? null,
      usd,
      units,
      base,
    }
  })
  await trace($, 'measure').catch(() => undefined)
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
