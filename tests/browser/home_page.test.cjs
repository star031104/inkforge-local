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

test('contents follow the volumes: written chapters, then the ones only planned', () => {
  const target = {
    chapters: [{id: 'a', title: '改过的名字', content: '一二三', route_id: 'r1'}, {id: 'z', title: '番外', content: ''}],
    planning: {volumes: [
      {title: '账上的人', chapters: [{id: 'r1', number: 1, title: '醒在渡口', goal: '活下来'}, {id: 'r2', number: 2, title: '两本账'}]},
      {title: '水落之前', chapter_start: 9, chapter_end: 16, chapters: []},
    ]},
  };
  const outline = bookOutline(target);
  assert.deepEqual(outline[0].rows.map(r => [r.id, r.title, r.chars]), [['a', '改过的名字', 3], ['z', '番外', 0]]);
  assert.equal(outline[0].title, '第一卷　账上的人');
  assert.equal(outline[1].planned, false);
  const listed = outline.flatMap(v => v.rows.map(r => r.id)).filter(Boolean);
  assert.deepEqual(listed.sort(), ['a', 'z'], 'every chapter is listed exactly once');
  assert.equal(bookOutline({chapters: [{id: 'a', content: ''}]})[0].title, '目录');
});

test('a book keeps its cover', () => {
  assert.equal(coverOf('book-1'), coverOf('book-1'));
  for (const id of ['', 'x', '3473d4b2-7a98']) assert.ok([1, 2, 3].includes(coverOf(id)));
});
