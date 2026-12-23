// Meter test only (results/plan-meter): every request's tokens by cache lifetime, and the plan meter after it
import type { EngineInterface, Register } from 'claude-code'

const FILE = '/tmp/meter-log.jsonl'

async function log($: EngineInterface, line: Record<string, unknown>): Promise<void> {
  const s = await $.session.usage()
  const old = String(await $.fs.read(FILE).catch(() => ''))
  const lim = s.rateLimits.map(l => [l.kind, l.percentUsed])
  await $.fs.write(FILE, old + JSON.stringify({ at: await $.clock.now(), ...line, lim }) + '\n')
}

export const register: Register = on => {
  on('turn.step', async function* ($, e, next) {
    const t0 = await $.clock.now()
    const r = yield* next(e)
    const u = r.usage
    await log($, { t0, agent: e.agentId ?? null, model: u?.model ?? null, in: u?.input_tokens ?? 0,
      w: u?.cache_creation_input_tokens ?? 0, w5: u?.ephemeral_5m_input_tokens ?? null,
      w1h: u?.ephemeral_1h_input_tokens ?? null, r: u?.cache_read_input_tokens ?? 0, o: u?.output_tokens ?? 0 }).catch(() => undefined)
    return r
  })
  on('session.measure', async ($, e, next) => {
    await log($, { ev: 'measure' }).catch(() => undefined)
    return next(e)
  })
}
