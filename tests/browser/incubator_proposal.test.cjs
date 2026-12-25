const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {runInThisContext} = require('node:vm');
const {resolve} = require('node:path');

globalThis.window = globalThis;
runInThisContext(readFileSync(resolve(__dirname, '../../static/js/core/namespace.js'), 'utf8'));
globalThis.asArray = value => Array.isArray(value) ? value : [];
globalThis.asObject = value => value && typeof value === 'object' && !Array.isArray(value) ? value : {};
globalThis.uid = () => 'id';
globalThis.$ = () => null;
runInThisContext(readFileSync(resolve(__dirname, '../../static/js/features/director/director.js'), 'utf8'));

test('the chosen proposal carries the author text, dates and mysteries into the book', () => {
  const option = {
    title: '潮信', book_rules: ['不要系统', '规则一'], production_spec: '作者写下的全部设定。',
    fixed_dates: [{date: '八月十八', event: '大潮'}], plot_threads: [{id: 't1', title: '谁撕的', source: 'author'}],
    world_entries: [{title: '私潮', content: '私自推算潮时，杖八十。', source: 'author'}, {title: '潮房', content: '屋里潮。'}],
  };
  const made = applyIncubatorProposal({}, option, {seed: '一句灵感', targetChapters: 30});
  assert.equal(made.production_spec, option.production_spec);
  assert.deepEqual(made.planning.fixed_dates, option.fixed_dates);
  assert.deepEqual(made.memory.plot_threads, option.plot_threads);
  assert.deepEqual(made.world_entries.map(item => item.source), ['author', '']);
  assert.equal(made.book_rules, '不要系统\n规则一');
});

test('a proposal saved before this version still brings the idea itself', () => {
  const made = applyIncubatorProposal({}, {title: '旧方案'}, {seed: '一句灵感'});
  assert.equal(made.production_spec, '一句灵感');
  assert.deepEqual([made.planning.fixed_dates, made.memory.plot_threads], [[], []]);
});
