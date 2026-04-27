// Pure-logic history ring with up-arrow back / down-arrow forward semantics.

export class HistoryRing {
  constructor({ maxSize = 50 } = {}) {
    this.maxSize = maxSize;
    this._entries = [];
    this._cursor = -1;     // -1 = no recall in progress
  }
  push(s) {
    if (!s) return;
    this._entries.push(s);
    if (this._entries.length > this.maxSize) this._entries.shift();
    this._cursor = -1;
  }
  back() {
    if (this._entries.length === 0) return '';
    if (this._cursor === -1) this._cursor = this._entries.length - 1;
    else if (this._cursor > 0) this._cursor -= 1;
    return this._entries[this._cursor] ?? '';
  }
  forward() {
    if (this._cursor === -1) return '';
    if (this._cursor >= this._entries.length - 1) {
      this._cursor = -1;
      return '';
    }
    this._cursor += 1;
    return this._entries[this._cursor] ?? '';
  }
  reset() { this._cursor = -1; }
  serialize() { return JSON.stringify({ entries: this._entries, max: this.maxSize }); }
  static restore(dump) {
    try {
      const { entries, max } = JSON.parse(dump);
      const r = new HistoryRing({ maxSize: max });
      r._entries = entries || [];
      return r;
    } catch { return new HistoryRing(); }
  }
}
