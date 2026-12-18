// The Carpool band above the prompt: plan usage (5-hour and weekly windows), this session's context and cost, and
// what Carpool's plan does here (its levers, this session's arm, and what the plan's sessions realized so far).
// The plan figures come from carpool/holdout_arm.py, the same code the hooks use; nothing leaves the machine.
import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Limit, Plan, Usage } from '../types'

const usage = atom({ plugin: 'carpool', key: 'usage' } as const, null)
const plan = atom({ plugin: 'carpool', key: 'plan' } as const, null)
const isHidden = atom({ plugin: 'carpool', key: 'isHidden' } as const, false)

const LABEL: Record<string, string> = { five_hour: '5h', seven_day: 'week', spend_limit: 'spend' }

export function bar(percent: number, width = 10): string {
  const full = Math.max(0, Math.min(width, Math.round((percent / 100) * width)))
  return '▰'.repeat(full) + '▱'.repeat(width - full)
}

function pct(x: number): string {
  return `${Math.round(x * 100)}%`
}

export function planLine(p: Plan | null): string {
  if (p === null || !p.plan.length) return 'no plan yet: carpool plan --apply'
  if (p.kill_switch) return 'kill switch on: plain Claude Code'
  if (!p.enabled) return `plan off (${p.reason || 'disabled'})`
  const on = p.plan.filter(n => !p.trial.includes(n))
  const arm = p.arm === 'policy' ? 'this session: plan' : p.arm === 'control' ? 'this session: plain (holdout)' : ''
  const parts = [on.length ? `plan ${on.join(' + ')}` : 'plan', p.trial.length ? `trial ${p.trial.join(' + ')}` : '', arm]
  const pa = p.arms.policy
  const ca = p.arms.control
  if (pa && ca && pa.sessions + ca.sessions > 0) {
    parts.push(`${pa.sessions} plan / ${ca.sessions} plain sessions`)
    if (pa.checked && ca.checked) parts.push(`tests passed ${pct(pa.passed / pa.checked)} vs ${pct(ca.passed / ca.checked)}`)
    if (p.saving !== null) parts.push(`saved ${pct(p.saving)} per task (point estimate)`)
  }
  return parts.filter(Boolean).join(' · ')
}

/** What `/carpool:status` reads: `$.session.usage()` as it is now. */
export type Now = {
  limits: Limit[]
  context: { tokens?: number; window: number; percent?: number }
  usd: number | null
  cache: { isWarm: boolean; ttl: '5m' | '1h'; expiresAt?: number } | null
}

const LIMIT_NAME: Record<string, string> = { five_hour: '5-hour limit', seven_day: 'weekly limit', spend_limit: 'spend limit' }

function span(ms: number): string {
  const m = Math.max(0, Math.round(ms / 60000))
  if (m < 60) return `${m}m`
  const h = Math.floor(m / 60)
  return h < 24 ? `${h}h ${m % 60}m` : `${Math.floor(h / 24)}d ${h % 24}h`
}

function k(tokens: number): string {
  return tokens >= 1000 ? `${Math.round(tokens / 1000)}k` : `${tokens}`
}

/** The plan half of `/carpool:status`, the same words as `carpool plan --now`. */
export function planLines(p: Plan | null): string[] {
  if (p === null || !p.plan.length) return ['plan      none yet: carpool plan --apply']
  if (p.kill_switch) return ['plan      kill switch on: plain Claude Code']
  if (!p.enabled) return [`plan      off (${p.reason || 'disabled'})`]
  const on = p.plan.filter(n => !p.trial.includes(n))
  const share = p.share_pct ?? 100
  const out = [
    `plan      ${on.join(' + ') || '-'}${p.trial.length ? ` · on trial: ${p.trial.join(' + ')}` : ''}`,
    `          ${bar(share)} ${Math.round(share)}% of sessions; ${Math.round(100 - share)}% stay plain to measure it`,
    `session   ${p.arm === 'policy' ? 'plan' : p.arm === 'control' ? 'plain (the measured holdout)' : 'not covered by the plan'}`,
  ]
  const pa = p.arms.policy
  const ca = p.arms.control
  if (!pa || !ca || pa.sessions + ca.sessions === 0) return [...out, 'so far    no finished sessions yet']
  out.push(`so far    ${pa.sessions} plan / ${ca.sessions} plain sessions`)
  if (pa.checked && ca.checked) {
    out.push(`tests     ${pct(pa.passed / pa.checked)} passed with the plan, ${pct(ca.passed / ca.checked)} plain`)
  }
  out.push(p.saving !== null ? `saving    ${pct(p.saving)} per task (point estimate; carpool plan --status has the range)`
    : 'saving    shown once each side has 2 sessions')
  return out
}

/** `/carpool:status`: the band as text, bars first so they line up in any font. */
export function statusText(u: Now, p: Plan | null, nowMs: number): string {
  const lines = ['status']
  for (const l of u.limits) {
    const reset = l.resetsAt ? ` · resets in ${span(Date.parse(l.resetsAt) - nowMs)}` : ''
    const name = LIMIT_NAME[l.kind] ?? l.kind
    lines.push(`${bar(l.percentUsed)}  ${String(Math.round(l.percentUsed)).padStart(3)}%  ${name}${reset}`)
  }
  if (!u.limits.length) lines.push('5-hour and weekly limits: not reported yet (claude.ai plans, after the first reply)')
  if (u.context.percent !== undefined) {
    const tokens = u.context.tokens !== undefined ? ` · ${k(u.context.tokens)} of ${k(u.context.window)} tokens` : ''
    lines.push(`${bar(u.context.percent)}  ${String(Math.round(u.context.percent)).padStart(3)}%  context${tokens}`)
  }
  if (u.cache) {
    const left = u.cache.isWarm && u.cache.expiresAt !== undefined ? ` · expires in ${span(u.cache.expiresAt - nowMs)}` : ''
    lines.push(`prompt cache ${u.cache.isWarm ? 'warm' : 'cold'} (${u.cache.ttl})${left}`)
  }
  if (u.usd !== null) lines.push(`$${u.usd.toFixed(2)} this session (Claude Code's estimate, not the bill)`)
  return [...lines, '', ...planLines(p)].join('\n')
}

export const register: Register = on => {
  on('session.start', async ($, e, next) => {
    const result = await next(e)
    await $.command.register({ name: 'carpool-band', description: 'Show or hide the Carpool usage band' })
    await Promise.allSettled([measure($), planState($)])
    return result
  })

  on('session.measure', async ($, e, next) => {
    await measure($)
    return next(e)
  })

  on('turn.complete', async ($, e, next) => {
    await Promise.allSettled([measure($), planState($)])
    return next(e)
  })

  on('command.run', { command: 'carpool-band' }, async ($, e, next) => {
    const hidden = await update($, isHidden, h => !h)
    return { text: hidden ? 'Carpool band hidden; /carpool-band shows it again.' : 'Carpool band shown.' }
  })

  on('command.run', { command: 'carpool:status' }, async ($, e, next) => {
    const [u, at] = await Promise.all([$.session.usage(), $.clock.now(), planState($)])
    const now: Now = {
      limits: u.rateLimits.map(l => ({ kind: l.kind, percentUsed: l.percentUsed, resetsAt: l.resetsAt })),
      context: u.context,
      usd: u.cost?.usd ?? null,
      cache: u.promptCache
        ? { isWarm: u.promptCache.isWarm, ttl: u.promptCache.ttl, expiresAt: u.promptCache.expiresAt }
        : null,
    }
    return { text: statusText(now, await read($, plan), at), isTextDisplayOnly: true }
  }).catch(($, e, next) => next(e)) // a failure here runs the command's text version instead

  on('ui.render', { component: 'AbovePrompt' }, async ($, e, next) => {
    const u = await read($, usage)
    const p = await read($, plan)
    if (e.props.hasSurvey || (await read($, isHidden)) || (u === null && p === null)) {
      return next(e)
    }
    const { Box, Button, Text } = $.ui.resolve(e)
    const session = [
      u !== null && u.contextPercent !== null ? `context ${Math.round(u.contextPercent)}%` : '',
      u !== null && u.usd !== null ? `$${u.usd.toFixed(2)} this session` : '',
    ].filter(Boolean).join(' · ')

    return (
      <Box flexDirection="column">
        <Box gap="md">
          <Text bold>carpool</Text>
          {u !== null && u.limits.length ? (
            u.limits.map(l => (
              <Text key={l.kind} color={l.percentUsed >= 80 ? 'warning' : undefined}>
                {LABEL[l.kind] ?? l.kind} {bar(l.percentUsed)} {Math.round(l.percentUsed)}%
              </Text>
            ))
          ) : (
            <Text dimColor>plan usage appears after the first reply</Text>
          )}
          {session ? <Text dimColor>{session}</Text> : null}
          <Button key="hide" label="Hide" onPress={() => update($, isHidden, () => true)} />
        </Box>
        <Text dimColor>{planLine(p)}</Text>
      </Box>
    )
  })
}

async function measure($: EngineInterface): Promise<void> {
  const u = await $.session.usage()
  const now: Usage = {
    limits: u.rateLimits.map(l => ({ kind: l.kind, percentUsed: l.percentUsed, resetsAt: l.resetsAt })),
    contextPercent: u.context.percent ?? null,
    usd: u.cost?.usd ?? null,
  }
  await update($, usage, () => now)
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
