const {test} = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../static/assets/js/laboratory-form-position.js'), 'utf8');

function page(storage, options = {}) {
  const events = {};
  const detail = {id: 'history', open: !!options.open, querySelector: () => ({textContent: 'History'})};
  const main = {querySelector: () => null, querySelectorAll: () => [detail], contains: () => true};
  const document = {readyState: 'complete', querySelector: () => main,
    addEventListener: (name, handler) => {events[name] = handler;}};
  const positions = [];
  const window = {location: {pathname: options.pathname || '/receiving/worksheet/'}, scrollX: 17, scrollY: 740,
    scrollTo: (x, y) => positions.push([x, y]), addEventListener: () => {}};
  vm.runInNewContext(source, {window, document, sessionStorage: storage, Date, JSON, Array,
    requestAnimationFrame: fn => fn()});
  return {submit: method => events.submit({target: {method}}), detail, positions};
}
function storage() {
  const data = new Map();
  return {getItem: key => data.get(key), setItem: (key, value) => data.set(key, value),
          removeItem: key => data.delete(key), data};
}
test('POST/save/redirect restores exact position and open sections once', () => {
  const saved = storage();
  page(saved, {open: true}).submit('post');
  const restored = page(saved);
  assert.deepEqual(restored.positions, [[17, 740]]);
  assert.equal(restored.detail.open, true);
  assert.equal(saved.data.size, 0);
  assert.deepEqual(page(saved).positions, []);
});
test('GET navigation does not store a save position', () => {
  const saved = storage();
  page(saved).submit('get');
  assert.equal(saved.data.size, 0);
});
test('another isolate never inherits the previous isolate scroll', () => {
  const saved = storage();
  page(saved).submit('post');
  assert.deepEqual(page(saved, {pathname: '/receiving/another-isolate/'}).positions, []);
});
test('unavailable browser storage does not break submission', () => {
  const denied = {getItem() {throw Error('denied');}, setItem() {throw Error('denied');}};
  assert.doesNotThrow(() => page(denied).submit('post'));
});
