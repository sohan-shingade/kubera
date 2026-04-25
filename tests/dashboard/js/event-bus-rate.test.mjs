import test from 'node:test';
import assert from 'node:assert/strict';
import { classifyMode, RateTracker } from
  '../../../orchestrator/static/js/event-bus.js';

test('classifyMode returns idle when last event > 30000ms ago', () => {
  assert.equal(classifyMode({ lastEventMsAgo: 30001, recentCount: 0 }), 'idle');
  assert.equal(classifyMode({ lastEventMsAgo: 99999, recentCount: 0 }), 'idle');
});

test('classifyMode returns hot when recentCount > 3 in 10s window', () => {
  assert.equal(classifyMode({ lastEventMsAgo: 100, recentCount: 4 }), 'hot');
  assert.equal(classifyMode({ lastEventMsAgo: 5000, recentCount: 10 }), 'hot');
});

test('classifyMode returns active in between', () => {
  assert.equal(classifyMode({ lastEventMsAgo: 1000, recentCount: 1 }), 'active');
  assert.equal(classifyMode({ lastEventMsAgo: 25000, recentCount: 2 }), 'active');
});

test('RateTracker prunes events older than the window', () => {
  const t = new RateTracker({ windowMs: 10000, now: () => 0 });
  t.record({ now: () => 0 });
  t.record({ now: () => 5000 });
  t.record({ now: () => 9999 });
  assert.equal(t.recentCount({ now: () => 9999 }), 3);
  assert.equal(t.recentCount({ now: () => 10001 }), 2); // oldest dropped
  assert.equal(t.recentCount({ now: () => 20001 }), 0);
});

test('RateTracker.lastEventMsAgo returns Infinity when empty', () => {
  const t = new RateTracker({ windowMs: 10000, now: () => 0 });
  assert.equal(t.lastEventMsAgo({ now: () => 1000 }), Infinity);
  t.record({ now: () => 500 });
  assert.equal(t.lastEventMsAgo({ now: () => 1000 }), 500);
});
