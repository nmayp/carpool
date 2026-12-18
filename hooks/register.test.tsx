import { expect, test } from 'claude-code/testing'

const BAND = {
  plugin: 'carpool',
  component: 'AbovePrompt',
  props: {
    hasSurvey: false,
    isCollapsed: false,
    isWorking: false,
    maxRows: 4,
    bodyColumns: 120,
    scroll: { offset: 0, bodyRows: 4 },
    view: {},
  },
} as const

const PLAN = {
  format: 'carpool-band/1', project: 'alpha', arm: 'policy', workflow: 'claude-code:alpha',
  levers: ['trim', 'cache-5m'], plan: ['trim', 'cache-5m', 'fanout'], trial: ['fanout'], enabled: true,
  share_pct: 50, reason: '', saving: 0.12, kill_switch: false,
  arms: { policy: { sessions: 14, tasks: 20, checked: 9, passed: 9, usd: 4.1 },
          control: { sessions: 12, tasks: 18, checked: 8, passed: 7, usd: 4.2 } },
}

function engine(on: any, plan: unknown, usage?: unknown) {
  on('session.start', (_: unknown, e: { cwd: string }) => ({ cwd: e.cwd }))
  on('command.register', () => ({ value: { command: 'carpool-band' } }))
  on('session.id', () => ({ value: 'abc' }))
  on('session.cwd', () => ({ value: '/work/alpha' }))
  on('fs.exists', () => ({ value: true }))
  on('process.run', () => ({ value: { exitCode: 0, stdout: JSON.stringify(plan), stderr: '' } }))
  on('session.usage', () => ({
    value: usage ?? {
      startedAt: 0,
      context: { window: 200000, percent: 38 },
      rateLimits: [{ kind: 'five_hour', percentUsed: 23 }, { kind: 'seven_day', percentUsed: 81 }],
      cost: { usd: 1.24 },
    },
  }))
}

test('the band shows plan usage, the session and the plan, on the terminal and the desktop', async ($, on) => {
  engine(on, PLAN)
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface })
    expect((await ui.find({ type: 'Text', text: /^5h/ }))?.text).toBe('5h ▰▰▱▱▱▱▱▱▱▱ 23%')
    expect((await ui.find({ type: 'Text', text: /^week/ }))?.text).toBe('week ▰▰▰▰▰▰▰▰▱▱ 81%')
    expect((await ui.find({ type: 'Text', text: /context/ }))?.text).toBe('context 38% · $1.24 this session')
    const line = (await ui.find({ type: 'Text', text: /plan trim/ }))?.text
    expect(line).toBe('plan trim + cache-5m · trial fanout · this session: plan · 14 plan / 12 plain sessions · '
      + 'tests passed 100% vs 88% · saved 12% per task (point estimate)')
    await ui.unmount()
  }
})

test('Hide takes the band away', async ($, on) => {
  engine(on, { ...PLAN, plan: [], arms: {} })
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: /no plan yet/ }))?.text).toBe('no plan yet: carpool plan --apply')
  await ui.press({ key: 'hide' })
  expect(await ui.find({ type: 'Text', text: /carpool/ })).toBeUndefined()
  await ui.unmount()
})

test('/carpool:status answers with bars, without a model turn', async ($, on) => {
  on('clock.now', () => ({ value: Date.parse('2026-12-18T12:00:00Z') }))
  engine(on, PLAN, {
      startedAt: 0,
      context: { tokens: 76000, window: 200000, percent: 38 },
      rateLimits: [
        { kind: 'five_hour', percentUsed: 23, resetsAt: '2026-12-18T14:10:00Z' },
        { kind: 'seven_day', percentUsed: 81 },
      ],
      cost: { usd: 1.24 },
      promptCache: { isWarm: true, ttl: '1h', expiresAt: Date.parse('2026-12-18T12:42:00Z') },
  })
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const r = await $.command.run({
    command: 'carpool:status', args: '', origin: { kind: 'composer' }, presentation: { isFullscreen: false, columns: 100 },
  })
  expect(r.isTextDisplayOnly).toBe(true)
  expect(r.text).toBe([
    'status',
    '▰▰▱▱▱▱▱▱▱▱   23%  5-hour limit · resets in 2h 10m',
    '▰▰▰▰▰▰▰▰▱▱   81%  weekly limit',
    '▰▰▰▰▱▱▱▱▱▱   38%  context · 76k of 200k tokens',
    'prompt cache warm (1h) · expires in 42m',
    "$1.24 this session (Claude Code's estimate, not the bill)",
    '',
    'plan      trim + cache-5m · on trial: fanout',
    '          ▰▰▰▰▰▱▱▱▱▱ 50% of sessions; 50% stay plain to measure it',
    'session   plan',
    'so far    14 plan / 12 plain sessions',
    'tests     100% passed with the plan, 88% plain',
    'saving    12% per task (point estimate; carpool plan --status has the range)',
  ].join('\n'))
})
