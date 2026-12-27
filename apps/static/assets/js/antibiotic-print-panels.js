document.addEventListener('DOMContentLoaded', () => {
    const scope = document.getElementById('panel-scope');
    const scopeForm = document.getElementById('panel-scope-form');
    const scopeSearch = document.getElementById('scope-search');
    const openPanel = document.getElementById('open-panel');
    const scopeStatus = document.getElementById('scope-search-status');
    const editor = document.getElementById('print-panel-form');
    const selected = document.getElementById('selected-tests');
    const originalScope = scope.value;
    const groups = Array.from(scope.querySelectorAll('optgroup'), group => group.cloneNode(true));
    const scopeEntries = groups.flatMap(group => Array.from(group.children, option => ({
        value: option.value, text: option.text, source: group.label,
    })));
    const selectedRules = name => Array.from(editor?.elements[name]?.selectedOptions || [], option => option.value);
    if (editor) {
        const name = editor.elements.name;
        const includes = editor.elements.include_rules;
        const label = value => {
            const entry = scopeEntries.find(item => item.value === value);
            return entry ? entry.text.split(' — ').slice(1).join(' — ') || entry.text : value.split('|').pop();
        };
        const suggestedName = () => {
            const text = selectedRules('include_rules').map(label).join(' + ');
            const limit = name.maxLength > 0 ? name.maxLength : 150;
            return text.length > limit ? text.slice(0, limit - 1) + '…' : text;
        };
        includes.addEventListener('change', () => { name.value = suggestedName(); });
    }
    const fingerprint = () => editor ? JSON.stringify([
        editor.elements.name.value,
        ...['raw_enabled', 'final_enabled', 'active'].map(name => editor.elements[name].checked),
        editor.elements.pan_s_enabled?.checked || false,
        Array.from(selected.options, option => option.value),
        ...['include_rules', 'exclude_rules'].map(selectedRules),
    ]) : '';
    const originalValues = fingerprint();
    const allowNavigation = () => (editor?.dataset.unsaved !== 'true' && fingerprint() === originalValues) ||
        window.confirm('Discard unsaved panel changes?');

    function updateScopeStatus(message = 'Select a group to continue.') {
        const entry = scopeEntries.find(item => item.value === scope.value);
        openPanel.disabled = !entry;
        scopeStatus.textContent = entry ? `${entry.source}: ${entry.text}` : message;
    }
    scopeSearch.addEventListener('input', () => {
        const query = scopeSearch.value.trim().toLowerCase();
        const current = scope.value;
        scope.replaceChildren(new Option('Select organism group…', ''));
        const matches = [];
        groups.forEach(group => {
            const copy = group.cloneNode(false);
            Array.from(group.children).forEach(option => {
                const match = (option.text + ' ' + option.value + ' ' + group.label).toLowerCase().includes(query);
                if (match) {
                    matches.push(option);
                    copy.append(option.cloneNode(true));
                }
            });
            if (copy.children.length) scope.append(copy);
        });
        const exact = matches.filter(option => option.value.split('|')[1].toLowerCase() === query ||
                                               option.text.toLowerCase() === query);
        // A shared code can identify different populations (e.g. ARSP EBC vs
        // WHONET family EBC). Never choose one source silently.
        scope.value = !query ? current : exact.length === 1 ? exact[0].value :
                      matches.length === 1 ? matches[0].value : '';
        updateScopeStatus(matches.length ? `${matches.length} matches — select the intended group below.` : 'No matching groups or organisms.');
        if (scope.value) scope.dispatchEvent(new Event('change', { bubbles: true }));
    });
    scope.addEventListener('change', () => updateScopeStatus());
    scopeForm.addEventListener('submit', event => {
        if (!allowNavigation()) {
            event.preventDefault();
            scope.value = originalScope;
            updateScopeStatus();
        }
    });
    updateScopeStatus();
    document.querySelectorAll('.panel-delete-form').forEach(form => {
        form.addEventListener('submit', event => {
            if (!allowNavigation() || !window.confirm('Delete this print panel? Existing encoded results will be retained.')) event.preventDefault();
        });
    });
    document.querySelectorAll('#configured-panels-heading').forEach(heading => {
        heading.closest('section').querySelectorAll('a').forEach(link => {
            link.addEventListener('click', event => { if (!allowNavigation()) event.preventDefault(); });
        });
    });
    if (!editor) return;

    const previewButton = document.getElementById('preview-organisms');
    if (previewButton) {
        const preview = document.getElementById('organism-preview');
        const previewStatus = document.getElementById('organism-preview-status');
        let previewVersion = 0;
        let hasPreview = false;
        function invalidatePreview() {
            previewVersion++;
            preview.hidden = true;
            previewButton.disabled = selectedRules('include_rules').length === 0;
            previewStatus.textContent = previewButton.disabled ? 'Select at least one Include rule.' :
                                        hasPreview ? 'Rules changed — preview again.' : '';
        }
        ['include_rules', 'exclude_rules'].forEach(name => {
            const select = editor.elements[name];
            const search = document.getElementById(name + '-search');
            const chips = document.getElementById(name + '-selected');
            function filterRules() {
                const query = search.value.trim().toLowerCase();
                Array.from(select.options).forEach(option => {
                    option.hidden = !option.selected && !(option.text + ' ' + option.value + ' ' + option.parentElement.label).toLowerCase().includes(query);
                });
                Array.from(select.querySelectorAll('optgroup')).forEach(group => {
                    group.hidden = Array.from(group.children).every(option => option.hidden);
                });
            }
            function renderRules() {
                chips.replaceChildren();
                Array.from(select.selectedOptions).forEach(option => {
                    const chip = document.createElement('button');
                    const label = `${option.parentElement.label}: ${option.text}`;
                    chip.type = 'button';
                    chip.className = 'panel-rule-chip';
                    chip.textContent = label + ' ×';
                    chip.setAttribute('aria-label', 'Remove ' + label);
                    chip.addEventListener('click', () => {
                        option.selected = false;
                        select.dispatchEvent(new Event('change', { bubbles: true }));
                        select.focus();
                    });
                    chips.append(chip);
                });
                filterRules();
            }
            search.addEventListener('input', filterRules);
            select.addEventListener('change', () => { renderRules(); invalidatePreview(); });
            renderRules();
        });
        invalidatePreview();
        previewButton.addEventListener('click', async () => {
            const version = ++previewVersion;
            const params = new URLSearchParams({ preview_scope: originalScope });
            ['include_rules', 'exclude_rules'].forEach(name => {
                selectedRules(name).forEach(value => params.append(name, value));
            });
            previewButton.disabled = true;
            preview.hidden = true;
            previewStatus.textContent = 'Finding matching organisms…';
            try {
                const response = await fetch(editor.action + '?' + params.toString(), { credentials: 'same-origin' });
                const data = await response.json();
                if (version !== previewVersion) return;
                if (!response.ok) throw new Error(data.error || 'Preview unavailable.');
                const list = document.getElementById('organism-preview-list');
                list.replaceChildren();
                data.organisms.forEach(organism => {
                    const row = document.createElement('li');
                    row.textContent = `${organism.code} — ${organism.name}`;
                    list.append(row);
                });
                document.getElementById('organism-preview-count').textContent = `${data.total} matching organism${data.total === 1 ? '' : 's'}`;
                document.getElementById('organism-preview-note').textContent =
                    (data.has_more ? 'Showing the first 200 matches. ' : '') +
                    'Membership preview only; more-specific print panels can still take priority.';
                preview.hidden = false;
                hasPreview = true;
                previewStatus.textContent = 'Preview only — nothing has been saved.';
            } catch (error) {
                if (version === previewVersion) previewStatus.textContent = error.message;
            } finally {
                if (version === previewVersion) previewButton.disabled = false;
            }
        });
    }

    const available = document.getElementById('available-tests');
    const search = document.getElementById('antibiotic-search');
    const coverageOnly = document.getElementById('coverage-only');
    const reviewButton = document.getElementById('review-coverage');
    const coverageStatus = document.getElementById('coverage-status');
    let coverage = {};
    let coverageVersion = 0;
    function updateCoverageScope() {
        if (!previewButton) return;
        coverageVersion++;
        const includes = selectedRules('include_rules');
        const custom = includes.length !== 1 || includes[0] !== originalScope || selectedRules('exclude_rules').length > 0;
        reviewButton.disabled = custom;
        coverageOnly.checked = false;
        coverageOnly.disabled = true;
        coverage = {};
        coverageStatus.textContent = custom ? 'Coverage review applies to the original group only. Use the organism preview for these custom rules.' : '';
        filterAvailable();
    }
    Array.from(available.options).forEach(option => { option.dataset.label = option.text; });
    function filterAvailable() {
        const query = search.value.trim().toLowerCase();
        Array.from(available.options).forEach(option => {
            const years = coverage[option.value];
            option.text = option.dataset.label + (years ? ' — WHONET ' + years[0] : '');
            option.hidden = (coverageOnly.checked && !years) || !option.text.toLowerCase().includes(query);
            if (option.hidden) option.selected = false;
        });
    }
    search.addEventListener('input', filterAvailable);
    coverageOnly.addEventListener('change', filterAvailable);
    if (previewButton) {
        ['include_rules', 'exclude_rules'].forEach(name => editor.elements[name].addEventListener('change', updateCoverageScope));
        updateCoverageScope();
    }
    reviewButton.addEventListener('click', async () => {
        const version = ++coverageVersion;
        reviewButton.disabled = true;
        coverageStatus.textContent = 'Reviewing references…';
        try {
            const response = await fetch('?coverage_scope=' + encodeURIComponent(originalScope), {credentials: 'same-origin'});
            const data = await response.json();
            if (version !== coverageVersion) return;
            if (!response.ok) throw new Error(data.error || 'Coverage unavailable.');
            coverage = data.coverage;
            coverageOnly.disabled = false;
            coverageStatus.textContent = Object.keys(coverage).length + ' eligible catalog tests. Coverage is not a testing recommendation.';
            filterAvailable();
        } catch (error) { if (version === coverageVersion) coverageStatus.textContent = error.message; }
        finally { if (version === coverageVersion) reviewButton.disabled = false; }
    });
    function updateSelection() {
        const codes = new Set(Array.from(selected.options, option => option.value));
        Array.from(available.options).forEach(option => { option.disabled = codes.has(option.value); });
        document.getElementById('panel-count').textContent = `${codes.size} tests`;
        document.getElementById('add-tests').disabled = !Array.from(available.selectedOptions).some(option => !option.disabled);
        const hasSelection = selected.selectedOptions.length > 0;
        ['move-up', 'move-down', 'remove-tests'].forEach(id => { document.getElementById(id).disabled = !hasSelection; });
    }
    available.addEventListener('change', updateSelection);
    selected.addEventListener('change', updateSelection);
    document.getElementById('add-tests').addEventListener('click', () => {
        Array.from(available.selectedOptions).filter(option => !option.disabled && !option.hidden).forEach(option => {
            selected.add(new Option(option.dataset.label, option.value));
            option.selected = false;
        });
        updateSelection();
    });
    document.getElementById('remove-tests').addEventListener('click', () => {
        Array.from(selected.selectedOptions).forEach(option => option.remove());
        updateSelection();
    });
    document.getElementById('move-up').addEventListener('click', () => {
        Array.from(selected.selectedOptions).forEach(option => {
            const previous = option.previousElementSibling;
            if (previous && !previous.selected) selected.insertBefore(option, previous);
        });
    });
    document.getElementById('move-down').addEventListener('click', () => {
        Array.from(selected.selectedOptions).reverse().forEach(option => {
            const next = option.nextElementSibling;
            if (next && !next.selected) selected.insertBefore(next, option);
        });
    });
    editor.addEventListener('submit', () => {
        Array.from(selected.options).forEach(option => { option.selected = true; });
    });
    updateSelection();
});
