import test from 'node:test';
import assert from 'node:assert/strict';
import { nextSceneState, progressFraction } from
  '../../../orchestrator/static/js/story-mode.js';

const SCENES = [{ id: 'a' }, { id: 'b' }, { id: 'c' }];

test('initial state is paused at scene 0', () => {
  const s = { sceneIdx: 0, playing: false, scenes: SCENES };
  assert.equal(s.sceneIdx, 0);
  assert.equal(s.playing, false);
});

test('play sets playing=true', () => {
  const s = nextSceneState({ sceneIdx: 0, playing: false, scenes: SCENES }, 'play');
  assert.equal(s.playing, true);
});

test('pause sets playing=false', () => {
  const s = nextSceneState({ sceneIdx: 1, playing: true, scenes: SCENES }, 'pause');
  assert.equal(s.playing, false);
});

test('next advances scene index, clamps at last', () => {
  let s = { sceneIdx: 0, playing: false, scenes: SCENES };
  s = nextSceneState(s, 'next'); assert.equal(s.sceneIdx, 1);
  s = nextSceneState(s, 'next'); assert.equal(s.sceneIdx, 2);
  s = nextSceneState(s, 'next'); assert.equal(s.sceneIdx, 2); // clamped
});

test('prev decrements, clamps at 0', () => {
  let s = { sceneIdx: 2, playing: false, scenes: SCENES };
  s = nextSceneState(s, 'prev'); assert.equal(s.sceneIdx, 1);
  s = nextSceneState(s, 'prev'); assert.equal(s.sceneIdx, 0);
  s = nextSceneState(s, 'prev'); assert.equal(s.sceneIdx, 0); // clamped
});

test('reset goes to scene 0 and stops playback', () => {
  const s = nextSceneState({ sceneIdx: 2, playing: true, scenes: SCENES }, 'reset');
  assert.equal(s.sceneIdx, 0);
  assert.equal(s.playing, false);
});

test('tick advances when playing, no-op when paused', () => {
  let s = nextSceneState({ sceneIdx: 0, playing: true,  scenes: SCENES }, 'tick');
  assert.equal(s.sceneIdx, 1);
  s = nextSceneState({ sceneIdx: 0, playing: false, scenes: SCENES }, 'tick');
  assert.equal(s.sceneIdx, 0);
});

test('tick at last scene stops playback', () => {
  const s = nextSceneState({ sceneIdx: 2, playing: true, scenes: SCENES }, 'tick');
  assert.equal(s.sceneIdx, 2);
  assert.equal(s.playing, false);
});

test('progressFraction increases monotonically', () => {
  assert.equal(progressFraction(0, SCENES), 1 / 3);
  assert.equal(progressFraction(1, SCENES), 2 / 3);
  assert.equal(progressFraction(2, SCENES), 1.0);
});

test('progressFraction handles empty scenes safely', () => {
  assert.equal(progressFraction(0, []), 0);
});
