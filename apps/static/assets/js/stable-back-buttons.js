(function () {
  "use strict";

  var backButtonSelector = [
    'a', 'button', 'input[type="button"]', 'input[data-stable-back-button]',
    'input[data-back-target]', '[role="button"]', '.btn'
  ].join(",");

  function localPage(value) {
    if (!value || value.charAt(0) === "#") return null;
    try {
      var url = new URL(value, window.location.href);
      if (url.origin !== window.location.origin || url.href === window.location.href) return null;
      if (/^\/(login|logout|register)(\/|$)/i.test(url.pathname)) return null;
      return url.href;
    } catch (error) {
      return null;
    }
  }

  // Keep the referring page with this history entry, including after reloads.
  function rememberPreviousPage() {
    var state = window.history.state;
    if (state && state.arspPreviousPage !== undefined) {
      return localPage(state.arspPreviousPage);
    }
    var previous = localPage(document.referrer);
    try {
      window.history.replaceState(Object.assign({}, state, { arspPreviousPage: previous }), "");
    } catch (error) {
      // The referrer still provides a fallback when history state is unavailable.
    }
    return previous;
  }

  var previousPage = rememberPreviousPage();

  function startsWithAny(path, prefixes) {
    return prefixes.some(function (prefix) {
      return path.indexOf(prefix) === 0;
    });
  }

  function normalizedText(element) {
    return (element.textContent || "")
      .replace(/\s+/g, " ")
      .trim()
      .toLowerCase();
  }

  function resolveStableBackTarget(pathname) {
    var path = (pathname || window.location.pathname || "/").toLowerCase();

    if (path === "/" || path === "") {
      return "/";
    }

    if (path === "/settings" || path.indexOf("/settings/") === 0) {
      return "/settings/";
    }

    if (
      startsWithAny(path, [
        "/breakpoints",
        "/breakpoints-edit",
        "/breakpoints-delete",
        "/antibiotics",
        "/antibiotics-edit",
        "/antibiotics-delete",
        "/organism",
        "/organisms",
        "/organism-edit",
        "/organism-delete",
        "/sitecode",
        "/site-code",
        "/site-add",
        "/site-view",
        "/site-edit",
        "/site-delete",
        "/specimen",
        "/specimens",
        "/specimen-edit",
        "/specimen-delete",
        "/phenotype",
        "/pre-phenotype",
        "/post-phenotype",
        "/recommendation",
        "/recommendations",
        "/emerging/criteria",
        "/tat/config",
        "/tat_config",
        "/tat-configuration",
        "/settings/non-working",
        "/contact",
        "/add_contact",
        "/delete_contact",
        "/edit_contact",
        "/accounts",
        "/staff",
        "/ars_staff",
        "/arsp_staff",
        "/upload-sitecode",
        "/upload-organism",
        "/upload-antibiotics",
        "/upload-breakpoints",
        "/upload-specimens"
      ])
    ) {
      return "/settings/";
    }

    if (path.indexOf("/final/concordance_report") === 0) {
      return "/final/concordance_history/";
    }

    if (path.indexOf("/final/concordance/batch/") === 0 || path.indexOf("/final/concordance/accession/") === 0) {
      return "/final/concordance_history/";
    }

    if (path.indexOf("/final/concordance_history") === 0) {
      return "/final/concordance_analysis/";
    }

    if (path.indexOf("/final/concordance_analysis") === 0 || path.indexOf("/final/concordance") === 0) {
      return "/final/concordance_analysis/";
    }

    if (startsWithAny(path, ["/final/edit_final", "/final/map", "/final/ast", "/final/projects", "/final/emerging"])) {
      return "/final/show_final_table";
    }

    if (path.indexOf("/tat/analysis") === 0) {
      return "/tat/running/";
    }

    if (path.indexOf("/tat/running") === 0 || path.indexOf("/tat/scanning") === 0 || /^\/tat\/\d+\/?$/.test(path)) {
      return "/tat/running/";
    }

    if (path.indexOf("/tat/") === 0) {
      return "/settings/";
    }

    if (path.indexOf("/upload/") === 0) {
      if (path.indexOf("/upload/get-details/") === 0) {
        return "/upload/wgs/data-overview";
      }

      if (path.indexOf("/upload/wgs/data-overview") === 0) {
        return "/upload/data_center/";
      }

      return "/upload/data_center/";
    }

    if (
      startsWithAny(path, [
        "/edit/",
        "/raw-data/",
        "/map_fields",
        "/test_results-view",
        "/search_results",
        "/review_batches",
        "/projects/wgs/classification",
        "/lab_result"
      ])
    ) {
      return "/show/";
    }

    if (path.indexOf("/batch-edit") === 0 || path.indexOf("/batches") === 0) {
      return "/batches/";
    }

    if (path.indexOf("/batch") === 0) {
      return "/batches/";
    }

    return "/";
  }

  function isInteractiveElement(element) {
    return !!(
      element &&
      element.matches &&
      element.matches('a, button, input, [role="button"], .btn')
    );
  }

  function isBackToTopElement(element, text, href, title) {
    var id = (element.getAttribute("id") || "").toLowerCase();
    var aria = (element.getAttribute("aria-label") || "").toLowerCase();

    return (
      id === "mybtn" ||
      id.indexOf("backtotop") !== -1 ||
      text.indexOf("back to top") !== -1 ||
      text.indexOf("top") !== -1 ||
      title.indexOf("top") !== -1 ||
      aria.indexOf("top") !== -1 ||
      href === "#top" ||
      href === "#mytop"
    );
  }

  function isLegacyBackElement(element) {
    if (!element || element.nodeType !== 1) {
      return false;
    }
    // Explicit destinations must survive POST/redirect history entries.
    if (element.hasAttribute('data-native-navigation')) return false;

    if (!isInteractiveElement(element)) {
      return false;
    }

    var onclick = element.getAttribute("onclick") || "";
    var href = element.getAttribute("href") || "";
    var text = normalizedText(element);
    var aria = (element.getAttribute("aria-label") || "").toLowerCase();
    var title = (element.getAttribute("title") || "").toLowerCase();

    if (isBackToTopElement(element, text, href, title)) {
      return false;
    }

    var looksLikeBack =
      /^(?:[←<]\s*)?back(?:\s|$)/.test(text) ||
      /^back(?:\s|$)/.test(aria) ||
      /^back(?:\s|$)/.test(title) ||
      element.classList.contains("btn-back") ||
      element.classList.contains("back-btn");

    return (
    element.hasAttribute("data-stable-back-button") ||
    element.hasAttribute("data-back-target") ||
    onclick.indexOf("history.back") !== -1 ||
    onclick.indexOf("window.history.back") !== -1 ||
      href.indexOf("javascript:history.back") === 0 ||
      href.indexOf("javascript:window.history.back") === 0 ||
      looksLikeBack
    ) && !/^back to login$/.test(text) && element.getAttribute("target") !== "_blank";
  }

  function findBackButtonTarget(start) {
    var target = start && start.closest ? start.closest(backButtonSelector) : null;
    return isLegacyBackElement(target) ? target : null;
  }

  function prepareBackButtons(root) {
    var scope = root && root.querySelectorAll ? root : document;
    var elements = [];

    if (scope.matches && scope.matches(backButtonSelector)) {
      elements.push(scope);
    }

    scope.querySelectorAll(backButtonSelector).forEach(function (element) {
      elements.push(element);
    });

    elements.forEach(function (element) {
      if (!isLegacyBackElement(element)) {
        return;
      }

      element.setAttribute("data-stable-back-button", "true");
      if (!element.getAttribute("data-back-target")) {
        element.setAttribute("data-back-target",
          localPage(element.getAttribute("href")) || resolveStableBackTarget());
      }
      element.removeAttribute("onclick");

      if (element.tagName === "A") {
        element.setAttribute("href", element.getAttribute("data-back-target"));
      }

      if (element.tagName === "BUTTON" && !element.getAttribute("type")) {
        element.setAttribute("type", "button");
      }
    });
  }

  document.addEventListener(
    "click",
    function (event) {
      var backButton = findBackButtonTarget(event.target);

      if (!backButton || event.defaultPrevented || event.button !== 0 ||
          event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) {
        return;
      }

      event.preventDefault();
      event.stopPropagation();
      if (event.stopImmediatePropagation) {
        event.stopImmediatePropagation();
      }

      if (previousPage && window.history.length > 1) {
        window.history.back();
      } else {
        var fallback = previousPage || localPage(backButton.getAttribute("data-back-target")) ||
          resolveStableBackTarget();
        if (fallback !== window.location.pathname && fallback !== window.location.href) {
          window.location.replace(fallback);
        } else {
          window.location.replace("/");
        }
      }
    },
    true
  );

  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", function () {
      prepareBackButtons(document);
    });
  } else {
    prepareBackButtons(document);
  }

  if (window.MutationObserver) {
    new MutationObserver(function (mutations) {
      mutations.forEach(function (mutation) {
        mutation.addedNodes.forEach(function (node) {
          if (node.nodeType === 1) {
            prepareBackButtons(node);
          }
        });
      });
    }).observe(document.documentElement, { childList: true, subtree: true });
  }

  window.ARSPStableBack = {
    resolveBackTarget: resolveStableBackTarget
  };
})();
