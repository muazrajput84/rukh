/* Rukh page helpers, loaded on every page.

   Focus keeper. Choosing an option or a career redraws its section, which replaces the button that had focus. Buttons
   that can be redrawn carry a stable data-fk key; when the focused one is replaced, focus moves to its replacement, so
   a keyboard user carries on from the same place instead of being sent back to the top of the page. */
(function () {
  'use strict';
  var held = null;

  document.addEventListener('focusin', function (event) {
    var target = event.target;
    held = target && target.closest ? target.closest('[data-fk]') : null;
  });

  document.addEventListener('focusout', function () {
    var was = held;
    setTimeout(function () {
      // Focus left on purpose (a click elsewhere, Tab): forget it. A redraw removes the element instead.
      if (was && held === was && was.isConnected && document.activeElement !== was) held = null;
    }, 0);
  });

  function restore() {
    if (!held || held.isConnected) return;
    var active = document.activeElement;
    if (active && active !== document.body && active !== document.documentElement) return;
    var key = held.getAttribute('data-fk');
    var next = document.querySelector('[data-fk="' + (window.CSS && CSS.escape ? CSS.escape(key) : key) + '"]');
    if (next) {
      held = next;
      next.focus({ preventScroll: true });
    }
  }

  new MutationObserver(restore).observe(document.documentElement, { childList: true, subtree: true });
})();

/* Arrow keys move between the options of a radio group or the tabs of a tab list, and choose the one they reach,
   as they do in native controls. */
(function () {
  'use strict';
  var KEYS = { ArrowRight: 1, ArrowDown: 1, ArrowLeft: -1, ArrowUp: -1, Home: 'first', End: 'last' };
  document.addEventListener('keydown', function (event) {
    var move = KEYS[event.key];
    if (move === undefined || event.altKey || event.ctrlKey || event.metaKey) return;
    var item = event.target.closest && event.target.closest('[role=radio], [role=tab]');
    if (!item) return;
    var group = item.closest(item.getAttribute('role') === 'tab' ? '[role=tablist]' : '[role=radiogroup]');
    if (!group) return;
    var items = Array.prototype.filter.call(group.querySelectorAll('[role=radio], [role=tab]'), function (el) {
      return !el.disabled && el.offsetParent !== null;
    });
    var at = items.indexOf(item);
    if (at < 0 || items.length < 2) return;
    var next = move === 'first' ? 0 : move === 'last' ? items.length - 1 : (at + move + items.length) % items.length;
    event.preventDefault();
    items[next].focus();
    if (group.getAttribute('data-arrows') !== 'focus') items[next].click();
  });
})();

/* Links to a section on another page (/#features, /about#team). Pages are drawn after the browser has looked for the
   section, so once it exists, scroll to it. */
(function () {
  'use strict';
  var id = decodeURIComponent((location.hash || '').slice(1));
  if (!id || !/^[A-Za-z][\w-]*$/.test(id)) return;
  var tries = 0;
  (function look() {
    var target = document.getElementById(id);
    if (target) {
      if (Math.abs(target.getBoundingClientRect().top) > 120) target.scrollIntoView();
      return;
    }
    if (++tries < 40) setTimeout(look, 75);
  })();
})();

/* Moving to another page inside Rukh: a thin bar at the top of the window shows the next page is on its way, so a slow
   connection never looks like a frozen page. It finishes when the page area changes, or after a few seconds. */
(function () {
  'use strict';
  var bar = null, giveUp = null, settle = null, active = false;

  function element() {
    if (!bar) {
      bar = document.createElement('div');
      bar.className = 'rz-progress';
      bar.setAttribute('aria-hidden', 'true');
      document.body.appendChild(bar);
    }
    return bar;
  }

  function finish() {
    if (!active) return;
    active = false;
    clearTimeout(giveUp);
    var el = element();
    el.classList.add('is-done');
    setTimeout(function () { if (!active) el.classList.remove('is-active', 'is-done'); }, 450);
  }

  function start() {
    var el = element();
    el.classList.remove('is-done', 'is-active');
    void el.offsetWidth;  // restart the animation
    el.classList.add('is-active');
    active = true;
    clearTimeout(giveUp);
    giveUp = setTimeout(finish, 8000);
  }

  document.addEventListener('click', function (event) {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    var link = event.target.closest && event.target.closest('a[href]');
    if (!link || (link.target && link.target !== '_self') || link.hasAttribute('download')) return;
    var url = new URL(link.href, location.href);
    if (url.origin !== location.origin || (url.pathname === location.pathname && url.search === location.search)) return;
    start();
  }, true);

  new MutationObserver(function (records) {
    if (!active) return;
    var main = document.getElementById('rz-main');
    if (!main || !records.some(function (r) { return main.contains(r.target); })) return;
    clearTimeout(settle);
    settle = setTimeout(finish, 120);
  }).observe(document.documentElement, { childList: true, subtree: true });

  window.addEventListener('pageshow', finish);
})();
