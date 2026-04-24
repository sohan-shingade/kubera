import test from 'node:test';
import assert from 'node:assert/strict';
import { parseSSEMessage, nextBackoffMs, classifyTone } from
  '../../../orchestrator/static/js/event-bus.js';

test('parseSSEMessage returns null for empty or comment-only blocks', () => {
  assert.equal(parseSSEMessage(''), null);
  assert.equal(parseSSEMessage(': heartbeat'), null);
});

test('parseSSEMessage extracts event type and JSON payload', () => {
  const raw = 'event: signal.submitted\ndata: {"type":"signal.submitted","payload":{"target":"sig_1"}}';
  const msg = parseSSEMessage(raw);
  assert.equal(msg.type, 'signal.submitted');
  assert.deepEqual(msg.payload.payload, { target: 'sig_1' });
});

test('nextBackoffMs follows the documented schedule then caps at 10s', () => {
  const steps = [0,1,2,3,4,5].map(nextBackoffMs);
  assert.deepEqual(steps, [1000, 2000, 4000, 8000, 10000, 10000]);
});

test('classifyTone maps promotions/approvals to phosphor, rejects/kills to loss', () => {
  assert.equal(classifyTone({ type: 'human.signoff' }), 'phosphor');
  assert.equal(classifyTone({ type: 'signal.reviewed', payload:{ verdict:'approved' } }), 'phosphor');
  assert.equal(classifyTone({ type: 'signal.reviewed', payload:{ verdict:'rejected' } }), 'loss');
  assert.equal(classifyTone({ type: 'session.killed' }), 'loss');
  assert.equal(classifyTone({ type: 'signal.submitted' }), 'amber');
});
