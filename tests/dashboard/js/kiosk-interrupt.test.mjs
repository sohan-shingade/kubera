import test from 'node:test';
import assert from 'node:assert/strict';
import { isHighWeightEvent, sceneForEvent, INTERRUPT_HOLD_MS } from
  '../../../orchestrator/static/js/kiosk-rotator.js';

test('INTERRUPT_HOLD_MS is 20 seconds per spec', () => {
  assert.equal(INTERRUPT_HOLD_MS, 20000);
});

test('sceneForEvent maps human.signoff to breaking-signoff', () => {
  assert.equal(sceneForEvent({ type: 'human.signoff' }), 'breaking-signoff');
});

test('sceneForEvent maps session.killed to breaking-kill', () => {
  assert.equal(sceneForEvent({ type: 'session.killed' }), 'breaking-kill');
});

test('sceneForEvent maps firm.halt and firm.resume to their breaking scenes', () => {
  assert.equal(sceneForEvent({ type: 'firm.halt' }), 'breaking-halt');
  assert.equal(sceneForEvent({ type: 'firm.resume' }), 'breaking-resume');
});

test('sceneForEvent maps live_real promotion to breaking-livereal', () => {
  assert.equal(sceneForEvent({
    type: 'transition.stage_changed',
    payload: { payload: { new_stage: 'live_real' } },
  }), 'breaking-livereal');
});

test('sceneForEvent returns null for low-weight events', () => {
  assert.equal(sceneForEvent({ type: 'signal.submitted' }), null);
  assert.ok(!isHighWeightEvent({ type: 'signal.submitted' }));
});
