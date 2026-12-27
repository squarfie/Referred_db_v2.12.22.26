const test = require('node:test');
const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');

function panelPage({ failedSave = false, initialScope = 'ARSP_Group|EBC', initialName = 'Enterobacterales' } = {}) {
    const elements = {};
    function element(id, values = {}) {
        const listeners = {};
        elements[id] = Object.assign({
            value: '', options: [], selectedOptions: [], dataset: {},
            addEventListener: (name, callback) => { listeners[name] = callback; },
            querySelectorAll: () => [],
            dispatchEvent(event) { this.emit(event.type); },
            emit(name) {
                const event = { prevented: false, preventDefault() { this.prevented = true; } };
                listeners[name](event);
                return event;
            },
        }, values);
        return elements[id];
    }
    function option(text, value) {
        return { text, value, cloneNode() { return option(this.text, this.value); } };
    }
    function group(label, children = []) {
        return { label, children, cloneNode(deep) {
            return group(label, deep ? children.map(item => item.cloneNode()) : []);
        }, append(item) { this.children.push(item); } };
    }
    const groups = [
        group('ARSP workbook group', [option('EBC — Enterobacterales', 'ARSP_Group|EBC'),
              option('NON_EBC — Other non-enterobacterales', 'ARSP_Group|NON_EBC'),
              option('STA — Staphylococcus', 'ARSP_Group|STA')]),
        group('Family', [option('EBC', 'Family_Code|EBC')]),
    ];
    element('panel-scope', { value: initialScope, querySelectorAll: () => groups,
        replaceChildren(...items) { this.items = items; }, append(item) { this.items.push(item); } });
    element('panel-scope-form', { submissions: 0, requestSubmit() { this.submissions++; this.emit('submit'); } });
    element('scope-search');
    element('scope-search-status');
    element('open-panel');
    element('selected-tests', { options: [{ value: 'AMP_NM' }] });
    element('print-panel-form', {
        dataset: { unsaved: String(failedSave) },
        elements: { name: element('panel-name', { value: initialName, maxLength: 150 }), raw_enabled: { checked: true },
                    final_enabled: { checked: true }, active: { checked: true },
                    include_rules: element('include-rules', { selectedOptions: [{ value: 'ARSP_Group|EBC' }] }),
                    exclude_rules: { selectedOptions: [] } },
    });
    for (const id of ['available-tests', 'antibiotic-search', 'coverage-only', 'review-coverage',
                      'coverage-status', 'panel-count', 'add-tests', 'move-up', 'move-down', 'remove-tests']) element(id);
    const prompts = [];
    const context = {
        document: { getElementById: id => elements[id], querySelectorAll: () => [],
                    addEventListener: (_, callback) => callback() },
        window: { confirm: text => { prompts.push(text); return false; } },
        Option: function(text, value) { return option(text, value); },
        Event: class { constructor(type) { this.type = type; } },
    };
    vm.runInNewContext(fs.readFileSync(path.join(__dirname, '../static/assets/js/antibiotic-print-panels.js'), 'utf8'), context);
    return { elements, prompts };
}

test('reopening the current group protects an edited panel', () => {
    const { elements, prompts } = panelPage();
    elements['print-panel-form'].elements.name.value = 'Unsaved name';
    assert.equal(elements['panel-scope-form'].emit('submit').prevented, true);
    assert.equal(prompts.length, 1);
});

test('a failed save remains unsaved when opening another group', () => {
    const { elements, prompts } = panelPage({ failedSave: true });
    elements['panel-scope'].value = 'ARSP_Group|STA';
    assert.equal(elements['panel-scope-form'].emit('submit').prevented, true);
    assert.equal(elements['panel-scope'].value, 'ARSP_Group|EBC');
    assert.equal(prompts.length, 1);
});

test('a saved unchanged panel can open another group without a warning', () => {
    const { elements, prompts } = panelPage();
    elements['panel-scope'].value = 'ARSP_Group|STA';
    assert.equal(elements['panel-scope-form'].emit('submit').prevented, false);
    assert.equal(prompts.length, 0);
});

test('typing an unambiguous group name selects it without submitting', () => {
    const { elements } = panelPage({ initialScope: '' });
    elements['scope-search'].value = 'EBC — Enterobacterales';
    elements['scope-search'].emit('input');
    assert.equal(elements['panel-scope'].value, 'ARSP_Group|EBC');
    assert.equal(elements['open-panel'].disabled, false);
    assert.equal(elements['panel-scope-form'].submissions, 0);
});

test('a code shared by an ARSP group and a WHONET family requires an explicit choice', () => {
    const { elements } = panelPage({ initialScope: '' });
    elements['scope-search'].value = 'EBC';
    elements['scope-search'].emit('input');
    assert.equal(elements['panel-scope'].value, '');
    assert.equal(elements['open-panel'].disabled, true);
});

test('an unmatched group search cannot open the previously selected panel', () => {
    const { elements } = panelPage();
    elements['scope-search'].value = 'does not exist';
    elements['scope-search'].emit('input');
    assert.equal(elements['panel-scope'].value, '');
    assert.equal(elements['open-panel'].disabled, true);
});

test('a broad ambiguous search requires choosing a group', () => {
    const { elements } = panelPage({ initialScope: '' });
    elements['scope-search'].value = 'enterobacterales';
    elements['scope-search'].emit('input');
    assert.equal(elements['panel-scope'].value, '');
    assert.equal(elements['open-panel'].disabled, true);
});

test('changing organism inclusion protects unsaved membership on navigation', () => {
    const { elements, prompts } = panelPage();
    elements['print-panel-form'].elements.include_rules.selectedOptions.push({ value: 'Whonet_Org_Code|PAE' });
    assert.equal(elements['panel-scope-form'].emit('submit').prevented, true);
    assert.equal(prompts.length, 1);
});

test('changing organism exclusions protects unsaved membership on navigation', () => {
    const { elements, prompts } = panelPage();
    elements['print-panel-form'].elements.exclude_rules.selectedOptions.push({ value: 'Genus_Code|SAL' });
    assert.equal(elements['panel-scope-form'].emit('submit').prevented, true);
    assert.equal(prompts.length, 1);
});

test('automatic name follows successive Include panel selections', () => {
    const { elements } = panelPage();
    const form = elements['print-panel-form'];
    for (const [code, expected] of [['NON_EBC', 'Other non-enterobacterales'], ['STA', 'Staphylococcus'], ['EBC', 'Enterobacterales']]) {
        form.elements.include_rules.selectedOptions = [{ value: 'ARSP_Group|' + code }];
        form.elements.include_rules.emit('change');
        assert.equal(form.elements.name.value, expected);
    }
});

test('saved names remain editable and changing Include generates a fresh name', () => {
    const { elements } = panelPage({ initialName: 'My custom panel' });
    const form = elements['print-panel-form'];
    assert.equal(form.elements.name.value, 'My custom panel');
    form.elements.include_rules.selectedOptions = [{ value: 'ARSP_Group|STA' }];
    form.elements.include_rules.emit('change');
    assert.equal(form.elements.name.value, 'Staphylococcus');
    form.elements.name.value = 'Edited name';
    assert.equal(form.elements.name.value, 'Edited name');
    form.elements.include_rules.selectedOptions = [{ value: 'ARSP_Group|EBC' }];
    form.elements.include_rules.emit('change');
    assert.equal(form.elements.name.value, 'Enterobacterales');
});

test('multiple Include selections generate a combined name', () => {
    const { elements } = panelPage();
    const form = elements['print-panel-form'];
    form.elements.include_rules.selectedOptions = [{ value: 'ARSP_Group|EBC' }, { value: 'ARSP_Group|STA' }];
    form.elements.include_rules.emit('change');
    assert.equal(form.elements.name.value, 'Enterobacterales + Staphylococcus');
});
