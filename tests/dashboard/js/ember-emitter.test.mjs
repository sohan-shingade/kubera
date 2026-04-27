import test from 'node:test';
import assert from 'node:assert/strict';
import { computeEmissionRate, blendEmberColor } from
  '../../../orchestrator/static/js/ember-canvas.js';

test('idle rate is low (~0.5/sec) when no recent events', () => {
  const r = computeEmissionRate({ recentCount: 0, mode: 'idle' });
  assert.ok(r >= 0.3 && r <= 0.7, `expected ~0.5, got ${r}`);
});

test('hot rate scales with recent count and stays >= 10', () => {
  const r = computeEmissionRate({ recentCount: 10, mode: 'hot' });
  assert.ok(r >= 10, `expected ≥10/sec under hot, got ${r}`);
});

test('active rate is bounded between 1 and 8', () => {
  assert.equal(computeEmissionRate({ recentCount: 0, mode: 'active' }), 1);
  assert.equal(computeEmissionRate({ recentCount: 4, mode: 'active' }), 5);
  assert.equal(computeEmissionRate({ recentCount: 100, mode: 'active' }), 8);
});

test('blendEmberColor leans cyan when phosphor share > 0.5', () => {
  const c = blendEmberColor({ phosphorShare: 0.8, lossShare: 0.0 });
  assert.match(c, /95,255,215/);
});

test('blendEmberColor leans magenta when loss share > 0.5', () => {
  const c = blendEmberColor({ phosphorShare: 0.0, lossShare: 0.8 });
  assert.match(c, /255,95,135/);
});

test('blendEmberColor default returns cyan when no clear lean', () => {
  const c = blendEmberColor({ phosphorShare: 0.3, lossShare: 0.3 });
  assert.match(c, /95,255,215/);
});
