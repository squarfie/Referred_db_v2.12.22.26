const {test} = require('node:test');
const assert = require('node:assert/strict');
const vm = require('node:vm');
const fs = require('node:fs');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../static/assets/js/stable-back-buttons.js'), 'utf8');

function setup(href, native = true, text = 'Back to Batch') {
  const attrs = {href};
  if (native) attrs['data-native-navigation'] = '';
  const anchor = {nodeType: 1, tagName: 'A', textContent: text,
    matches: () => true, closest() {return this;}, classList: {contains: () => false},
    hasAttribute: key => Object.hasOwn(attrs, key), getAttribute: key => attrs[key] ?? null,
    setAttribute: (key, value) => {attrs[key] = value;}, removeAttribute: key => {delete attrs[key];}};
  const events = {};
  let backs = 0;
  const replacements = [];
  const location = {origin: 'http://localhost', href: 'http://localhost/receiving/laboratory-worklist/17/?area=processing',
    pathname: '/receiving/laboratory-worklist/17/', replace: value => replacements.push(value)};
  const window = {location, history: {state: null, length: 9, back: () => {backs++;}, replaceState() {}}};
  const document = {readyState: 'complete', referrer: 'http://localhost/receiving/laboratory-worklist/17/biobank/',
    querySelectorAll: () => [anchor], addEventListener: (name, handler) => {events[name] = handler;}};
  vm.runInNewContext(source, {window, document, URL});
  const event = {target: anchor, button: 0, defaultPrevented: false,
    preventDefault() {this.defaultPrevented = true;}, stopPropagation() {}, stopImmediatePropagation() {}};
  events.click(event);
  return {attrs, event, backs, replacements};
}
test('both explicit batch links bypass save/redirect browser history', () => {
  for (let i = 0; i < 2; i++) {
    const href = '/receiving/laboratory-worklist/batches/6/?area=biobank';
    const result = setup(href);
    assert.equal(result.attrs.href, href);
    assert.equal(result.event.defaultPrevented, false);
    assert.equal(result.backs, 0);
    assert.deepEqual(result.replacements, []);
  }
});
test('filtered worklist follows its URL and retains query filters', () => {
  const href = '/receiving/laboratory-receiving/?tab=action&stage=lyophilization&q=VSM';
  const result = setup(href, true, 'Back to filtered worklist');
  assert.equal(result.attrs.href, href);
  assert.equal(result.event.defaultPrevented, false);
  assert.equal(result.backs, 0);
});
test('legacy history buttons keep their existing behavior', () => {
  const result = setup('/receiving/laboratory-receiving/', false);
  assert.equal(result.event.defaultPrevented, true);
  assert.equal(result.backs, 1);
});
