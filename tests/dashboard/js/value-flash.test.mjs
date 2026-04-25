import test from 'node:test';
import assert from 'node:assert/strict';
import { detectDirection } from '../../../orchestrator/static/js/value-flash.js';

test('detectDirection up/down/null', () => {
  assert.equal(detectDirection('100', '110'), 'up');
  assert.equal(detectDirection('100', '90'), 'down');
  assert.equal(detectDirection('100', '100'), null);
  assert.equal(detectDirection('abc', '110'), null);
  // Non-numeric strings (dollar signs, commas) correctly return null — not comparable
  assert.equal(detectDirection('$1,000', '$1,100'), null);
});
