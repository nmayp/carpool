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

function engine(on: any, plan: unknown, usage?: unknown, turns = 0) {
  on('session.start', (_: unknown, e: { cwd: string }) => ({ cwd: e.cwd }))
  on('session.turns', () => ({ value: turns }))
  on('clock.now', () => ({ value: 7 }))
  on('command.register', () => ({ value: { command: 'carpool-band' } }))
  on('session.id', () => ({ value: 'abc' }))
  on('session.cwd', () => ({ value: '/work/alpha' }))
  on('fs.exists', () => ({ value: true }))
  on('process.run', () => ({ value: { exitCode: 0, stdout: JSON.stringify(plan), stderr: '' } }))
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

test("on a subscription the band shows this session's share of each limit in plan-meter units, labelled", async ($, on) => {
  engine(on, PLAN_SAVES, growing(true))
  on('turn.complete', () => ({ text: '' }))
  requests(on, [TURN.usage])
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await step($, 0)
  await $.turn.complete(TURN)
  for (const surface of ['terminal', 'desktop'] as const) {
    const ui = await $.ui.mount({ ...BAND, surface })
    expect((await ui.find({ type: 'Text', text: /^SAVES/ }))?.text).toBe('SAVES 25% (LIKELY 10% TO 40%)')
    expect((await ui.find({ type: 'Text', text: /^TESTED/ }))?.text).toBe('TESTED ON YOUR LAST 5 CHATS, COUNTED THE WAY YOUR PLAN COUNTS')
    expect((await ui.find({ type: 'Text', text: /^THIS CHAT, 5-HOUR/ }))?.text).toBe('THIS CHAT, 5-HOUR LIMIT')
    // the 5-hour window moved 3 points over the session's 1000 plan units since its first look: 3 with Carpool
    const texts = (await ui.findAll({ type: 'Text', text: /^(WITH|SAVED)/ })).map(x => x.text)
    expect(texts).toEqual(['WITHOUT CARPOOL ▰▰▰▰▰▰▰▰▰▰▰▰ ≈4.0%', 'WITH CARPOOL ▰▰▰▰▰▰▰▰▰▱▱▱ ≈3.0%', 'SAVED ≈1.0% (LIKELY 0.33% TO 2.0%)',
      'WITHOUT CARPOOL ▰▰▰▰▰▰▰▰▰▰▰▰ ≈1.3%', 'WITH CARPOOL ▰▰▰▰▰▰▰▰▰▱▱▱ ≈1.0%', 'SAVED ≈0.33% (LIKELY 0.11% TO 0.67%)'])
    await ui.unmount()
  }
})

test('on a subscription before a limit moves the band shows no number for it, and never dollars', async ($, on) => {
  engine(on, SAVES, () => ({ startedAt: 0, context: { window: 200000, percent: 10 }, cost: { usd: 1.0 },
    rateLimits: [{ kind: 'five_hour', percentUsed: 20, resetsAt: 'a' }] }))
  on('turn.complete', () => ({ text: '' }))
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  await $.turn.complete(TURN)
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect(await ui.findAll({ type: 'Text', text: /^WITH(OUT)? / })).toEqual([])
  expect(await ui.find({ type: 'Text', text: /AFTER YOUR NEXT MESSAGE/ })).toBeDefined()
  // the account's own reading, every chat in it: what claude.ai's usage page shows
  expect((await ui.find({ type: 'Text', text: /USED$/ }))?.text).toBe('▰▰' + '▱'.repeat(10) + ' 20.0% USED')
  expect((await ui.find({ type: 'Text', text: /^TESTED/ }))?.text).toBe('TESTED ON YOUR LAST 5 CHATS, AT LIST PRICE')
  await ui.unmount()
})

test('with no usage limits the band shows dollars, and Hide takes it away', async ($, on) => {
  engine(on, { ...SAVES, arm: 'control' }, growing(false))
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await ui.find({ type: 'Text', text: /^WOULD/ }))?.text).toBe('WOULD SAVE 20% (LIKELY 10% TO 30%)')
  expect((await ui.findAll({ type: 'Text', text: /^WITH(OUT)? / })).map(x => x.text)).toEqual(
    ['WITHOUT CARPOOL ▰▰▰▰▰▰▰▰▰▰▰▰ $1.00', 'WITH CARPOOL ▰▰▰▰▰▰▰▰▰▰▱▱ $0.80'])
  await ui.press({ key: 'hide' })
  expect(await ui.find({ type: 'Text', text: /^WITH/ })).toBeUndefined()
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
  expect(short.text?.split('\n').slice(-2)).toEqual(['', '𝗲𝘃𝗲𝗿𝘆 𝗹𝗲𝘃𝗲𝗿 𝗮𝗻𝗱 𝘄𝗵𝘆: /𝗰𝗮𝗿𝗽𝗼𝗼𝗹:𝘀𝘁𝗮𝘁𝘂𝘀 --𝗹𝗲𝘃𝗲𝗿𝘀'])
  const r = await $.command.run({ ...RUN, args: '--levers' })
  expect(r.text).toBe([
    '𝗖 𝗔 𝗥 𝗣 𝗢 𝗢 𝗟',
    '𝘄𝗶𝘁𝗵𝗼𝘂𝘁   $𝟭𝟬.𝟬𝟬',
    '𝘄𝗶𝘁𝗵      $𝟵.𝟬𝟬   𝘀𝗮𝘃𝗲𝘀 𝟭𝟬% (𝗹𝗶𝗸𝗲𝗹𝘆 𝟰.𝟬% 𝘁𝗼 𝟭𝟱%)',
    '',
    '𝗻𝗼𝘁 𝗮𝗽𝗽𝗹𝗶𝗲𝗱 𝗵𝗲𝗿𝗲, 𝘀𝗼 𝗻𝗼𝘁 𝘀𝗮𝘃𝗲𝗱:',
    '· 𝗰𝗹𝗲𝗮𝗿 𝗼𝗹𝗱 𝘁𝗼𝗼𝗹 𝗿𝗲𝘀𝘂𝗹𝘁𝘀 𝗼𝗻 𝗮 𝗰𝗼𝗹𝗱 𝗰𝗮𝗰𝗵𝗲: 𝟱.𝟬% (𝗹𝗶𝗸𝗲𝗹𝘆 𝟬.𝟬% 𝘁𝗼 𝟳.𝟬%), 𝗖𝗹𝗮𝘂𝗱𝗲 𝗖𝗼𝗱𝗲 𝗵𝗮𝘀 𝗻𝗼 𝘀𝗲𝘁𝘁𝗶𝗻𝗴 𝗳𝗼𝗿 𝗶𝘁',
    '',
    '𝗻𝗼𝘁 𝗺𝗲𝗮𝘀𝘂𝗿𝗲𝗱 𝗼𝗻 𝘆𝗼𝘂𝗿 𝗵𝗶𝘀𝘁𝗼𝗿𝘆:',
    '· 𝘀𝗮𝗺𝗲-𝗰𝗵𝗮𝘁 𝗾𝘂𝗲𝘂𝗲: 𝗻𝗼𝘁 𝗺𝗲𝗮𝘀𝘂𝗿𝗲𝗱, 𝗼𝗻𝗹𝘆 𝗳𝗼𝗿 𝗾𝘂𝗲𝘂𝗲𝗱 𝘁𝗮𝘀𝗸𝘀: 𝗰𝗮𝗿𝗽𝗼𝗼𝗹 𝗰𝗼𝗱𝗲 𝗧𝗔𝗦𝗞𝗦',
  ].join('\n'))
})

test('/carpool:status claims nothing for a session the plan did not reach', async ($, on) => {
  engine(on, { ...PLAN, plan: ['trim'], trial: [], missing: ['trim'], estimate: EST }, USAGE)
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const lines = (await $.command.run(RUN)).text?.split('\n') ?? []
  expect(lines[1]).toBe('𝘄𝗶𝘁𝗵𝗼𝘂𝘁   $𝟵.𝟬𝟬')
  expect(lines[2]).toBe('𝘄𝗶𝘁𝗵      $𝟵.𝟬𝟬   𝘀𝗮𝘃𝗲𝘀 𝟬%: 𝘁𝗵𝗲 𝗽𝗹𝗮𝗻 𝗱𝗶𝗱 𝗻𝗼𝘁 𝗿𝗲𝗮𝗰𝗵 𝘁𝗵𝗶𝘀 𝘀𝗲𝘀𝘀𝗶𝗼𝗻')
})

const FILES = { delivered: '/home/u/.carpool/mod-sessions/abc.json', app: '/home/u/.carpool/app-startup.json' }
const DELIVER = { trim: { tools: ['Workflow', 'ListAgents'], skill_chars: 150 }, defer: { keep: ['mcp__remote__get_environment'] } }
const ENGINE = { name: 'engine', plugin: 'engine', tier: 'core' } as const

const cached = (cache: { isWarm: boolean }) => () => ({ ...USAGE, promptCache: cache })

function levers(on: any, writes: { path: string; text: string }[]) {
  on('fs.write', (_: unknown, e: { path: string; text: string }) => { writes.push(e); return { value: undefined } })
  on('tool.offer', () => ({ isOffered: true }))
  on('tool.describe', (_: unknown, e: { description: string }) => ({ description: e.description }))
  on('prompt.attachment', (_: unknown, e: { text: string }) => ({ text: e.text }))
  on('prompt.submit', (_: unknown, e: { text: string }) => ({ text: e.text }))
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
  expect(await ui.find({ type: 'Text', text: /DID NOT REACH/ })).toBeUndefined()
  expect(await ui.find({ type: 'Text', text: /SAVE/ })).toBeDefined()
  await ui.unmount()
})

test('before a first request the band shows the replay and no cost row: it cannot tell a plan from dollars yet', async ($, on) => {
  engine(on, SAVES, { ...USAGE, cost: { usd: 0 } })
  await $.session.start({ cwd: '/work/alpha', surface: 'vscode', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'vscode' })
  expect((await ui.find({ type: 'Text', text: /^SAVES/ }))?.text).toBe('SAVES 20% (LIKELY 10% TO 30%)')
  expect(await ui.find({ type: 'Text', text: /COST|\$/ })).toBeUndefined()
  await ui.unmount()
})

test('in the apps the band sits on a black card, so its white capitals read on a light theme', async ($, on) => {
  engine(on, SAVES, USAGE)
  await $.session.start({ cwd: '/work/alpha', surface: 'desktop', isInteractive: true })
  const ui = await $.ui.mount({ ...BAND, surface: 'desktop' })
  expect((await ui.find({ type: 'Box' }))?.props).toMatchObject({ backgroundColor: '#000000', borderStyle: 'round', padding: 'md' })
  expect((await ui.find({ type: 'Text', text: /^WITH CARPOOL/ }))?.props.color).toBe('#3ddc84') // readable on black
  await ui.unmount()
  const term = await $.ui.mount({ ...BAND, surface: 'terminal' })
  expect((await term.find({ type: 'Box' }))?.props.backgroundColor).toBeUndefined()
  // the theme's text colour in the terminal (white on dark, dark on light), and rows that wrap in a narrow window
  expect((await term.find({ type: 'Text', text: /^SAVES/ }))?.props.color).toBe('text')
  expect(await term.find({ type: 'Text', text: 'C A R P O O L' })).toBeDefined() // plain capitals: every terminal sizes them alike
  expect((await term.findAll({ type: 'Box' })).some(b => b.props.flexWrap === 'wrap')).toBe(true)
  await term.unmount()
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
  expect(writes.map(w => [w.path, JSON.parse(w.text)])).toEqual( // only the always-load tool a hook can move counts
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
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  // used 5400 + 1050 plan units; without Carpool 1000 + 30 more: 1030 / 7480 saved
  // the size of the text taken out, to within 10%, and 2 points of Claude's own variation: 10.6% to 16.9%
  expect((await ui.find({ type: 'Text', text: /IN THIS CHAT/ }))?.text).toBe('SAVED 13.8% IN THIS CHAT (LIKELY 10.6% TO 16.9%)')
  expect((await ui.find({ type: 'Text', text: /^COUNTED/ }))?.text)
    .toBe("COUNTED ON THIS CHAT'S 2 REQUESTS TO CLAUDE, THE WAY YOUR PLAN COUNTS")
  expect((await ui.findAll({ type: 'Text', text: /^(WITH|SAVED \d+\.\d%? \()/ })).map(x => x.text)).toEqual(
    ['WITHOUT CARPOOL ▰▰▰▰▰▰▰▰▰▰▰▰ 100.0%', 'WITH CARPOOL ▰▰▰▰▰▰▰▰▰▰▱▱ 86.2%', 'SAVED 13.8% (LIKELY 10.6% TO 16.9%)'])
  await ui.unmount()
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
  const ui = await $.ui.mount({ ...BAND, surface: 'terminal' })
  // first: tools read 30, skill text written 1000; second: both read, 60. Used 3550 + 1170: 1090 / 5810 saved
  expect((await ui.find({ type: 'Text', text: /IN THIS CHAT/ }))?.text).toMatch(/^SAVED 18\.8% IN THIS CHAT/)
  await ui.unmount()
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

test('in the control arm startup-text changes nothing', async ($, on) => {
  engine(on, { ...SAVES, arm: 'control', plan: ['startup-text'], deliver: {}, files: FILES,
    text_used: { servers: [], skills: [] } })
  levers(on, [])
  await $.session.start({ cwd: '/work/alpha', surface: 'terminal', isInteractive: true })
  const deferred = 'mcp__big__x\nmcp__big__y'
  expect((await $.prompt.attachment({ type: 'deferred_tools_delta', text: deferred } as any)).text).toBe(deferred)
})
