const {test} = require('node:test');
const assert = require('node:assert/strict');
const {readFileSync} = require('node:fs');
const {runInThisContext} = require('node:vm');
const {resolve} = require('node:path');

const source = name => readFileSync(resolve(__dirname, '../../static/js/features/settings', name), 'utf8');
globalThis.window = globalThis;
runInThisContext(source('effort.js'));
const {LEVELS, levelOf} = inkforgeEffort;

test('every level sets the same switches, and each of them stands in the settings', () => {
  const form = source('model-settings.js');
  const [first] = LEVELS;
  for (const level of LEVELS) {
    assert.deepEqual(Object.keys(level.set), Object.keys(first.set));
    assert.match(level.about, /美元/);
  }
  for (const key of Object.keys(first.set)) assert.ok(form.includes(`id="${key}"`), key);
});

test('the level shown is the one whose switches all stand as they are, or none', () => {
  for (const level of LEVELS) assert.equal(levelOf(key => level.set[key]), level);
  const odd = {...LEVELS[1].set, qStandoffs: !LEVELS[1].set.qStandoffs};
  assert.equal(levelOf(key => odd[key]), undefined);
});
