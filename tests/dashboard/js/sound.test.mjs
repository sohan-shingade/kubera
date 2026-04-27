import test from 'node:test';
import assert from 'node:assert/strict';
import { shouldFire, RATE_LIMIT_MS, loadMutedState, saveMutedState, isMutedDefault } from
  '../../../orchestrator/static/js/sound.js';

test('isMutedDefault returns true (sound off by default)', () => {
  assert.equal(isMutedDefault(), true);
});

test('shouldFire allows the first call for a key', () => {
  const state = {};
  assert.equal(shouldFire(state, 'k', 0), true);
});

test('shouldFire blocks within RATE_LIMIT_MS window', () => {
  const state = {};
  shouldFire(state, 'k', 0);
  assert.equal(shouldFire(state, 'k', RATE_LIMIT_MS - 1), false);
});

test('shouldFire allows after RATE_LIMIT_MS elapsed', () => {
  const state = {};
  shouldFire(state, 'k', 0);
  assert.equal(shouldFire(state, 'k', RATE_LIMIT_MS), true);
});

test('shouldFire is per-key (different keys do not interfere)', () => {
  const state = {};
  shouldFire(state, 'a', 0);
  assert.equal(shouldFire(state, 'b', 1), true);
});

test('loadMutedState returns true (muted) when no value stored', () => {
  assert.equal(loadMutedState(() => null), true);
});

test('loadMutedState reads "0" as unmuted, "1" as muted', () => {
  assert.equal(loadMutedState(() => '0'), false);
  assert.equal(loadMutedState(() => '1'), true);
});

test('saveMutedState writes "1" or "0"', () => {
  const writes = [];
  saveMutedState((k, v) => writes.push([k, v]), true);
  saveMutedState((k, v) => writes.push([k, v]), false);
  assert.equal(writes[0][1], '1');
  assert.equal(writes[1][1], '0');
});
