const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {runInThisContext} = require('node:vm');
const {resolve} = require('node:path');

globalThis.asArray = value => Array.isArray(value) ? value : [];
globalThis.Inkforge = {events: {on() {}, emit() {}}, register() {}};
runInThisContext(readFileSync(resolve(__dirname, '../../static/js/core/project.js'), 'utf8'));

function server(books) {
  const sent = [];
  globalThis.api = async (url, options = {}) => {
    const id = url.split('/')[3];
    if (options.method) sent.push([options.method, url, JSON.parse(options.body)]);
    if (options.method === 'POST') return {id: 'new', title: JSON.parse(options.body).title, updated_at: 't1', settings: {base_url: '', target_words: 1200}};
    if (options.method === 'PUT') return JSON.parse(options.body);
    return id ? books[id] : Object.keys(books).map(key => ({id: key}));
  };
  return sent;
}

test('a new book takes the model settings of the open book', async () => {
  const sent = server({});
  globalThis.project = {id: 'a', settings: {base_url: 'https://model.example/v1', api_key: 'k', model: 'm'}};
  const created = await createBook('新书');
  assert.equal(created.title, '新书');
  assert.deepEqual(created.settings, project.settings);
  assert.notEqual(created.settings, project.settings, 'the books do not share one object');
  assert.equal(sent[1][2]._expected_updated_at, 't1');
});

test('when the open book has no model, another book lends its settings', async () => {
  server({a: {settings: {base_url: ''}}, b: {settings: {base_url: ''}}, c: {settings: {base_url: 'https://model.example/v1'}}});
  globalThis.project = {id: 'a', settings: {base_url: ''}};
  assert.equal((await createBook('新书')).settings.base_url, 'https://model.example/v1');
});

test('without any model a new book is only created', async () => {
  const sent = server({});
  globalThis.project = null;
  await createBook('新书');
  assert.deepEqual(sent.map(call => call[0]), ['POST']);
});
