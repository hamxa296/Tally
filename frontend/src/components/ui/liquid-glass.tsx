import { useEffect } from 'react';

/**
 * The SVG lens behind Tally's liquid glass (the tab bar and toasts), drawn once per page so its id
 * is never duplicated. Same recipe as GlassFilter in liquid-glass-button.tsx, with wider, gentler
 * waves so icons and labels on top of the glass stay easy to read.
 */
export function LiquidGlassDefs() {
  useLiquidGlassSupport();
  return (
    <svg aria-hidden width="0" height="0" style={{ position: 'absolute', width: 0, height: 0, overflow: 'hidden' }}>
      <defs>
        <filter id="tally-glass" x="0%" y="0%" width="100%" height="100%" colorInterpolationFilters="sRGB">
          <feTurbulence type="fractalNoise" baseFrequency="0.012 0.03" numOctaves="1" seed="7" result="noise" />
          <feGaussianBlur in="noise" stdDeviation="2" result="soft" />
          <feDisplacementMap in="SourceGraphic" in2="soft" scale="38" xChannelSelector="R" yChannelSelector="B" result="bent" />
          <feGaussianBlur in="bent" stdDeviation="2.5" />
        </filter>
      </defs>
    </svg>
  );
}

/**
 * Only Chromium browsers (Chrome, Edge, Samsung Internet, Opera) can bend the page through an SVG
 * filter in backdrop-filter. Elsewhere (Safari, Firefox) the glass stays a plain frosted blur, so
 * this marks <html> with `lg-refract` only where the bending actually works.
 */
function useLiquidGlassSupport() {
  useEffect(() => {
    const ua = navigator as Navigator & { userAgentData?: { brands?: { brand: string }[] } };
    const chromium = ua.userAgentData?.brands?.some((b) => /Chromium/i.test(b.brand)) ?? false;
    document.documentElement.classList.toggle('lg-refract', chromium);
  }, []);
}
