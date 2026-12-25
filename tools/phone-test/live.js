// Added to the phone test app's page by prepare.mjs. An installed app is usually resumed, not reopened, so
// each time it comes back on screen it asks which build is live and reloads itself if that has changed.
(function () {
  var build = __BUILD__, label = __LABEL__, TRIED = 'tally-test.tried';

  function check() {
    if (document.visibilityState !== 'visible') return;
    fetch('/phone-test.json', { cache: 'no-store' }).then(function (r) { return r.json(); }).then(function (live) {
      if (!live.build || live.build === build) return;
      var el = document.activeElement;
      if (el && /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)) return;       // mid-typing: next time
      if (sessionStorage.getItem(TRIED) === live.build) return;             // never reload in a loop
      sessionStorage.setItem(TRIED, live.build);
      location.reload();
    }).catch(function () {});
  }
  document.addEventListener('visibilitychange', check);
  setInterval(check, 60000);

  // Which build is this? Shown for a few seconds on open, then out of the way.
  var tag = document.createElement('div');
  tag.id = 'phone-test-tag';
  tag.textContent = label;
  tag.style.cssText = 'position:fixed;z-index:99999;left:50%;top:calc(env(safe-area-inset-top) + 8px);'
    + 'transform:translateX(-50%);max-width:80vw;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;'
    + 'padding:6px 12px;border-radius:99px;background:#FF5A1F;color:#000;font:600 12px system-ui,sans-serif;'
    + 'pointer-events:none;transition:opacity .4s';
  document.body.appendChild(tag);
  setTimeout(function () { tag.style.opacity = '0'; }, 5000);
  setTimeout(function () { tag.remove(); }, 5500);
})();
