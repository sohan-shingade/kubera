import test from 'node:test';
import assert from 'node:assert/strict';
import { HistoryRing } from '../../../orchestrator/static/js/history-ring.js';

test('push + back walks newest → oldest', () => {
  const r = new HistoryRing();
  r.push('approve str_a');
  r.push('kill sess_b');
  r.push('halt');
  assert.equal(r.back(), 'halt');
  assert.equal(r.back(), 'kill sess_b');
  assert.equal(r.back(), 'approve str_a');
  assert.equal(r.back(), 'approve str_a'); // clamps at oldest
});

test('forward returns toward newest, then empty past newest', () => {
  const r = new HistoryRing();
  r.push('a'); r.push('b'); r.push('c');
  r.back(); r.back(); r.back(); // at 'a'
  assert.equal(r.forward(), 'b');
  assert.equal(r.forward(), 'c');
  assert.equal(r.forward(), '');  // past newest = empty input
});

test('reset clears cursor without losing entries', () => {
  const r = new HistoryRing();
  r.push('a'); r.push('b');
  r.back();
  r.reset();
  assert.equal(r.back(), 'b');  // back to newest again
});

test('cap respects maxSize', () => {
  const r = new HistoryRing({ maxSize: 3 });
  r.push('1'); r.push('2'); r.push('3'); r.push('4');
  assert.equal(r.back(), '4');
  assert.equal(r.back(), '3');
  assert.equal(r.back(), '2');
  assert.equal(r.back(), '2'); // 1 was evicted
});

test('serialize/restore round-trip', () => {
  const r = new HistoryRing();
  r.push('a'); r.push('b');
  const dump = r.serialize();
  const r2 = HistoryRing.restore(dump);
  assert.equal(r2.back(), 'b');
  assert.equal(r2.back(), 'a');
});
