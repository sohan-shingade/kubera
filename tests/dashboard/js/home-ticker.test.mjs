import test from 'node:test';
import assert from 'node:assert/strict';
import { renderTickerRow, prependRow, MAX_ROWS } from
  '../../../orchestrator/static/js/home-ticker.js';

test('MAX_ROWS is bounded', () => { assert.equal(MAX_ROWS, 20); });

test('renderTickerRow produces expected HTML shape', () => {
  const html = renderTickerRow({
    type: 'signal.reviewed',
    at: '2026-04-24T12:47:01.000Z',
    actor: 'qsd_so', target: 'sig_a8f',
    tone: 'phosphor',
  });
  assert.match(html, /data-tone="phosphor"/);
  assert.match(html, /qsd_so/);
  assert.match(html, /sig_a8f/);
  assert.match(html, /12:47:01/);
});

test('prependRow trims to MAX_ROWS', () => {
  const container = { children: Array.from({length: MAX_ROWS + 5}, () => ({ remove(){ this.removed = true; }})) };
  // simulate with a mutable array-backed container
  const html = '<div class="ticker-row"></div>';
  // The function returns the new child count <= MAX_ROWS.
  const count = prependRow(container, html);
  assert.ok(count <= MAX_ROWS);
});
