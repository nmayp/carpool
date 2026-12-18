// The Carpool band above the prompt: plan usage (5-hour and weekly windows), this session's context and cost, and
// what Carpool's plan does here (its levers, this session's arm, and what the plan's sessions realized so far).
// The plan figures come from carpool/holdout_arm.py, the same code the hooks use; nothing leaves the machine.
import { atom, read, update } from 'claude-code'
import type { EngineInterface, Register } from 'claude-code'

import type { Plan, Usage } from '../types'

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
