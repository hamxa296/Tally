import type { ButtonHTMLAttributes } from 'react';

/**
 * Liquid glass, adapted from the shadcn "liquid-glass-button" component to this app's plain CSS
 * (no Tailwind, Radix or cva here). The look is two parts, both in liquid-glass.css:
 *  - a lit rim: layered inset shadows that read as the thick curved edge of a glass pill;
 *  - a frosted, slightly warped backdrop: blur everywhere, plus the SVG displacement filter below
 *    in Chromium browsers (Safari ignores url() in backdrop-filter, so iPhones get blur + rim).
 * Put `liquid` on any element to make it glass, or use <LiquidButton>.
 */

/** The warp filter. Render it once per page (Layout does); every `.liquid` element refers to it by id. */
export function GlassFilter() {
  return (
    <svg className="lg-defs" aria-hidden focusable="false">
      <defs>
        <filter id="liquid-glass" x="0%" y="0%" width="100%" height="100%" colorInterpolationFilters="sRGB">
          <feTurbulence type="fractalNoise" baseFrequency="0.012 0.03" numOctaves="1" seed="3" result="noise" />
          <feGaussianBlur in="noise" stdDeviation="2" result="soft" />
          <feDisplacementMap in="SourceGraphic" in2="soft" scale="38" xChannelSelector="R" yChannelSelector="B" result="warped" />
          <feGaussianBlur in="warped" stdDeviation="3" />
        </filter>
      </defs>
    </svg>
  );
}

/** Turn on the warp only where backdrop-filter: url() actually renders (Chromium). */
export function startLiquidGlass() {
  const nav = navigator as Navigator & { userAgentData?: { brands?: { brand: string }[] } };
  const chromium = nav.userAgentData?.brands?.some((b) => /Chromium/i.test(b.brand)) ?? false;
  if (chromium) document.documentElement.dataset.lgWarp = '';
}

type Size = 'sm' | 'md' | 'lg' | 'icon';

export function LiquidButton({ size = 'md', className, type = 'button', ...props }: ButtonHTMLAttributes<HTMLButtonElement> & { size?: Size }) {
  return <button type={type} className={['liquid', 'lg-btn', size, className].filter(Boolean).join(' ')} {...props} />;
}
