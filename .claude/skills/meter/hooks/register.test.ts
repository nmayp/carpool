import { expect, test } from 'claude-code/testing'

test('each request leaves one line: its tokens by cache lifetime and the meter after it', async ($, on) => {
  const writes: { path: string; text: string }[] = []
  let file = ''
  on('fs.read', () => ({ value: file }))
  on('fs.write', (_: unknown, e: { path: string; text: string }) => { writes.push(e); file = e.text; return { value: undefined } })
  on('clock.now', () => ({ value: 5 }))
  on('session.usage', () => ({ value: { context: { percent: 1 }, rateLimits: [{ kind: 'five_hour', percentUsed: 21 }, { kind: 'seven_day', percentUsed: 74 }] } }))
  on('turn.step', async function* (_: unknown, e: { index: number }) {
    return { turnId: 't', index: e.index, answer: '', toolUses: [], stopReason: 'end_turn',
      usage: { model: 'm', input_tokens: 2, output_tokens: 9, cache_read_input_tokens: 100, cache_creation_input_tokens: 50,
        ephemeral_5m_input_tokens: 50, ephemeral_1h_input_tokens: 0 } }
  })
  for (const i of [0, 1]) {
    const s = $.turn.step({ turnId: 't', index: i, model: 'm', messageCount: 1 })
    for await (const _ of s) { /* chunks */ }
  }
  const lines = file.trim().split('\n').map(l => JSON.parse(l))
  expect(writes.every(w => w.path === '/tmp/meter-log.jsonl')).toBe(true)
  expect(lines.length).toBe(2)
  expect(lines[1]).toEqual({ at: 5, t0: 5, agent: null, model: 'm', in: 2, w: 50, w5: 50, w1h: 0, r: 100, o: 9,
    lim: [['five_hour', 21], ['seven_day', 74]] })
})
