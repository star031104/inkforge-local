const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {runInThisContext} = require('node:vm');
const {resolve} = require('node:path');

globalThis.window = globalThis;
runInThisContext(readFileSync(resolve(__dirname, '../../static/js/features/planning/own-plan.js'), 'utf8'));
const {sceneOf, scenesOf, mark, notice} = inkforgeOwnPlan;

const LINES = [
  '六月初三清早，驿站门口——想要领马；受阻于驿丞不给；选择：陆七押下号牌；结果：马牵出来了；代价：号牌留在驿丞手里',
  '六月初三傍晚，渡口——选择：陆七上船；结果：船离了岸；让读者弄明白：他不回来了',
];
const SCENES = [
  {when: '六月初三清早', place: '驿站门口', want: '领马', obstacle: '驿丞不给', choice: '陆七押下号牌', outcome: '马牵出来了', by: '', starts: '', cost: '号牌留在驿丞手里', size: '过场', tells: ''},
  {when: '六月初三傍晚', place: '渡口', want: '', obstacle: '', choice: '陆七上船', outcome: '船离了岸', by: '', starts: '陆七', cost: '', size: '重头戏', tells: '他不回来了'},
];

test('a line of the page is read back into its scene', () => {
  for (const [at, line] of LINES.entries()) assert.deepEqual(sceneOf(line, SCENES[at]), SCENES[at]);
  assert.equal(sceneOf('选择：他先看印；再看纸；结果：两样都对').choice, '他先看印；再看纸');
});

test('only the line the author changed is another scene, and it keeps its room', () => {
  const changed = LINES[1].replace('船离了岸', '船没有等他');
  const [first, second] = scenesOf([LINES[0], changed], LINES, SCENES);
  assert.equal(first, SCENES[0]);
  assert.deepEqual(second, {...SCENES[1], outcome: '船没有等他'});
  assert.deepEqual(scenesOf([LINES[1]], LINES, SCENES), [SCENES[1]]);
});

test('a line in his own words is what happens in the scene', () => {
  const [, own] = scenesOf([LINES[0], '柳三娘在渡口等着，把水囊还给他'], LINES, SCENES);
  assert.deepEqual([own.choice, own.outcome, own.size], ['柳三娘在渡口等着，把水囊还给他', '柳三娘在渡口等着，把水囊还给他', '重头戏']);
});

test('the plan is marked with what was written then and what he asked for', () => {
  const chapters = [{id: 'a', content: '正文'}, {id: 'b', content: '正文'}, {id: 'c', content: ''}, {id: 'd', content: ''}];
  assert.deepEqual(mark({}, chapters, 'c', {wish: ' 写他够得着的地方 '}).by_author, {after: 2, edited: false, wish: '写他够得着的地方'});
  assert.deepEqual(mark({by_author: {after: 2, wish: '慢一点'}}, chapters, 'd', {edited: true}).by_author, {after: 2, edited: true, wish: '慢一点'});
  assert.equal(mark({}, chapters, 'c', {wish: '严格执行本章计划，从一个具体可感的场景起笔'}).by_author.wish, '');
});

test('the page says what becomes of his plan', () => {
  assert.match(notice({by_author: {after: 2, edited: true}}, ''), /你改过.*不重排/);
  assert.match(notice({by_author: {after: 2, wish: '慢一点'}}, ''), /你自己排的.*带着你的要求/);
  for (const plan of [{}, {by_author: {wish: '慢一点'}}]) assert.equal(notice(plan, ''), '');
  assert.equal(notice({by_author: {after: 2, edited: true}}, '正文'), '');
});

test('a plan he has made or kept after a change of the route is not out of date', () => {
  const chapters = [{id: 'a', content: '正文'}, {id: 'b', content: '', plan_stale: {after_chapter: 1}}, {id: 'c', content: '', plan_stale: {after_chapter: 1}}];
  mark({}, chapters, 'b', {wish: '写他够得着的地方'});
  assert.ok(!('plan_stale' in chapters[1]) && chapters[2].plan_stale);
});
