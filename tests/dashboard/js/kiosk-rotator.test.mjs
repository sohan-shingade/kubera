import test from 'node:test';
import assert from 'node:assert/strict';
import { nextSceneIndex, SCENE_INTERVAL_MS, isHighWeightEvent } from
  '../../../orchestrator/static/js/kiosk-rotator.js';

test('SCENE_INTERVAL_MS is 25 seconds per spec', () => {
  assert.equal(SCENE_INTERVAL_MS, 25000);
});

test('nextSceneIndex wraps around', () => {
  assert.equal(nextSceneIndex(0, 3), 1);
  assert.equal(nextSceneIndex(2, 3), 0);
});

test('isHighWeightEvent matches only the documented set', () => {
  assert.ok(isHighWeightEvent({ type: 'human.signoff' }));
  assert.ok(isHighWeightEvent({ type: 'session.killed' }));
  assert.ok(isHighWeightEvent({ type: 'firm.halt' }));
  assert.ok(isHighWeightEvent({ type: 'firm.resume' }));
  assert.ok(isHighWeightEvent({ type: 'transition.stage_changed', payload: { payload: { new_stage: 'live_real' } } }));
  assert.ok(!isHighWeightEvent({ type: 'signal.submitted' }));
  assert.ok(!isHighWeightEvent({ type: 'transition.stage_changed', payload: { payload: { new_stage: 'paper_trading' } } }));
});
