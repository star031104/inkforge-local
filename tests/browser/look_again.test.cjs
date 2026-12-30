const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {runInThisContext} = require('node:vm');
const {resolve} = require('node:path');

globalThis.window = globalThis;
runInThisContext(readFileSync(resolve(__dirname, '../../static/js/features/review/look-again.js'), 'utf8'));
const {html, READ_BEFORE} = inkforgeLookAgain;

const LOOK = {
  chapters: [
    {number: 3, findings: [{key: 'k1', category: '标点未闭合', message: '少了<b>后引号', evidence: [{quote: '“照旧。'}]}]},
    {number: 5, findings: [{key: 'k2', category: READ_BEFORE, message: '这一句读者读过', evidence: [{quote: '现在'}], beside: [{chapter: 1, quote: '从前'}]}]},
  ],
  asked: [{question: '是不是年年如此？', chapters: [3, 7]}],
  prose: {book: {hands: 26, mind: 1, sentence: 15, long: 5}, lately: {hands: 9, mind: 8, sentence: 20, long: 12}, human: {hands: [2, 4], mind: [10, 14], sentence: [19, 25], long: [16, 31]}, models: '两本小说'},
};

test('what is wrong is ticked, what was only read before waits for the author', () => {
  const page = html(LOOK);
  assert.match(page, /value="k1" checked/);
  assert.match(page, /value="k2"  data-ui-only/);
  assert.match(page, /查出 2 处。这一步不花钱/);
  assert.match(page, /第 1 章写的是：“从前”/);
  assert.ok(page.includes('原文：“照旧。') && !page.includes('原文：现在'));
  assert.match(page, /第 3、7 章：是不是年年如此？/);
  assert.match(page, /<td>5%<\/td><td>12%<\/td><td>16–31%<\/td>/);
});

test('what stands in a book is shown and never run', () => {
  assert.ok(html(LOOK).includes('少了&lt;b&gt;后引号') && !html(LOOK).includes('少了<b>'));
});

test('a sound book has no button, and a report without it shows nothing', () => {
  const page = html({chapters: [], asked: [], prose: {}});
  assert.ok(page.includes('没有查出要改的地方') && !page.includes('lookToList'));
  assert.equal(html(undefined), '');
});
