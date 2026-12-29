const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {runInThisContext} = require('node:vm');
const {resolve} = require('node:path');

const stub = () => ({addEventListener() {}});
globalThis.$ = stub;
globalThis.$$ = () => [];
globalThis.asArray = value => Array.isArray(value) ? value : [];
globalThis.project = null;
globalThis.Inkforge = {events: {on() {}}, register(name, api) { this[name] = api; return api; }};
runInThisContext(readFileSync(resolve(__dirname, '../../static/js/features/home/home.js'), 'utf8'));

test('short names stay on one brush line, long names break into two', () => {
  assert.deepEqual(homeTitleLines('渡口灯'), ['渡口灯']);
  assert.deepEqual(homeTitleLines('夜航船上的人'), ['夜航船', '上的人']);
  assert.deepEqual(homeTitleLines('潮信：北岸来客'), ['潮信', '北岸来客']);
  assert.deepEqual(homeTitleLines('  '), ['未命名故事']);
});

test('the last sentence is where the author left off', () => {
  assert.equal(lastSentence('第一段。\n\n她没有说话。\n'), '她没有说话。');
  const long = `${'很长的一句话'.repeat(12)}。他走了。`;
  assert.equal(lastSentence(long), '他走了。');
  assert.equal(lastSentence(''), '');
  assert.ok(lastSentence('没有标点'.repeat(40)).length <= 66);
});

test('resuming goes to the last chapter with prose, not the last chapter', () => {
  const target = {chapters: [{id: 'a', content: '一'}, {id: 'b', content: '二'}, {id: 'c', content: ' \n'}]};
  assert.equal(lastWrittenChapter(target).id, 'b');
  assert.equal(lastWrittenChapter({chapters: []}), null);
});
