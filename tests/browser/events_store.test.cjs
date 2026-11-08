const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {runInThisContext} = require('node:vm');
const {resolve} = require('node:path');

globalThis.window = globalThis;
runInThisContext(readFileSync(resolve(__dirname, '../../static/js/core/namespace.js'), 'utf8'));
runInThisContext(readFileSync(resolve(__dirname, '../../static/js/core/events.js'), 'utf8'));
// Classic globals the store reads through (declared by core/state.js in the page).
runInThisContext('var project = {id:"p1", chapters:[{id:"a"},{id:"b"}]}; var activeChapterId = "a";');
const calls = [];
globalThis.collect = () => calls.push('collect');
globalThis.renderChapters = () => calls.push('chapters');
globalThis.renderCurrent = () => { calls.push('current'); Inkforge.store.noteChapterShown(); };

test('listeners receive payloads; a failing listener does not stop others', () => {
  const seen = [];
  const original = console.error; console.error = () => {};
  Inkforge.events.on('x', () => { throw new Error('boom'); });
  const stop = Inkforge.events.on('x', payload => seen.push(payload.n));
  assert.equal(Inkforge.events.emit('x', {n: 1}), 1);
  stop();
  assert.equal(Inkforge.events.emit('x', {n: 2}), 0);
  console.error = original;
  assert.deepEqual(seen, [1]);
});

test('once fires a single time', () => {
  let count = 0;
  Inkforge.events.once('y', () => { count += 1; });
  Inkforge.events.emit('y'); Inkforge.events.emit('y');
  assert.equal(count, 1);
});

test('selectChapter collects, renders and emits chapter:selected once per change', () => {
  const selected = [];
  Inkforge.events.on('chapter:selected', payload => selected.push(payload.chapterId));
  assert.equal(Inkforge.store.selectChapter('missing'), false);
  assert.equal(Inkforge.store.selectChapter('b'), true);
  assert.equal(activeChapterId, 'b');
  assert.deepEqual(calls, ['collect', 'chapters', 'current']);
  Inkforge.store.noteChapterShown();
  assert.deepEqual(selected, ['b']);
  assert.equal(Inkforge.store.chapter().id, 'b');
});
