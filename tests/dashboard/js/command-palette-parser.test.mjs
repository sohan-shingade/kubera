import test from 'node:test';
import assert from 'node:assert/strict';
import { parseInput, fuzzyScore, fuzzyRank, ACTIONS } from
  '../../../orchestrator/static/js/command-palette-parser.js';

test('ACTIONS includes the seven supported verbs', () => {
  for (const v of ['approve','kill','pause','resume','halt','resume-firm','force-tick']) {
    assert.ok(ACTIONS.includes(v), `missing ${v}`);
  }
});

test('parseInput empty returns blank shape', () => {
  assert.deepEqual(parseInput(''), { action: '', target: '', needsTarget: false, complete: false });
});

test('parseInput partial action is incomplete', () => {
  const p = parseInput('appro');
  assert.equal(p.action, 'appro');
  assert.equal(p.complete, false);
  assert.equal(p.needsTarget, false);
});

test('parseInput "approve " (trailing space) needs a target', () => {
  const p = parseInput('approve ');
  assert.equal(p.action, 'approve');
  assert.equal(p.needsTarget, true);
  assert.equal(p.target, '');
  assert.equal(p.complete, false);
});

test('parseInput "approve str_x19" is complete', () => {
  const p = parseInput('approve str_x19');
  assert.equal(p.action, 'approve');
  assert.equal(p.target, 'str_x19');
  assert.equal(p.complete, true);
});

test('parseInput "halt" is complete (no-target action)', () => {
  const p = parseInput('halt');
  assert.equal(p.action, 'halt');
  assert.equal(p.complete, true);
  assert.equal(p.needsTarget, false);
});

test('fuzzyScore: exact substring beats out-of-order', () => {
  const exact = fuzzyScore('str_x19', 'str_x');
  const partial = fuzzyScore('strategy_xyz_19', 'strx');
  assert.ok(exact > partial, `exact ${exact} should beat partial ${partial}`);
});

test('fuzzyScore: empty query returns 0', () => {
  assert.equal(fuzzyScore('anything', ''), 0);
});

test('fuzzyRank returns matches sorted desc by score', () => {
  const ranked = fuzzyRank(['str_x19','str_y20','funding_arb_sol'], 'str_y');
  assert.equal(ranked[0], 'str_y20');
});

test('fuzzyRank caps result list', () => {
  const big = Array.from({length: 100}, (_, i) => `str_${i}`);
  const r = fuzzyRank(big, 'str', 10);
  assert.equal(r.length, 10);
});
