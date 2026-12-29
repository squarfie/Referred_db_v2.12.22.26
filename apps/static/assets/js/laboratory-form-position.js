(function () {
  'use strict';
  var key = 'lab-save-position:' + window.location.pathname;
  var page = document.querySelector('main.receiving-page');
  if (!page) return;
  var state = null;
  try {
    state = JSON.parse(sessionStorage.getItem(key));
    sessionStorage.removeItem(key);
    if (!state || Date.now() - state.at > 300000) state = null;
  } catch (e) { state = null; }

  var nav = page.querySelector('.receiving-stepnav');
  var links = nav ? Array.from(nav.querySelectorAll('a[href^="#"]')) : [];
  function selectSection(id, updateUrl) {
    if (!links.some(function (link) { return link.hash === '#' + id; })) return;
    links.forEach(function (link) {
      var active = link.hash === '#' + id;
      var section = document.getElementById(link.hash.slice(1));
      if (section) section.hidden = !active;
      link.classList.toggle('is-active', active);
      if (active) link.setAttribute('aria-current', 'step');
      else link.removeAttribute('aria-current');
    });
    if (updateUrl) history.replaceState(null, '', '#' + id);
  }
  if (nav) {
    var initial = (state && state.section) || location.hash.slice(1) || page.dataset.defaultStep;
    if (!links.some(function (link) { return link.hash === '#' + initial; })) initial = page.dataset.defaultStep;
    // A completed step should advance only when this submission changed its
    // completion state. Explicit navigation to another section takes priority.
    var previous = state && document.getElementById(state.section);
    var explicit = location.hash.slice(1);
    var hasErrors = previous && previous.dataset.validationErrors === 'true';
    if (previous && (state.wasComplete === false || state.section === 'receiving-summary') &&
        previous.classList.contains('is-complete') &&
        (!explicit || explicit === state.section) && !hasErrors) {
      var index = links.findIndex(function (link) { return link.hash === '#' + state.section; });
      if (index >= 0 && index + 1 < links.length) {
        initial = links[index + 1].hash.slice(1);
        state = null;
        selectSection(initial, true);
      }
    }
    selectSection(initial, false);
    links.forEach(function (link) {
      link.addEventListener('click', function (event) {
        event.preventDefault();
        selectSection(link.hash.slice(1), true);
      });
    });
  }
  document.addEventListener('submit', function (event) {
    var form = event.target;
    if (form.method.toLowerCase() !== 'post' || !page.contains(form)) return;
    if (window.location.search) {
      var params = new URLSearchParams(window.location.search);
      ['area', 'history', 'next'].forEach(function (name) {
        if (!params.has(name) || form.querySelector('[name="' + name + '"]')) return;
        var input = document.createElement('input');
        input.type = 'hidden'; input.name = name; input.value = params.get(name);
        form.appendChild(input);
      });
    }
    try {
      sessionStorage.setItem(key, JSON.stringify({
        at: Date.now(), x: window.scrollX, y: window.scrollY,
        wasComplete: !!(form.closest('section.receiving-form-card') && form.closest('section.receiving-form-card').classList.contains('is-complete')),
        section: nav && nav.querySelector('[aria-current="step"]') ?
          nav.querySelector('[aria-current="step"]').hash.slice(1) : '',
        open: Array.from(page.querySelectorAll('details')).map(function (detail) {
          var summary = detail.querySelector('summary');
          return {key: detail.id || (summary ? summary.textContent.trim() : ''), open: detail.open};
        })
      }));
    } catch (e) { /* Saving still works when storage is unavailable. */ }
  }, true);
  if (state) {
    Array.from(page.querySelectorAll('details')).forEach(function (detail) {
      var summary = detail.querySelector('summary');
      var id = detail.id || (summary ? summary.textContent.trim() : '');
      var saved = (state.open || []).find(function (item) { return item.key === id; });
      if (saved) detail.open = saved.open;
    });
    function restore() {
      requestAnimationFrame(function () {
        requestAnimationFrame(function () { window.scrollTo(state.x, state.y); });
      });
    }
    if (document.readyState === 'complete') restore();
    else window.addEventListener('load', restore, {once: true});
  }
})();
