import { expect, mock, test } from 'claude-code/testing'

import { BLUE, BUILD, CLEAR_KEEP, COUNT, FOLLOW_MS, SKY, W1H, newerBuild, sentence, clearOld, counted, cutSkills, deferredSizes, instructionSizes, listUnits, readRatio, reached, BENCH_ARM, WARM_PROMPT, warmNext } from './register'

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
const ROOMY = { ...BAND, props: { ...BAND.props, maxRows: 20 } } as const

/** The band's pair, in order: the label, then each side's name and figure. */
const pairWords = (w: string[]) => w.filter(x => /^(5-hour limit.*|This chat's cost|Without Carpool|With Carpool|Without|With|counting|≈?\$?\d.*%?)$/.test(x))

/** Every Text's words, in order. */
async function words(ui: any): Promise<string[]> {
  return (await ui.findAll({ type: 'Text' })).map((x: any) => x.text.trim() || x.text)
}

const PLAN = {
  format: 'carpool-band/1', project: 'alpha', arm: 'policy', workflow: 'claude-code:alpha',
  levers: ['trim', 'cache-5m'], plan: ['trim', 'cache-5m', 'fanout'], trial: ['fanout'], enabled: true,
  share_pct: 50, reason: '', saving: 0.12, kill_switch: false,
  arms: { policy: { sessions: 14, tasks: 20, checked: 9, passed: 9, usd: 4.1 },
          control: { sessions: 12, tasks: 18, checked: 8, passed: 7, usd: 4.2 } },
}

const runs: { argv?: string[]; init?: { env?: Record<string, string> } }[] = []

function engine(on: any, plan: unknown, usage?: unknown, turns = 0, exists: (path: string) => boolean = () => true) {
  runs.length = 0
  on('session.start', (_: unknown, e: { cwd: string }) => ({ cwd: e.cwd }))
  on('session.turns', () => ({ value: turns }))
  on('clock.now', () => ({ value: 7 }))
  on('command.register', () => ({ value: { command: 'carpool-band' } }))
  on('session.id', () => ({ value: 'abc' }))
  on('session.cwd', () => ({ value: '/work/alpha' }))
  on('fs.exists', (_: unknown, e: { path: string }) => ({ value: exists(e.path) }))
  // the re-plan at session start prints how many policies it wrote: none, as the plan is current
  on('process.run', (_: unknown, e: { argv?: string[]; init?: { env?: Record<string, string> } }) => {
    runs.push(e)
    if (e.argv?.[0] === 'bash') return { value: { exitCode: 0, stderr: '', stdout: '' } } // the copy is current
    const bench = e.init?.env?.CARPOOL_ARM
    const p = bench === 'control' ? { ...(plan as object), arm: 'control', deliver: {} } : plan
    return { value: { exitCode: 0, stderr: '',
      stdout: (e.argv ?? []).some(a => a.includes('auto()')) ? '0\n' : JSON.stringify(p) } }
  })
  on('session.usage', (_: unknown, e: unknown) => ({
    value: typeof usage === 'function' ? usage(e) : usage ?? {
      startedAt: 0,
      context: { window: 200000, percent: 38 },
      rateLimits: [{ kind: 'five_hour', percentUsed: 23 }, { kind: 'seven_day', percentUsed: 81 }],
      cost: { usd: 1.24 },
    },
  }))
}

const SAVES = { ...PLAN, plan: ['trim'], trial: [], missing: [], estimate: { saving: 0.2, range: [0.1, 0.3], source: 'replay', n: 5 } }

/** The session's usage as it grows: a first look at the limits, then the same windows after a dollar more. */
function growing(limits: boolean) {
  let n = 0
  return () => {
    n += 1
    const later = n > 1
    return {
      startedAt: 0, context: { window: 200000, percent: 10 }, cost: { usd: later ? 2.0 : 1.0 },
      rateLimits: limits ? [{ kind: 'five_hour', percentUsed: later ? 23 : 20, resetsAt: 'a' },
                            { kind: 'seven_day', percentUsed: later ? 11 : 10, resetsAt: 'b' }] : [],
    }
  }
}

const TURN = { turnId: 't', reason: 'answer', answer: '', durationMs: 1, isAborted: false,
  // 200 + 300 + 0.03 x 10000 + 4 x 50: 1000 plan units
  usage: { input_tokens: 200, cache_creation_input_tokens: 300, cache_read_input_tokens: 10000, output_tokens: 50, model: 'm' } } as const
const PLAN_SAVES = { ...SAVES, estimate: { ...SAVES.estimate, plan_saving: 0.25, plan_range: [0.1, 0.4] } }

test("on a subscription the band shows the 5-hour limit without Carpool and with it, and nothing else", async ($, on) => {
  engine(on, PLAN_SAVES, growing(true))
  on('turn.complete', () => ({ text: '' }))
  requests(on, [TURN.usage])
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await step($, 0)
  await $.turn.complete(TURN)
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...ROOMY, surface, props: { ...ROOMY.props, maxRows: 30 } })
    const w = await words(ui)
    // the 5-hour window moved 3 points over the session's 1000 plan units since its first look: with Carpool the app's
    // own reading, 23%; without it that reading plus the point Carpool saved here at the expected 25% (4 points, not 3)
    expect(pairWords(w)).toEqual(['5-hour limit', 'Without Carpool', '≈24.0%', 'With Carpool', '23%'])
    // nothing else: no sentence, other limits, ranges, dollars or commands
    expect(w.some(x => /Weekly|Saved|Expected|±|\$|\/carpool/.test(x))).toBe(false)
    // thin bars: without Carpool sky blue, with Carpool Carpool's own
    const bars = (await ui.findAll({ type: 'Text' })).filter(x => /^━+$/.test(x.text))
    expect(bars.map(x => x.props.color)).toEqual([SKY, BLUE])
    await ui.unmount()
  }
})

test('on a subscription before the 5-hour limit moves the side without Carpool counts on, and never dollars', async ($, on) => {
  engine(on, SAVES, () => ({ startedAt: 0, context: { window: 200000, percent: 10 }, cost: { usd: 1.0 },
    rateLimits: [{ kind: 'five_hour', percentUsed: 20, resetsAt: 'a' }] }))
  on('turn.complete', () => ({ text: '' }))
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await $.turn.complete(TURN)
  const ui = await $.ui.mount({ ...ROOMY, surface: 'terminal' })
  const w = await words(ui)
  // the app's reading with Carpool; this chat's part of it not known yet
  expect(pairWords(w)).toEqual(['5-hour limit', 'Without Carpool', 'counting', 'With Carpool', '20%'])
  expect(w.some(x => x.includes('$'))).toBe(false)
  await ui.unmount()
})

test('with no usage limits the band shows this chat\'s cost without Carpool and with it, and Hide takes it away', async ($, on) => {
  engine(on, { ...SAVES, arm: 'control' }, growing(false))
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...ROOMY, surface: 'terminal' })
  const w = await words(ui)
  // a plain chat paid $1.00 without Carpool; with it, at the expected 20%, about $0.80
  expect(pairWords(w)).toEqual(["This chat's cost", 'Without Carpool', '$1.00', 'With Carpool', '≈$0.80'])
  expect(w.some(x => /limit/.test(x))).toBe(false) // dollars: no plan limits
  // the bars: thin lines, the filled part in its blue and a dim track
  const bars = (await ui.findAll({ type: 'Text' })).filter(x => /^[━─]+$/.test(x.text))
  expect(bars.filter(x => x.text[0] === '━').map(x => x.props.color)).toEqual([SKY, BLUE])
  expect(bars.filter(x => x.text[0] === '─').every(x => x.props.dimColor)).toBe(true)
  await ui.press({ key: 'hide' })
  expect(await ui.find({ type: 'Text', text: /^Without Carpool/ })).toBeUndefined()
  await ui.unmount()
})

test('with no usage limits a chat with Carpool shows what it would have cost without', async ($, on) => {
  engine(on, SAVES, growing(false))
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...ROOMY, surface: 'terminal' })
  // $1.00 with Carpool at the expected 20%: about $1.25 without it
  expect(pairWords(await words(ui))).toEqual(["This chat's cost", 'Without Carpool', '≈$1.25', 'With Carpool', '$1.00'])
  await ui.unmount()
})

const RUN = { command: 'carpool:status', args: '', origin: { kind: 'composer' }, presentation: { isFullscreen: false, columns: 100 } } as const

const USAGE = { startedAt: 0, context: { window: 200000, percent: 38 }, rateLimits: [], cost: { usd: 9.0 } }

const EST = { saving: 0.1, range: [0.04, 0.15], source: 'replay', n: 18 }
const VIEW = [
  { heading: 'not applied here, so not saved', items: [{ title: 'clear old tool results on a cold cache', saving: 0.05,
    range: [0, 0.07], why: 'Claude Code has no setting for it' }] },
  { heading: 'not measured on your history', items: [{ title: 'same-chat queue', saving: null, range: null,
    why: 'only for queued tasks: carpool code TASKS' }] },
]

test('/carpool:status: the sign, without and with, the saving with its range; --levers adds every lever', async ($, on) => {
  engine(on, { ...PLAN, missing: [], estimate: EST, view: VIEW }, USAGE)
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const short = await $.command.run(RUN)
  expect(short.isTextDisplayOnly).toBe(true)
  expect(short.text?.split('\n').slice(-2)).toEqual(['', '● /carpool:status --levers'])
  const r = await $.command.run({ ...RUN, args: '--levers' })
  expect(r.text).toBe([
    'C: Carpool   Expected to save 10% on this chat · about $1.00',
    '',
    'At list price: saves 10% · likely 4.0% to 15%',
    '',
    'Without   $10.00',
    'With      $9.00',
    '',
    'Not applied here, so not saved:',
    '· Clear old tool results on a cold cache: 5.0% (likely 0.0% to 7.0%), Claude Code has no setting for it',
    '',
    'Not measured on your history:',
    '· Same-chat queue: not measured, only for queued tasks: carpool code TASKS',
  ].join('\n'))
})

test('/carpool:status claims nothing for a session the plan did not reach', async ($, on) => {
  engine(on, { ...PLAN, plan: ['trim'], trial: [], missing: ['trim'], estimate: EST }, USAGE)
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const lines = (await $.command.run(RUN)).text?.split('\n') ?? []
  expect(lines.slice(0, 4)).toEqual(['C: Carpool   Saves 0%: the plan did not reach this session', '', 'Without   $9.00', 'With      $9.00'])
})

test('the band claims no saving for a session the plan did not reach, not even the expected one', async ($, on) => {
  engine(on, { ...PLAN, plan: ['trim'], trial: [], missing: ['trim'], estimate: EST }, USAGE)
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...ROOMY, surface: 'terminal' })
  const w = await words(ui)
  await ui.unmount()
  expect(pairWords(w)).toEqual(["This chat's cost", 'Without Carpool', '$9.00', 'With Carpool', '$9.00'])
})

const FILES = { delivered: '/home/u/.carpool/mod-sessions/abc.json', app: '/home/u/.carpool/app-startup.json' }
const DELIVER = { trim: { tools: ['Workflow', 'ListAgents'], skill_chars: 150 }, defer: { keep: ['mcp__remote__get_environment'] } }
const ENGINE = { name: 'engine', plugin: 'engine', tier: 'core' } as const

const cached = (cache: { isWarm: boolean }) => () => ({ ...USAGE, promptCache: cache })

function levers(on: any, writes: { path: string; text: string }[], seen: string[] = []) {
  on('fs.write', (_: unknown, e: { path: string; text: string }) => { writes.push(e); return { value: undefined } })
  on('tool.offer', () => ({ isOffered: true }))
  on('tool.describe', (_: unknown, e: { description: string }) => ({ description: e.description }))
  on('prompt.attachment', (_: unknown, e: { text: string }) => ({ text: e.text }))
  on('prompt.submit', (_: unknown, e: { text: string }) => { seen.push(e.text); return { text: e.text } })
  on('turn.complete', () => ({ text: '' }))
}

test('the policy arm gets trim and the start-up deferral from its first request, and the session records it', async ($, on) => {
  const writes: { path: string; text: string }[] = []
  engine(on, { ...PLAN, plan: ['trim', 'startup-audit'], trial: [], deliver: DELIVER, files: FILES, startup_used: [] },
    cached({ isWarm: true }))
  levers(on, writes)
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  expect(writes.map(w => [w.path, JSON.parse(w.text)])).toEqual(
    [[FILES.delivered, { levers: ['trim', 'startup-audit'], from_start: true, at: 7 }]])
  const offer = (tool: string, kind: 'list' | 'call' = 'list') => $.tool.offer({ tool, provider: ENGINE, for: kind })
  expect(await offer('Workflow')).toEqual({ isOffered: false })
  expect(await offer('Workflow', 'call')).toEqual({ isOffered: true }) // called anyway: it runs
  expect(await offer('Bash')).toEqual({ isOffered: true })
  const describe = (tool: string) => $.tool.describe({ tool, description: 'd', provider: ENGINE })
  expect(await describe('mcp__remote__create_session')).toEqual({ description: 'd', isDeferred: true })
  expect(await describe('mcp__remote__get_environment')).toEqual({ description: 'd' })
  expect(await describe('Bash')).toEqual({ description: 'd' })
  const listing = `- short: fine\n- long: ${'x'.repeat(400)}\nfooter`
  const cut = (await $.prompt.attachment({ type: 'skill_listing', text: listing } as any)).text
  expect(cut).toBe(`- short: fine\n- long: ${'x'.repeat(149)}…\nfooter`)
})

test('a new chat gets the plan from its start, so the band shows the saving, not that the plan missed it', async ($, on) => {
  const writes: { path: string; text: string }[] = []
  engine(on, { ...SAVES, missing: ['trim'], deliver: { trim: DELIVER.trim }, files: FILES })
  levers(on, writes)
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  // the plan reached it: the side without Carpool waits for this chat's part of the limit, rather than equal the other
  expect(pairWords(await words(ui))).toEqual(['5-hour limit', 'Without Carpool', 'counting', 'With Carpool', '23%'])
  await ui.unmount()
})

test('before a first request the band says it is counting and shows no cost: it cannot tell a plan from dollars yet', async ($, on) => {
  engine(on, SAVES, { ...USAGE, cost: { usd: 0 } })
  await $.session.start({ cwd: '/work/alpha', surface: 'vscode', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'vscode' })
  const w = await words(ui)
  expect(w).toContain('counting from the first request')
  expect(w.some(x => /cost|\$|limit/i.test(x))).toBe(false)
  await ui.unmount()
})

test("the band is in the theme's own text colour with no ground, blue only for its marks; Hide only in the terminal", async ($, on) => {
  engine(on, SAVES, USAGE)
  await $.session.start({ cwd: '/work/alpha', surface: 'desktop', isInteractive: true })
  for (const surface of ['desktop', 'terminal'] as const) {
    const ui = await $.ui.mount({ ...ROOMY, surface })
    // no card: the only grounds are the bars' (a track and its fill)
    expect((await ui.findAll({ type: 'Box' })).every(b => !b.props.borderStyle
      && (!b.props.backgroundColor || ['promptBorder', 'text', BLUE].includes(String(b.props.backgroundColor))))).toBe(true)
    const texts = await ui.findAll({ type: 'Text' })
    expect(texts.every(x => [undefined, BLUE, SKY].includes(x.props.color as string | undefined))).toBe(true)
    // blue only on the colon of C: and the bars
    expect(texts.filter(x => x.props.color !== undefined).every(x => /^(:|━+)$/.test(x.text))).toBe(true)
    // the mark in bold, and the bars; the words plain
    expect(texts.filter(x => x.props.bold && !/^━+$/.test(x.text)).map(x => x.text.trim())).toEqual(['C', ':', 'Carpool'])
    expect(!!(await ui.find({ type: 'Button' }))).toBe(surface === 'terminal')
    await ui.unmount()
  }
})

test('the band: the 5-hour limit without Carpool and with it, on one line where it fits, under it where not', async ($, on) => {
  engine(on, SAVES, USAGE)
  on('turn.complete', () => ({ text: '' }))
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await $.command.run({ ...RUN, command: 'carpool-band', args: 'demo' })
  const draw = async (surface: 'terminal' | 'desktop' | 'mobile', maxRows: number, bodyColumns = 120) => {
    const ui = await $.ui.mount({ ...BAND, surface, props: { ...BAND.props, maxRows, bodyColumns } })
    const w = await words(ui)
    const bars = (await ui.findAll({ type: 'Text' })).filter(x => /^━+$/.test(x.text)).length
    await ui.unmount()
    return { w, bars }
  }
  // the demo's invented chat saved 0.9 points of the 5-hour limit: with Carpool the reading, 23%, without it 23.9%
  const PAIR = ['5-hour limit (demo)', 'Without Carpool', '≈23.9%', 'With Carpool', '23%']
  for (const surface of ['terminal', 'desktop', 'mobile'] as const) {
    for (const maxRows of [1, 2, 3, 4, 8, 12]) {
      const { w, bars } = await draw(surface, maxRows)
      expect(pairWords(w)).toEqual(PAIR)
      expect(bars).toBe(2)
      expect(w.some(x => /Weekly|Saved|Expected|±|Range|\/carpool|[⠀-⣿]/.test(x))).toBe(false)
    }
  }
  // a narrow terminal: the two sides under the limit given three rows; else one line, short names and no bars
  expect(await draw('terminal', 3, 60)).toEqual({ w: expect.arrayContaining(PAIR), bars: 2 })
  const tight = await draw('terminal', 2, 60)
  expect([pairWords(tight.w), tight.bars]).toEqual([['5-hour limit (demo)', 'Without', '≈23.9%', 'With', '23%'], 0])
})

test('typing in the prompt: as the rows shrink the band keeps the 5-hour pair, and an empty reading keeps the limit', async ($, on) => {
  let n = 0
  engine(on, SAVES, () => {
    n += 1 // the first reading has the limits, the later ones none (as one can while the prompt is typed in)
    return { startedAt: 0, context: { window: 200000, percent: 10 }, cost: { usd: 1.0 },
      rateLimits: n === 1 ? [{ kind: 'five_hour', percentUsed: 3, resetsAt: 'a' }, { kind: 'seven_day', percentUsed: 24, resetsAt: 'b' }] : [] }
  })
  on('session.measure', (_, e) => ({ changed: e.changed }))
  await $.session.start({ cwd: '/work/alpha', surface: 'desktop', isInteractive: true })
  const at = (rateLimits: unknown[]) => ({ context: { window: 200000, percent: 10 }, rateLimits, changed: ['rateLimits'] }) as any
  await $.session.measure(at([{ kind: 'five_hour', percentUsed: 3, resetsAt: 'a' }]))
  await $.session.measure(at([])) // a window left: an empty reading
  for (const surface of ['desktop', 'terminal'] as const) {
    for (const [maxRows, isWorking] of [[12, false], [8, true], [5, false], [4, true], [4, false]] as const) {
      const ui = await $.ui.mount({ ...BAND, surface, props: { ...BAND.props, maxRows, isWorking, scroll: { offset: 0, bodyRows: maxRows - 1 } } })
      const w = await words(ui)
      await ui.unmount()
      expect(w.some(x => /\$|cost/.test(x))).toBe(false)
      // the last reading's limit stays through an empty one; this chat's part of it not known yet
      expect(pairWords(w)).toEqual(['5-hour limit', 'Without Carpool', 'counting', 'With Carpool', '3%'])
    }
  }
})

test('between turns: a turn end that reads no limits keeps the 5-hour pair, and the log says so', async ($, on) => {
  let n = 0
  const writes: { path: string; text: string }[] = []
  engine(on, { ...SAVES, files: { delivered: '/c/d.json', app: '/c/app.json' } }, () => {
    n += 1
    return { startedAt: 0, context: { window: 200000, percent: 10 }, cost: { usd: 1.0 },
      rateLimits: n <= 2 ? [{ kind: 'five_hour', percentUsed: 3, resetsAt: 'a' }] : [] }
  })
  on('fs.write', (_: unknown, e: { path: string; text: string }) => { writes.push(e); return { value: undefined } })
  on('turn.complete', () => ({ text: '' }))
  await $.session.start({ cwd: '/work/alpha', surface: 'desktop', isInteractive: true })
  await $.turn.complete({ text: '' } as any)
  await $.turn.complete({ text: '' } as any) // idle: no limits read
  for (const isWorking of [true, false]) {
    const ui = await $.ui.mount({ ...BAND, surface: 'desktop', props: { ...BAND.props, maxRows: 12, isWorking } })
    const w = await words(ui)
    await ui.unmount()
    expect(pairWords(w)).toEqual(['5-hour limit', 'Without Carpool', 'counting', 'With Carpool', '3%'])
  }
  const log = writes.filter(x => x.path.endsWith('band-trace-log.jsonl')).at(-1)!.text.trim().split('\n').map(x => JSON.parse(x))
  expect(log.length).toBeLessThanOrEqual(40)
  expect(log.some(x => x.why === 'measure:turn' && x.rateLimitsRead === 0 && x.unit === 'plan')).toBe(true)
  expect(log.filter(x => x.why === 'render').map(x => [x.isWorking, x.unit, x.rows]))
    .toEqual([[true, 'plan', ['five_hour-counting']], [false, 'plan', ['five_hour-counting']]])
})

test('a draw that sees no limits (the app after a reload) shows the last limits a reading saved, until they reset', async ($, on) => {
  engine(on, { ...SAVES, files: { delivered: '/c/d.json', app: '/c/app.json' } },
    () => ({ startedAt: 0, context: { window: 200000, percent: 10 }, cost: { usd: 1.0 }, rateLimits: [] }))
  let resetsAt = '2999-01-01T00:00:00.000Z'
  on('fs.read', (_: unknown, e: { path: string }) => (e.path.endsWith('band-limits.json')
    ? { value: JSON.stringify({ limits: [{ kind: 'five_hour', percentUsed: 3, resetsAt }] }) } : { value: '' }))
  on('fs.write', () => ({ value: undefined }))
  await $.session.start({ cwd: '/work/alpha', surface: 'desktop', isInteractive: true })
  const draw = async () => {
    const ui = await $.ui.mount({ ...BAND, surface: 'desktop', props: { ...BAND.props, maxRows: 12 } })
    const w = await words(ui)
    await ui.unmount()
    return w
  }
  expect(pairWords(await draw())).toEqual(['5-hour limit', 'Without Carpool', 'counting', 'With Carpool', '3%'])
  resetsAt = '1960-01-01T00:00:00.000Z' // reset since: still a plan's band, never dollars for want of a reading
  expect(pairWords(await draw())).toEqual(['5-hour limit', 'Without Carpool', 'counting', 'With Carpool', 'counting'])
})

test('the band keeps one unit: a claude.ai login is a plan before any reading, an API key is dollars', async ($, on) => {
  on('session.identity', () => ({ value: { kind: 'claude.ai' } as any }))
  engine(on, { ...SAVES, files: { delivered: '/c/d.json', app: '/c/app.json' } },
    () => ({ startedAt: 0, context: { window: 200000, percent: 10 }, cost: { usd: 1.0 }, rateLimits: [] }))
  on('fs.read', (_: unknown, e: { path: string }) => (e.path.endsWith('band-limits.json')
    ? { value: JSON.stringify({ limits: [{ kind: 'five_hour', percentUsed: 3, resetsAt: '1960-01-01T00:00:00.000Z' }], on_plan: true }) }
    : { value: '' }))
  on('fs.write', () => ({ value: undefined }))
  await $.session.start({ cwd: '/work/alpha', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop', props: { ...BAND.props, maxRows: 12 } })
  const w = await words(ui)
  await ui.unmount()
  expect(pairWords(w)).toEqual(['5-hour limit', 'Without Carpool', 'counting', 'With Carpool', 'counting'])
  expect(w.some(x => x.includes('$'))).toBe(false)
})

test('the log names the unit the band draws: a claude.ai login is a plan before its first reading', async ($, on) => {
  on('session.identity', () => ({ value: { kind: 'claude.ai' } as any }))
  let reads = 0 // the engine reports no usage at first (the chat has made no request yet), then a reading with no limits
  engine(on, { ...SAVES, files: { delivered: '/c/d.json', app: '/c/app.json' } }, () => {
    reads += 1
    if (reads <= 2) throw new Error('no usage yet')
    return { startedAt: 0, context: { window: 200000, percent: 10 }, cost: { usd: 1.0 }, rateLimits: [] }
  })
  const writes: { path: string; text: string }[] = []
  on('fs.write', (_: unknown, e: { path: string; text: string }) => { writes.push(e); return { value: undefined } })
  await $.session.start({ cwd: '/work/alpha', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop', props: { ...BAND.props, maxRows: 12 } })
  await ui.unmount()
  const log = writes.filter(x => x.path.endsWith('band-trace-log.jsonl')).at(-1)!.text.trim().split('\n').map(x => JSON.parse(x))
  expect(log.some(x => x.why === 'not drawn: no reading')).toBe(true)
  expect(log.map(x => x.unit)).toEqual(log.map(() => 'plan'))
})

test('an API-key login shows dollars, whatever an earlier plan login on this machine kept', async ($, on) => {
  on('session.identity', () => ({ value: { kind: 'api-key' } as any }))
  engine(on, { ...SAVES, files: { delivered: '/c/d.json', app: '/c/app.json' } },
    () => ({ startedAt: 0, context: { window: 200000, percent: 10 }, cost: { usd: 1.0 }, rateLimits: [] }))
  on('fs.read', (_: unknown, e: { path: string }) => (e.path.endsWith('band-limits.json')
    ? { value: JSON.stringify({ limits: [], on_plan: true }) } : { value: '' }))
  on('fs.write', () => ({ value: undefined }))
  await $.session.start({ cwd: '/work/alpha', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop', props: { ...BAND.props, maxRows: 12 } })
  const w = await words(ui)
  await ui.unmount()
  expect(pairWords(w)).toEqual(["This chat's cost", 'Without Carpool', '≈$1.25', 'With Carpool', '$1.00'])
  expect(w.some(x => /limit/.test(x))).toBe(false)
})

/** A chat whose stored count was made by build `b`: how many requests the count holds after one more. */
async function carried($: any, on: any, b: string): Promise<number> {
  const writes: { path: string; text: string }[] = []
  const stored = { limits: [{ kind: 'five_hour', percentUsed: 4, resetsAt: 'a' }], contextPercent: 10, usd: 1, units: 0, base: {},
    meas: { a: 100, cr: 1000, o: 10, cw: 50, cr2: 500, wu: 1, su: 0.1, n: 5, f: 0, b } }
  let isSeeded = false // what the earlier build stored, read once; then the store's own
  on('state.get', (_: unknown, e: { key: string }, next: (e: unknown) => unknown) =>
    (e.key === 'usage' && !isSeeded ? (isSeeded = true, { value: { value: stored, version: 0 } }) : next(e)))
  engine(on, { ...PLAN, plan: ['trim'], trial: [], deliver: { trim: DELIVER.trim }, files: FILES, trim_tool_tokens: 1000 },
    () => ({ ...USAGE, rateLimits: [{ kind: 'five_hour', percentUsed: 4, resetsAt: 'a' }] }))
  levers(on, writes)
  requests(on, [{ input_tokens: 0, cache_creation_input_tokens: 500, cache_read_input_tokens: 5000, output_tokens: 100 }])
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await step($, 0)
  return JSON.parse(writes.filter(x => x.path.endsWith('band-trace.json')).at(-1)!.text).counted
}

test('a new build keeps the count an earlier build made under the same counting rule', async ($, on) => {
  expect(await carried($, on, COUNT)).toBe(6)
})

test('a count made under another counting rule starts over', async ($, on) => {
  expect(await carried($, on, '2026-12-19.5')).toBe(1) // it counted a cache read at 0.1 of the input price, not 0.05
})

test('a count made before 1-hour writes were weighed (results/plan-meter) starts over too', async ($, on) => {
  expect(await carried($, on, '2026-12-19.7')).toBe(1)
})

test('sentence case: the first letter in capitals, the rest as written', () => {
  expect(sentence('saves 0%: the plan did not reach this session')).toBe('Saves 0%: the plan did not reach this session')
  expect(sentence('5-hour limit')).toBe('5-hour limit')
  expect(sentence('')).toBe('')
})

test('a session that began before waits for its cache to expire, then sends the levers with that rewrite', async ($, on) => {
  const writes: { path: string; text: string }[] = []
  const cache = { isWarm: true }
  engine(on, { ...PLAN, plan: ['trim'], trial: [], deliver: { trim: DELIVER.trim }, files: FILES, missing: ['trim'] }, cached(cache), 3)
  levers(on, writes)
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const submit = () => $.prompt.submit({ text: 'go', origin: { kind: 'composer' } } as any)
  await submit()
  expect(writes).toEqual([]) // warm: nothing breaks it
  expect(await $.tool.offer({ tool: 'Workflow', provider: ENGINE, for: 'list' })).toEqual({ isOffered: false })
  cache.isWarm = false
  await submit()
  expect(JSON.parse(writes[0]?.text ?? 'null')).toEqual({ levers: ['trim'], from_start: false, at: 7 })
  expect(await $.tool.offer({ tool: 'Workflow', provider: ENGINE, for: 'list' })).toEqual(
    { isOffered: false, breakPromptCache: true })
})

test('a tool trim left out comes back when the person asks for it, and only that one', async ($, on) => {
  const writes: { path: string; text: string }[] = []
  engine(on, { ...PLAN, plan: ['trim'], trial: [], deliver: { trim: DELIVER.trim }, files: FILES, missing: ['trim'] }, USAGE, 0)
  levers(on, writes)
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const say = (text: string) => $.prompt.submit({ text, origin: { kind: 'composer' } } as any)
  const offered = async (tool: string) => (await $.tool.offer({ tool, provider: ENGINE, for: 'list' }) as any).isOffered
  await say('Fix the GitHub workflow that fails on main') // the word alone doesn't ask for the tool
  expect(await offered('Workflow')).toBe(false)
  await say('Run a workflow that checks every module')
  expect(await offered('Workflow')).toBe(true)
  expect(await offered('ListAgents')).toBe(false)
})

test('the control arm gets nothing and measures what the deferral would move', async ($, on) => {
  const writes: { path: string; text: string }[] = []
  const mcpTools = [
    { name: 'mcp__remote__get_environment', serverName: 'remote', tokens: 900, isLoaded: true },
    { name: 'mcp__remote__create_session', serverName: 'remote', tokens: 4000, isLoaded: true },
    { name: 'mcp__quant__big', serverName: 'quant', tokens: 2000, isLoaded: true }, // auto mode: in front, not movable
    { name: 'mcp__quant__run', serverName: 'quant', tokens: 300, isLoaded: false }]
  engine(on, { ...PLAN, arm: 'control', deliver: {}, files: FILES, startup_used: ['mcp__remote__get_environment'] },
    (e: { breakdown?: string }) => ({ ...USAGE, context: { ...USAGE.context, ...(e?.breakdown ? { breakdown: { mcpTools } } : {}) } }))
  levers(on, writes)
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  expect(await $.tool.offer({ tool: 'Workflow', provider: ENGINE, for: 'list' })).toEqual({ isOffered: true })
  expect(await $.tool.describe({ tool: 'mcp__remote__create_session', description: 'd', provider: ENGINE }))
    .toEqual({ description: 'd' })
  await $.tool.describe({ tool: 'mcp__quant__big', description: 'd', provider: ENGINE, isDeferred: true })
  await $.turn.complete({ turnId: 't', reason: 'answer', answer: '', durationMs: 1, isAborted: false })
  expect(writes.filter(w => !/band-trace(\.json|-log\.jsonl)$/.test(w.path)).map(w => [w.path, JSON.parse(w.text)])).toEqual( // only the always-load tool a hook can move counts
    [[FILES.app, { mcp_tools: 6900, deferrable: 4000, at: 7 }]])
})

/** A model request beneath every plugin: the API's token counts for it. */
function requests(on: any, usages: object[]) {
  let i = 0
  on('turn.step', async function* () {
    return { turnId: 't', index: i, answer: '', toolUses: [], stopReason: 'end_turn', usage: { model: 'm', ...usages[i++] } }
  })
}

async function step($: any, index: number) {
  const s = $.turn.step({ turnId: 't', index, model: 'm', messageCount: 1 })
  for await (const _ of s) { /* the answer's chunks */ }
  return s.result
}

test("the saving is counted on this chat's own requests: the text Carpool took out, read or written", async ($, on) => {
  const writes: { path: string; text: string }[] = []
  engine(on, { ...PLAN, plan: ['trim'], trial: [], deliver: { trim: DELIVER.trim }, files: FILES, trim_tool_tokens: 1000 },
    () => ({ ...USAGE, rateLimits: [{ kind: 'five_hour', percentUsed: 20, resetsAt: 'a' }] }))
  levers(on, writes)
  requests(on, [ // a cold request writes the 1000 tokens trim took out; a warm one would read them at 0.03
    { input_tokens: 0, cache_creation_input_tokens: 5000, cache_read_input_tokens: 0, output_tokens: 100 },
    { input_tokens: 0, cache_creation_input_tokens: 500, cache_read_input_tokens: 5000, output_tokens: 100 }])
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await step($, 0)
  await step($, 1)
  const ui = await $.ui.mount({ ...ROOMY, surface: 'terminal' })
  // used 5400 + 1050 plan units; without Carpool 1000 + 30 more: 1030 / 7480 saved
  // the size of the text taken out, to within 10%, and 2 points of Claude's own variation: 10.6% to 16.9%
  const w = await words(ui)
  // the limit has not moved: this chat's part of it not known yet, so the band waits; the count is in /carpool:status
  expect(pairWords(w)).toEqual(['5-hour limit', 'Without Carpool', 'counting', 'With Carpool', '20%'])
  expect((await $.command.run(RUN)).text?.split('\n')[0]).toBe('C: Carpool   Saved 13.8% on this chat')
  await ui.unmount()
})

test('the end of a turn keeps the counted saving: reading the limits again does not drop the count', async ($, on) => {
  const writes: { path: string; text: string }[] = []
  engine(on, { ...PLAN, plan: ['trim'], trial: [], deliver: { trim: DELIVER.trim }, files: FILES, trim_tool_tokens: 1000 },
    () => ({ ...USAGE, rateLimits: [{ kind: 'five_hour', percentUsed: 20, resetsAt: 'a' }] }))
  levers(on, writes)
  requests(on, [
    { input_tokens: 0, cache_creation_input_tokens: 5000, cache_read_input_tokens: 0, output_tokens: 100 },
    { input_tokens: 0, cache_creation_input_tokens: 500, cache_read_input_tokens: 5000, output_tokens: 100 }])
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await step($, 0)
  await step($, 1)
  await $.turn.complete({ turnId: 't', reason: 'answer', answer: '', durationMs: 1, isAborted: false })
  const ui = await $.ui.mount({ ...ROOMY, surface: 'terminal' })
  const w = await words(ui)
  expect(pairWords(w)).toEqual(['5-hour limit', 'Without Carpool', 'counting', 'With Carpool', '20%'])
  await ui.unmount()
  // /carpool:status gives the count in a sentence with its 90% range, and the band's pair
  const status = (await $.command.run(RUN)).text?.split('\n') ?? []
  expect(status.slice(0, 3)).toEqual(['C: Carpool   Saved 13.8% on this chat',
    "             This chat's saving: likely 11% to 17% (90% range)",
    '             5-hour limit: without Carpool counting, with Carpool 20%'])
  // the trace beside the plan's files says the same: the code, the count and the rows
  const traces = writes.filter(x => x.path.endsWith('band-trace.json')).map(x => JSON.parse(x.text))
  const last = traces.filter(x => x.why.startsWith('measure')).at(-1)
  expect([last.counted, last.hasMeas, last.rows.map((r: { key: string }) => r.key)]).toEqual([2, true, ['chat']])
  // and the room the band was given, and what it drew there
  expect(traces.at(-1).view).toMatchObject({ surface: 'terminal', maxRows: 20, bodyColumns: 120, rows: ['five_hour-counting'] })
  expect(last.limits).toEqual([{ kind: 'five_hour', percentUsed: 20, resetsAt: 'a' }])
})

test("the cut skill text is counted written on the chat's first request and read once the cache reaches past it", async ($, on) => {
  const writes: { path: string; text: string }[] = []
  engine(on, { ...PLAN, plan: ['trim'], trial: [], deliver: { trim: DELIVER.trim }, files: FILES, trim_tool_tokens: 1000,
    chars_per_token: 2.97 }, () => ({ ...USAGE, rateLimits: [{ kind: 'five_hour', percentUsed: 20, resetsAt: 'a' }] }))
  levers(on, writes)
  requests(on, [ // the first request finds the tool definitions cached from an earlier chat, not its first message
    { input_tokens: 0, cache_creation_input_tokens: 3000, cache_read_input_tokens: 5000, output_tokens: 100 },
    { input_tokens: 0, cache_creation_input_tokens: 500, cache_read_input_tokens: 9000, output_tokens: 100 }])
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const listing = `- long: ${'x'.repeat(149 + 2970)}`
  await $.prompt.attachment({ type: 'skill_listing', text: listing } as any) // cuts 2970 characters: 1000 tokens
  await step($, 0)
  await step($, 1)
  const ui = await $.ui.mount({ ...ROOMY, surface: 'terminal' })
  // first: tools read 30, skill text written 1000; second: both read, 60. Used 3550 + 1170: 1090 / 5810 saved
  expect((await $.command.run(RUN)).text?.split('\n')[0]).toBe('C: Carpool   Saved 18.8% on this chat')
  await ui.unmount()
})

test('after a compaction the cut text is sent once more, then read: never counted written on every request', async ($, on) => {
  const writes: { path: string; text: string }[] = []
  engine(on, { ...PLAN, plan: ['trim'], trial: [], deliver: { trim: DELIVER.trim }, files: FILES, trim_tool_tokens: 1000,
    chars_per_token: 2.97 }, () => ({ ...USAGE, rateLimits: [{ kind: 'five_hour', percentUsed: 20, resetsAt: 'a' }] }))
  levers(on, writes)
  requests(on, [ // a long chat, then a compaction: the cache holds far less than before
    { input_tokens: 0, cache_creation_input_tokens: 3000, cache_read_input_tokens: 60000, output_tokens: 100 },
    { input_tokens: 0, cache_creation_input_tokens: 500, cache_read_input_tokens: 61500, output_tokens: 100 },
    { input_tokens: 0, cache_creation_input_tokens: 4000, cache_read_input_tokens: 5000, output_tokens: 100 },
    { input_tokens: 0, cache_creation_input_tokens: 500, cache_read_input_tokens: 7000, output_tokens: 100 }])
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await $.prompt.attachment({ type: 'skill_listing', text: `- long: ${'x'.repeat(149 + 2970)}` } as any) // 1000 tokens
  for (const i of [0, 1, 2, 3]) await step($, i)
  const ui = await $.ui.mount({ ...ROOMY, surface: 'terminal' })
  // tools read on all four (120); the skill text written on the first and after the compaction (2000), read on the
  // other two (60). Used 8000 + 4005 + 1600 = 13605: 2180 / 15785 saved
  expect((await $.command.run(RUN)).text?.split('\n')[0]).toBe('C: Carpool   Saved 13.8% on this chat')
  await ui.unmount()
})

test('a count that starts mid-chat finds the cut text cached: read, not written', async ($, on) => {
  const writes: { path: string; text: string }[] = []
  engine(on, { ...PLAN, plan: ['trim'], trial: [], deliver: { trim: DELIVER.trim }, files: FILES, trim_tool_tokens: 1000,
    chars_per_token: 2.97 }, () => ({ ...USAGE, rateLimits: [{ kind: 'five_hour', percentUsed: 20, resetsAt: 'a' }] }), 7)
  levers(on, writes)
  requests(on, [
    { input_tokens: 0, cache_creation_input_tokens: 500, cache_read_input_tokens: 60000, output_tokens: 100 },
    { input_tokens: 0, cache_creation_input_tokens: 500, cache_read_input_tokens: 60500, output_tokens: 100 }])
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await $.prompt.attachment({ type: 'skill_listing', text: `- long: ${'x'.repeat(149 + 2970)}` } as any) // 1000 tokens
  await step($, 0)
  await step($, 1)
  const ui = await $.ui.mount({ ...ROOMY, surface: 'terminal' })
  // tools and skill text read on both: 4 x 1000 x 0.03 = 120. Used 1000 + 3615 + 800 = 5415: 120 / 5535 saved
  expect((await $.command.run(RUN)).text?.split('\n')[0]).toBe('C: Carpool   Saved 2.2% on this chat')
  await ui.unmount()
})

test('a count that would save all the chat or more is wrong: the band shows the replay instead', () => {
  const m = { a: 100, cr: 0, o: 0, cw: 500, cr2: 0, wu: 100, su: 500, n: 3 }
  expect(counted(m, 'control', true)).toBeNull()
  expect(counted({ ...m, cw: 50 }, 'control', true)?.share).toBe(0.5)
  expect(counted({ ...m, cw: 95 }, 'control', true)).toBeNull() // 95%, but its range passes 100%
})

test('startup-text cuts the start-up text of connectors and skills the history never used, and counts it', async ($, on) => {
  const text = { servers: ['used'], skills: ['kit:keep'], skill_chars: 60 }
  engine(on, { ...SAVES, plan: ['startup-text'], deliver: { text }, files: FILES })
  levers(on, [])
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const attach = async (type: string, t: string) => (await $.prompt.attachment({ type, text: t } as any)).text
  const deferred = ['Bash', 'mcp__used__a', 'mcp__big_srv__x: one', 'mcp__big_srv__y'].join('\n')
  expect(await attach('deferred_tools_delta', deferred)).toBe(
    ['Bash', 'mcp__used__a', 'mcp__big_srv__* (2 tools; ToolSearch "+big_srv" lists them)'].join('\n'))
  const notes = `# MCP Server Instructions\n\n## used\nkeep\n\n## big srv\n${'y'.repeat(900)}\n\n## no-tools\nstays\n`
  const cut = await attach('mcp_instructions_delta', notes)
  expect(cut).toContain('keep')
  expect(cut).toContain('stays')
  expect(cut).not.toContain('yyyy')
  expect(cut).toContain('never used: big srv.')
  const listing = `- kit:keep: ${'k'.repeat(100)}\n- kit:pdf: ${'p'.repeat(100)}`
  expect(await attach('skill_listing', listing)).toBe(`- kit:keep: ${'k'.repeat(100)}\n- kit:pdf: ${'p'.repeat(59)}…`)
})

test('the text Claude Code sends again (after a compaction) counts once: the prompt holds it once', async ($, on) => {
  const writes: { path: string; text: string }[] = []
  engine(on, { ...SAVES, arm: 'control', plan: ['startup-text'], deliver: {}, files: FILES,
    text_used: { servers: ['used'], skills: [] } }, () => ({ ...USAGE, rateLimits: [] }))
  levers(on, writes)
  requests(on, [{ input_tokens: 0, cache_creation_input_tokens: 500, cache_read_input_tokens: 60000, output_tokens: 100 }])
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const deferred = Array.from({ length: 40 }, (_, i) => `mcp__big__tool${i}`).join('\n') + '\nmcp__used__a'
  const notes = `## used\nkeep\n\n## big\n${'y'.repeat(2970)}\n`
  for (const _ of [1, 2, 3]) { // sent at the start, then again after two compactions
    await $.prompt.attachment({ type: 'deferred_tools_delta', text: deferred } as any)
    await $.prompt.attachment({ type: 'mcp_instructions_delta', text: notes } as any)
  }
  await step($, 0)
  const last = JSON.parse(writes.filter(x => x.path.endsWith('band-trace.json')).at(-1)!.text)
  const once = (deferredSizes(deferred, ['used']).get('big')! + instructionSizes(notes, '## used\nkeep\n').get('big')!) / 2.97
  expect(Math.abs(last.cut.text.deferred + last.cut.text.instructions - once)).toBeLessThan(1.5)
})

test('the size startup-text cuts, by server', () => {
  const long = `mcp__a__${'y'.repeat(60)}` // 68 characters and its line break
  expect([...deferredSizes(`mcp__a__x\n${long}\nmcp__b__z`, ['b'])])
    .toEqual([['a', 10 + 69 - ('mcp__a__* (2 tools; ToolSearch "+a" lists them)'.length + 1)], ['b', 0]])
  expect([...instructionSizes('## a\nxx\n\n## b\nyy\n', '## b\nyy\n')]).toEqual([['a', 9], ['b', 0]])
})

test('in the control arm startup-text changes nothing', async ($, on) => {
  engine(on, { ...SAVES, arm: 'control', plan: ['startup-text'], deliver: {}, files: FILES,
    text_used: { servers: [], skills: [] } })
  levers(on, [])
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const deferred = 'mcp__big__x\nmcp__big__y'
  expect((await $.prompt.attachment({ type: 'deferred_tools_delta', text: deferred } as any)).text).toBe(deferred)
})

test('clear-cold keeps every message and the latest tool results; older long ones become a stub', () => {
  const big = 'x'.repeat(2000)
  const msgs = [
    { role: 'user' as const, text: 'go', toolUses: [], handle: 'h0' },
    ...[1, 2, 3, 4, 5].flatMap(i => [
      { role: 'assistant' as const, text: '', toolUses: [{ tool_use_id: `t${i}`, tool: 'Bash', input: { command: 'cat f' } }], handle: `a${i}` },
      { role: 'user' as const, text: '', toolUses: [], toolResults: [{ tool_use_id: `t${i}`, text: i === 2 ? 'short' : big, isError: false }], handle: `u${i}` },
    ]),
  ]
  const out = clearOld(msgs, CLEAR_KEEP)
  expect(out.messages.length).toBe(msgs.length)
  expect(out.cleared).toBe(1) // t1 cleared; t2 is short; t3 to t5 are the latest three
  expect(out.messages[2]!.handle).toBeUndefined()
  expect(out.messages[2]!.toolResults?.[0]!.text).toMatch(/cleared by Carpool/)
  expect(out.messages[4]).toBe(msgs[4]) // left whole: the engine's own message, handle and all
  expect(out.messages.slice(6).every((m, i) => m === msgs[6 + i])).toBe(true)
})

test('a cut skill description drops its opening use-when phrase, so what is kept says what the skill is for', async () => {
  const pdf = '- pdf: Use this skill whenever the user wants to do anything with PDF files. This includes reading them.'
  expect(cutSkills(pdf, 30)).toBe('- pdf: Do anything with PDF files. T…')
  expect(cutSkills('- loop: Run a prompt or slash command on a recurring interval, e.g. every 5 minutes.', 30))
    .toBe('- loop: Run a prompt or slash command…') // no such phrase: cut as before
  expect(cutSkills('- x: Use when asked.', 30)).toBe('- x: Use when asked.') // short enough: left whole
})

test('startup-text gives a left-out server its notes the first time a chat reaches for it, once a thread', async ($, on) => {
  engine(on, { ...SAVES, plan: ['startup-text'], deliver: { text: { servers: ['used'], skills: [], skill_chars: 60 } },
    files: FILES })
  levers(on, [])
  on('tool.call', () => ({ result: { ok: true }, text: 'ok' }) as any)
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await $.prompt.attachment({ type: 'deferred_tools_delta', text: 'mcp__used__a\nmcp__big_srv__x' } as any)
  await $.prompt.attachment({ type: 'mcp_instructions_delta', text: '## used\nkeep\n\n## big srv\nAlways cite the ID.\n' } as any)
  const call = (input: Record<string, unknown>) => $.tool.call(input as any) as Promise<{ context?: readonly string[] }>
  expect((await call({ tool: 'mcp__used__a' })).context ?? []).toEqual([]) // a used server kept its notes
  const first = await call({ tool: 'ToolSearch', query: 'select:mcp__big_srv__x' })
  expect(first.context?.join('')).toContain('## big srv\nAlways cite the ID.')
  expect((await call({ tool: 'mcp__big_srv__x' })).context ?? []).toEqual([]) // given once
  expect((await call({ tool: 'mcp__big_srv__x', agentId: 'a1' })).context?.join('')).toContain('Always cite the ID.')
})

test('which left-out servers a call reaches', () => {
  const s = ['big_srv', 'Claude_Docs']
  expect(reached('mcp__big_srv__x', '', s)).toEqual(['big_srv'])
  expect(reached('ToolSearch', '+claude_docs read', s)).toEqual(['Claude_Docs'])
  expect(reached('ToolSearch', 'select:Read,Edit', s)).toEqual([])
  expect(reached('Bash', '', s)).toEqual([])
})

test('a session whose cache state is not known yet (after a reload) waits too: it never forces a rewrite', async ($, on) => {
  const writes: { path: string; text: string }[] = []
  let cache: { isWarm: boolean } | undefined // no reading yet
  engine(on, { ...PLAN, plan: ['trim'], trial: [], deliver: { trim: DELIVER.trim }, files: FILES, missing: ['trim'] },
    () => ({ ...USAGE, ...(cache ? { promptCache: cache } : {}) }), 3)
  levers(on, writes)
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const submit = () => $.prompt.submit({ text: 'go', origin: { kind: 'composer' } } as any)
  await submit()
  expect(writes.filter(w => w.path === FILES.delivered)).toEqual([]) // not known cold: nothing breaks the cache
  cache = { isWarm: false }
  await submit()
  expect(JSON.parse(writes.find(w => w.path === FILES.delivered)?.text ?? 'null')).toEqual(
    { levers: ['trim'], from_start: false, at: 7 })
})

test('a paired benchmark takes its arm from the checkout at session start, before the first request', async ($, on) => {
  const writes: { path: string; text: string }[] = []
  const seen: string[] = []
  engine(on, { ...PLAN, plan: ['trim'], trial: [], deliver: { trim: DELIVER.trim }, files: FILES })
  levers(on, writes, seen)
  let arm = 'policy startup-text clear-cold\n'
  on('fs.read', (_: unknown, e: { path: string }) => ({ value: e.path.endsWith(`/${BENCH_ARM}`) ? arm : '' }))
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  expect(runs.some(r => r.init?.env?.CARPOOL_BENCH === 'startup-text+clear-cold')).toBe(true)
  arm = 'policy\n'
  runs.length = 0
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const bench = runs.filter(r => r.init?.env?.CARPOOL_BENCH === '1')
  expect(bench.length).toBeGreaterThan(0)
  expect(bench[0]!.init?.env).toMatchObject({ CARPOOL_ARM: 'policy', CARPOOL_BENCH: '1' })
  expect(bench[0]!.init?.env?.CARPOOL_BENCH_USED).toMatch(/\/bench\/claude-code\/used\.json$/)
  expect(await $.tool.offer({ tool: 'Workflow', provider: ENGINE, for: 'list' })).toMatchObject({ isOffered: false })
  await $.prompt.submit({ text: 'Fix the bug in p07.', origin: { kind: 'composer' } } as any)
  expect(seen).toEqual(['Fix the bug in p07.'])
})

test('a checkout naming the control arm gets no lever, and an ordinary one is not a benchmark', async ($, on) => {
  engine(on, { ...PLAN, plan: ['trim'], trial: [], deliver: { trim: DELIVER.trim }, files: FILES })
  levers(on, [])
  let arm = 'control'
  on('fs.read', (_: unknown, e: { path: string }) => ({ value: e.path.endsWith(`/${BENCH_ARM}`) ? arm : '' }))
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  expect(runs.filter(r => r.init?.env?.CARPOOL_ARM === 'control').length).toBeGreaterThan(0)
  arm = 'anything else'
  runs.length = 0
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  expect(runs.some(r => r.init?.env?.CARPOOL_BENCH === '1')).toBe(false)
})

test('a benchmark arm file saying plan keeps only the arm: the levers and usage profile are the chat\'s own plan\'s', async ($, on) => {
  const writes: { path: string; text: string }[] = []
  engine(on, { ...PLAN, plan: ['trim'], trial: [], deliver: { trim: DELIVER.trim }, files: FILES })
  levers(on, writes)
  let arm = 'policy plan\n'
  on('fs.read', (_: unknown, e: { path: string }) => ({ value: e.path.endsWith(`/${BENCH_ARM}`) ? arm : '' }))
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const forced = runs.filter(r => r.init?.env?.CARPOOL_ARM === 'policy')
  expect(forced.length).toBeGreaterThan(0)
  expect(forced[0]!.init?.env).toEqual({ CARPOOL_ARM: 'policy' })
  expect(await $.tool.offer({ tool: 'Workflow', provider: ENGINE, for: 'list' })).toMatchObject({ isOffered: false })
  arm = 'control plan'
  runs.length = 0
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  expect(runs.filter(r => r.init?.env?.CARPOOL_ARM === 'control')[0]!.init?.env).toEqual({ CARPOOL_ARM: 'control' })
})

/** A chat on the 5-minute cache, idle after one request that wrote `wrote` tokens: the engine beneath keep-warm. */
function warm(on: any, deliver: object, opts: { ttl?: '5m' | '1h'; wrote?: number; read?: number; copies?: string } = {}) {
  const clock = mock.clock(on, { now: 1_000_000 })
  runs.length = 0
  const forks: string[] = []
  const lines: string[] = []
  const p = { ...PLAN, plan: ['keep-warm'], trial: [], deliver, files: FILES }
  let expires = 0
  const state = { status: 'idle' }
  on('session.start', (_: unknown, e: { cwd: string }) => ({ cwd: e.cwd }))
  on('session.turns', () => ({ value: 1 }))
  on('command.register', () => ({ value: { command: 'carpool-band' } }))
  on('session.id', () => ({ value: 'abc' }))
  on('session.cwd', () => ({ value: '/work/alpha' }))
  on('session.info', () => ({ value: { transcriptPath: '/t', state: { status: state.status } } }))
  on('fs.exists', () => ({ value: true }))
  on('fs.read', (_: unknown, e: { path: string }) => ({ value: e.path.endsWith('keep-warm-log.jsonl') ? lines.join('\n')
    : e.path.endsWith('band-copies.json') ? opts.copies ?? '' : '' }))
  on('fs.write', (_: unknown, e: { path: string; text: string }) => {
    if (e.path.endsWith('keep-warm-log.jsonl')) lines.splice(0, lines.length, ...e.text.trim().split('\n'))
    return { value: undefined }
  })
  on('process.run', (_: unknown, e: { argv?: string[] }) => {
    runs.push(e)
    return { value: { exitCode: 0, stderr: '', stdout: e.argv?.[0] === 'bash' ? ''
      : (e.argv ?? []).some(a => a.includes('auto()')) ? '0\n' : JSON.stringify(p) } }
  })
  on('session.usage', () => ({ value: { ...USAGE,
    promptCache: { isWarm: expires > clock.now(), ttl: opts.ttl ?? '5m', expiresAt: expires } } }))
  on('model.fork', (_: unknown, e: { prompt: string }) => {
    forks.push(e.prompt)
    return { value: { isAnswered: true, text: 'ok', model: 'm', usage: { input_tokens: 40, output_tokens: 3,
      cache_read_input_tokens: opts.read ?? 70000, cache_creation_input_tokens: 40 } } }
  })
  on('turn.step', async function* () {
    expires = clock.now() + (opts.ttl === '1h' ? 3_600_000 : 300_000)
    const wrote = opts.wrote ?? 200000
    return { turnId: 't', index: 0, answer: '', toolUses: [], stopReason: 'end_turn', usage: { model: 'm',
      input_tokens: 2, cache_creation_input_tokens: wrote, cache_read_input_tokens: 0, output_tokens: 50,
      ephemeral_5m_input_tokens: opts.ttl === '1h' ? 0 : wrote, ephemeral_1h_input_tokens: opts.ttl === '1h' ? wrote : 0 } }
  })
  on('turn.complete', () => ({ text: '' }))
  on('prompt.submit', (_: unknown, e: { text: string }) => ({ text: e.text }))
  return { clock, forks, lines, state }
}

async function turn($: any) {
  await step($, 0)
  await $.turn.complete({ turnId: 't', reason: 'answer', answer: '', durationMs: 1, isAborted: false })
}

/** A main-thread tool call that runs until `done()`, as a long test run does. */
function longCall(on: any) {
  let done = () => {}
  on('tool.call', () => new Promise(res => { done = () => res({ result: { ok: true }, text: 'ok' }) }) as any)
  return (input: object) => {
    const p = ($: any) => $.tool.call(input as any)
    return { start: p, end: () => done() }
  }
}

test('keep-warm makes no refresh while the chat is idle: a chat left open pays nothing for it', async ($, on) => {
  const w = warm(on, { keep_warm: { max: 12, lead_s: 30 } })
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await turn($)
  for (let i = 0; i < 14; i++) await w.clock.advance(270_000)
  expect(w.forks).toEqual([])
  expect(warmNext({ ttl: '5m', isWarm: true, tool: false, count: 0, max: 12 })).toBe('no tool call running')
})

test('keep-warm bridges a long tool call of the main thread, and a short one costs nothing', async ($, on) => {
  const w = warm(on, { keep_warm: { max: 12, lead_s: 30 } })
  const call = longCall(on)
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await step($, 0) // the request that asked for the tool: its cache expires in 5 minutes
  w.state.status = 'busy'
  const short = call({ tool: 'Bash', command: 'true' })
  const s1 = short.start($)
  await w.clock.advance(60_000)
  short.end()
  await s1
  await w.clock.advance(600_000)
  expect(w.forks).toEqual([]) // it ended within a minute: no refresh, and none after it
  await step($, 0)
  const tests = call({ tool: 'Bash', command: 'npm test' })
  const t1 = tests.start($)
  await w.clock.advance(271_000)
  expect(w.forks).toEqual([WARM_PROMPT]) // a test run of 12 minutes: a refresh at 4.5 minutes, and at 9
  await w.clock.advance(270_000)
  expect(w.forks.length).toBe(2)
  await w.clock.advance(180_000)
  tests.end()
  await t1
  await w.clock.advance(600_000)
  expect(w.forks.length).toBe(2) // the call ended: the next request reads the cache itself
  expect(JSON.parse(w.lines[0] ?? '{}')).toMatchObject({ n: 1, read: 70000, write: 40, in: 40, out: 3 })
  const sub = call({ tool: 'Read', file_path: '/a', agentId: 'helper' })
  const s2 = sub.start($)
  await w.clock.advance(600_000)
  expect(w.forks.length).toBe(2) // a helper's own tool calls do not keep the main thread's cache
  sub.end()
  await s2
})

test('keep-warm stops at its limit in one tool call, and the next call starts the count over', async ($, on) => {
  const w = warm(on, { keep_warm: { max: 3, lead_s: 30 } })
  const call = longCall(on)
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await step($, 0)
  const build = call({ tool: 'Bash', command: 'make' })
  const b = build.start($)
  for (let i = 0; i < 8; i++) await w.clock.advance(270_000)
  expect(w.forks.length).toBe(3)
  expect(JSON.parse(w.lines[w.lines.length - 1] ?? '{}')).toMatchObject({ stop: 'call past its refreshes', n: 3 })
  build.end()
  await b
  await step($, 0)
  const again = call({ tool: 'Bash', command: 'make' })
  const a = again.start($)
  await w.clock.advance(271_000)
  expect(w.forks.length).toBe(4)
  again.end()
  await a
})

test('keep-warm does nothing on the 1-hour cache, nor without the plan, and stops when a refresh reads nothing', async ($, on) => {
  const w = warm(on, { keep_warm: { max: 12, lead_s: 30 } }, { ttl: '1h' })
  const call = longCall(on)
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await step($, 0)
  const c = call({ tool: 'Bash', command: 'make' })
  const p = c.start($)
  await w.clock.advance(3_700_000)
  expect(w.forks).toEqual([])
  c.end()
  await p
  expect(warmNext({ ttl: '5m', isWarm: true, tool: true, count: 0, max: 12 })).toBe('')
  expect(warmNext({ ttl: '5m', isWarm: false, tool: true, count: 0, max: 12 })).toBe('cache already expired')
})

test('a refresh that reads nothing from the cache is the last: a fork cannot keep this cache', async ($, on) => {
  const w = warm(on, { keep_warm: { max: 12, lead_s: 30 } }, { read: 0 })
  const call = longCall(on)
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await step($, 0)
  const c = call({ tool: 'Bash', command: 'make' })
  const p = c.start($)
  for (let i = 0; i < 5; i++) await w.clock.advance(270_000)
  expect(w.forks.length).toBe(1)
  c.end()
  await p
})

test('without keep-warm in the plan, the chat makes no refresh', async ($, on) => {
  const w = warm(on, {})
  const call = longCall(on)
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await step($, 0)
  const c = call({ tool: 'Bash', command: 'make' })
  const p = c.start($)
  for (let i = 0; i < 5; i++) await w.clock.advance(270_000)
  expect(w.forks).toEqual([])
  c.end()
  await p
})

const near = (x: number, y: number) => Math.abs(x - y) < 1e-9

test('a 1-hour cache write counts at its measured plan weight: the text taken out of it is worth more', () => {
  // 1000 of 10,000 tokens taken out, all written: on the 5-minute cache the share is 1000/10000
  const m = { a: 10000, cr: 0, o: 0, cw: 1000, cr2: 0, wu: 12500, su: 1250, n: 3 }
  expect(near(counted(m, 'control', true)!.share, 0.1)).toBe(true)
  // the same chat on the 1-hour cache: every write weighs W1H, so the share is the same on the plan
  const h = { ...m, a: 0, a1: 10000, cw: 0, cw1: 1000 }
  expect(near(counted(h, 'control', true)!.share, 0.1)).toBe(true)
  // a chat that writes for an hour but whose cut text went on 5-minute writes: the hour-long writes weigh more
  const mix = { ...m, a: 0, a1: 10000 }
  expect(near(counted(mix, 'control', true)!.share, 1000 / (W1H[0] * 10000))).toBe(true)
  // the range runs over W1H's low and high as well
  const r = counted(mix, 'control', true)!.range
  expect(r[0]).toBeLessThan(1000 / (W1H[2] * 10000))
  expect(r[1]).toBeGreaterThan(1000 / (W1H[1] * 10000))
})

test('the 5-minute cache lever counts what it saved on writes, and a lapse or a keep-warm refresh against it', () => {
  // policy arm: 100k written on the 5-minute cache, which the hour-long one would have written too
  const base = { a: 100000, cr: 0, o: 0, cw: 0, cr2: 0, wu: 125000, su: 0, n: 2, wW5: 100000, wR: 0, oW1: 100000, oR: 0 }
  const saved = W1H[0] * 100000 - 100000
  expect(near(counted(base, 'policy', true)!.share, saved / (100000 + saved))).toBe(true)
  // at list price: 2x against 1.25x input
  expect(near(counted(base, 'policy', false)!.share, 75000 / 200000)).toBe(true)
  // a pause past 5 minutes: the 5-minute cache wrote 100k again, the hour-long one read it
  const lapse = { ...base, a: 200000, wW5: 200000, oR: 100000 }
  const cost = W1H[0] * 100000 + 0.03 * 100000 - 200000
  expect(cost).toBeLessThan(0)
  const k = counted(lapse, 'policy', true)!
  expect(near(k.share, cost / (200000 + cost))).toBe(true)
  expect(k.range[0]).toBeLessThan(k.share) // a cost keeps its range below zero
  // keep-warm's refresh is paid out of the lever: 70k read, 40 written
  const warmed = { ...base, kw: [40, 40, 70000, 3] as [number, number, number, number] }
  const used = 100000 + 80 + 0.03 * 70000 + 12
  expect(near(counted(warmed, 'policy', true)!.share, (saved - (used - 100000)) / (used + saved - (used - 100000)))).toBe(true)
})

test("a cache read is priced at its own model's list price, in units of that model's input price", () => {
  // platform.claude.com pricing: Sonnet 5.6 $0.10 on $2, Opus 5.5 $0.20 on $4, Fable 5.2 $0.20 on $8, Haiku 5.5
  // $0.01 on $0.10, Opus 5 $0.50 on $5; the ids Claude Code reports, a cloud prefix and a context suffix included
  for (const [m, r] of [['claude-sonnet-5-6', 0.05], ['claude-sonnet-5-5', 0.05], ['claude-opus-5-6', 0.05],
    ['us.anthropic.claude-opus-5-5', 0.05], ['claude-opus-5-5[1m]', 0.05], ['claude-fable-5-2', 0.025],
    ['claude-mythos-5-1', 0.025], ['claude-fable-5', 0.1], ['claude-opus-5', 0.1], ['claude-sonnet-5', 0.1],
    ['claude-haiku-5-5', 0.1], ['claude-opus-4-8', 0.1], [undefined, 0.1]] as [string | undefined, number][]) {
    expect(readRatio(m)).toBe(r)
  }
  const t = { input_tokens: 10, cache_creation_input_tokens: 400, ephemeral_1h_input_tokens: 100, cache_read_input_tokens: 100000, output_tokens: 20 }
  expect(near(listUnits({ ...t, model: 'claude-sonnet-5-6' }), 10 + 1.25 * 300 + 2 * 100 + 5000 + 100)).toBe(true)
  expect(near(listUnits({ ...t, model: 'claude-opus-4-8' }), 10 + 1.25 * 300 + 2 * 100 + 10000 + 100)).toBe(true)
  // the 5-minute lever's reads and keep-warm's refreshes take the chat's model's price too
  const base = { a: 100000, cr: 0, o: 0, cw: 0, cr2: 0, wu: 125000, su: 0, n: 2, wW5: 100000, wR: 0, oW1: 100000, oR: 0 }
  const warmed = { ...base, kw: [0, 0, 70000, 0] as [number, number, number, number] }
  expect(near(counted({ ...warmed, rr: 0.05 }, 'policy', false)!.share, (75000 - 3500) / (125000 + 3500 + 75000 - 3500))).toBe(true)
  expect(near(counted(warmed, 'policy', false)!.share, (75000 - 7000) / (125000 + 7000 + 75000 - 7000))).toBe(true)
})

test('the band counts a 5-minute cache that lapsed, and keep-warm refreshes, on the chat it shows', async ($, on) => {
  const w = warm(on, { keep_warm: { max: 12, lead_s: 30 } })
  let last: any
  on('state.set', (_: unknown, e: any, next: any) => {
    if (e.key === 'usage') last = e.value
    return next(e)
  })
  const call = longCall(on)
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await step($, 0)
  await w.clock.advance(600_000) // ten minutes idle: the 5-minute cache is gone, the hour-long one would hold
  await step($, 0)
  const m = last?.value?.meas ?? last?.meas
  expect([m.wW5, m.wR, m.oW1, m.oR]).toEqual([400000, 0, 200000, 200000])
  w.state.status = 'busy'
  const tests = call({ tool: 'Bash', command: 'npm test' })
  const t1 = tests.start($)
  await w.clock.advance(271_000)
  expect(w.forks.length).toBe(1)
  tests.end()
  await t1
  const k = last?.value?.meas ?? last?.meas
  expect(k.kw).toEqual([40, 40, 70000, 3])
})

test('builds compare by date, then by their number that day', () => {
  expect(newerBuild('2026-12-23.2', '2026-12-23.1')).toBe(true)
  expect(newerBuild('2026-12-23.10', '2026-12-23.9')).toBe(true)
  expect(newerBuild('2026-12-22.12', '2026-12-23.1')).toBe(false)
  expect(newerBuild(BUILD, BUILD)).toBe(false)
})

/** The band's words with the copies file holding `copies`, as another copy of the band in a chat would write it. */
async function withCopies($: any, on: any, copies: object[]): Promise<boolean> {
  engine(on, { ...SAVES, files: { delivered: '/c/d.json', app: '/c/app.json' } }) // its clock reads 7
  on('fs.read', (_: unknown, e: { path: string }) => ({ value: e.path.endsWith('band-copies.json') ? JSON.stringify({ copies }) : '' }))
  on('fs.write', () => ({ value: undefined }))
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...ROOMY, surface: 'terminal' })
  const w = await words(ui)
  await ui.unmount()
  return w.length > 0
}

test('a chat with two copies of the band shows one: an older copy draws nothing while a newer one runs', async ($, on) => {
  expect(await withCopies($, on, [{ s: 'abc', b: '2999-01-01.1', l: 'zzzz', at: 0, f: 0 }])).toBe(false)
})

test('a newer copy that stopped, or one in another chat, leaves this copy drawing', async ($, on) => {
  expect(await withCopies($, on, [{ s: 'abc', b: '2999-01-01.1', l: 'zzzz', at: 7 - 600_000, f: 0 },
    { s: 'other', b: '2999-01-01.1', l: 'yyyy', at: 7, f: 0 }, { s: 'abc', b: '2000-01-01.1', l: 'xxxx', at: 7, f: 0 }])).toBe(true)
})

test('of two copies of one build in a chat, the first loaded draws', async ($, on) => {
  expect(await withCopies($, on, [{ s: 'abc', b: BUILD, l: 'zzzz', at: 0, f: 1 }])).toBe(false)
})

test('an open chat reloads its plugins once a newer build of the band is installed, once, after the turn', async ($, on) => {
  const w = warm(on, {}, { copies: JSON.stringify({ copies: [], newest: '2999-01-01.1' }) })
  const ran: string[] = []
  on('command.run', (_: unknown, e: { command: string }) => { ran.push(e.command); return { text: '' } })
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true }) // no screen draws it
  w.state.status = 'busy'
  await turn($)
  await w.clock.advance(3000)
  expect(ran).toEqual([]) // never while the chat is working
  w.state.status = 'idle'
  await turn($)
  await w.clock.advance(3000)
  expect(ran).toEqual(['reload-plugins'])
  await turn($)
  await w.clock.advance(3000)
  expect(ran).toEqual(['reload-plugins']) // once for that build: a reload that cannot load it does not repeat
})

test('a chat that runs the newest build makes no reload', async ($, on) => {
  const w = warm(on, {}, { copies: JSON.stringify({ copies: [], newest: '2000-01-01.1' }) })
  const ran: string[] = []
  on('command.run', (_: unknown, e: { command: string }) => { ran.push(e.command); return { text: '' } })
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...ROOMY, surface: 'terminal' })
  await ui.unmount()
  await turn($)
  await w.clock.advance(3000)
  expect(ran).toEqual([])
})

test('over a remote connection, where Claude Code offers no /reload-plugins, the band does not try it', async ($, on) => {
  const w = warm(on, {}, { copies: JSON.stringify({ copies: [], newest: '2999-01-01.1' }) })
  const ran: string[] = []
  on('command.list', () => ({ value: [{ name: 'compact', description: '', source: 'builtin' }] }))
  on('command.run', (_: unknown, e: { command: string }) => { ran.push(e.command); return { text: '' } })
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await turn($)
  await w.clock.advance(3000)
  expect(ran).toEqual([])
})

/** Lets a hook's background work (started with void) run to its end. */
const settle = async () => { for (let i = 0; i < 100; i++) await Promise.resolve() }
const follows = () => runs.filter(r => r.argv?.[0] === 'bash' && r.argv[1]?.endsWith('/scripts/follow.sh')).length

test("Carpool's own copy (marked .carpool-follow) looks for a newer commit of its branch when a chat starts", async ($, on) => {
  engine(on, { ...SAVES, files: { delivered: '/c/d.json', app: '/c/app.json' } })
  on('fs.read', () => ({ value: '' }))
  on('fs.write', () => ({ value: undefined }))
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await settle()
  expect(follows()).toBe(1)
})

test('a checkout someone works in, with no mark, is never fetched or moved', async ($, on) => {
  engine(on, { ...SAVES, files: { delivered: '/c/d.json', app: '/c/app.json' } }, undefined, 0, p => !p.endsWith('.carpool-follow'))
  on('fs.read', () => ({ value: '' }))
  on('fs.write', () => ({ value: undefined }))
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await settle()
  expect(follows()).toBe(0)
})

test('after turns it looks again at most every 30 minutes, never on every turn', async ($, on) => {
  const w = warm(on, {}, { copies: JSON.stringify({ copies: [], newest: '2000-01-01.1' }) })
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await settle()
  expect(follows()).toBe(1)
  await turn($)
  await w.clock.advance(3000)
  expect(follows()).toBe(1)
  await w.clock.advance(FOLLOW_MS)
  await turn($)
  await w.clock.advance(3000)
  expect(follows()).toBe(2)
})
