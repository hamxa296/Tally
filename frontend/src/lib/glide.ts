/** Segmented controls (.seg, .ro-intents): one pill that slides to the chosen option instead of
 * each option lighting up on its own. Works on every such control in the app without changing
 * their markup: it watches the page and keeps two CSS variables on each control up to date. */
const SEL = '.seg, .ro-intents';

function place(el: HTMLElement) {
  const on = el.querySelector<HTMLElement>(':scope > .on');
  if (!on) { if (el.classList.contains('glide-on')) { el.classList.remove('glide-on'); delete el.dataset.g; } return; }
  const x = on.offsetLeft, y = on.offsetTop;
  const v = `${x}px,${y}px,${on.offsetWidth}px,${on.offsetHeight}px`;
  if (el.dataset.g === v) return;
  el.dataset.g = v;
  el.style.setProperty('--gx', `${x}px`);
  el.style.setProperty('--gy', `${y}px`);
  el.style.setProperty('--gw', `${on.offsetWidth}px`);
  el.style.setProperty('--gh', `${on.offsetHeight}px`);
  if (!el.classList.contains('glide')) {
    el.classList.add('glide', 'glide-on');
    requestAnimationFrame(() => el.classList.add('glide-ready'));
  } else if (!el.classList.contains('glide-on')) el.classList.add('glide-on');
}

export function startGlide() {
  if (typeof window === 'undefined') return;
  let queued = false;
  const run = () => { queued = false; document.querySelectorAll<HTMLElement>(SEL).forEach(place); };
  const queue = () => { if (!queued) { queued = true; requestAnimationFrame(run); } };
  new MutationObserver(queue).observe(document.body, { subtree: true, childList: true, attributes: true, attributeFilter: ['class'] });
  window.addEventListener('resize', queue);
  document.fonts?.ready.then(queue);
  queue();
}
