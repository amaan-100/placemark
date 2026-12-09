// Regenerates every brand asset in `public/` from the mark geometry in
// `src/lib/mark.json`, so the tab icon, the touch icon and the social preview
// can never drift apart.
//
// Needs Playwright:
//   npm install && npx playwright install chromium
//
// Usage:
//   npm run brand:assets
//
// Output:
//   public/favicon.svg            the mark on an ink tile, as vector
//   public/apple-touch-icon.png   180x180, full-bleed ink square (iOS masks it)
//   public/og.png                 1200x630, the social preview card

import { chromium } from 'playwright';
import { readFileSync, mkdirSync, writeFileSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = resolve(HERE, '..');
const PUBLIC = resolve(ROOT, 'public');

const mark = JSON.parse(readFileSync(resolve(ROOT, 'src/lib/mark.json'), 'utf8'));

/**
 * The mark as a standalone SVG string.
 *
 * The painted extent of the mark in the 24-unit grid is 2..22 (the brackets
 * are a 2-unit stroke centred on 3 and 21). `ratio` is the fraction of the
 * canvas that painted extent should occupy, so the mark keeps the same
 * optical size wherever it is drawn.
 */
function markSvg({ size, color, accent = mark.accent, canvas = 64, ratio = mark.canvasRatio }) {
  const painted = 20; // 24-unit grid minus the stroke overhang
  const scale = (canvas * ratio) / painted;
  const offset = (canvas * (1 - ratio)) / 2 - 2 * scale;
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${size}" height="${size}" viewBox="0 0 ${canvas} ${canvas}" fill="none">
  <g transform="translate(${offset.toFixed(4)} ${offset.toFixed(4)}) scale(${scale.toFixed(4)})">
    <path d="${mark.path}" stroke="${color}" stroke-width="${mark.strokeWidth}" stroke-linecap="square"/>
    <rect x="${mark.square.x}" y="${mark.square.y}" width="${mark.square.size}" height="${mark.square.size}" fill="${accent}"/>
  </g>
</svg>`;
}

/** The mark on a rounded ink tile, as a standalone SVG file. */
function faviconSvg(size = 64) {
  const radius = Math.round(size * 0.125); // 8 on a 64 canvas
  return `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${size} ${size}" fill="none" role="img" aria-label="Placemark">
  <rect width="${size}" height="${size}" rx="${radius}" fill="${mark.ink}"/>
  <!-- The mark: four corner brackets around one solid square.
       Same geometry as src/components/Brand.tsx, via src/lib/mark.json. -->
${markSvg({ size, color: mark.paper, canvas: size })
  .split('\n')
  .slice(1, -1)
  .map((line) => '  ' + line.trim())
  .join('\n')}
</svg>
`;
}

const FONTS =
  'https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,400;9..144,500;9..144,600;9..144,700&family=Inter:wght@400;500;600&family=IBM+Plex+Mono:wght@400;500&display=swap';

const APPLE_ICON = `<!doctype html>
<html><head><meta charset="utf-8"><style>
  html,body { margin:0; padding:0; background:${mark.ink}; }
  .icon { width:180px; height:180px; display:flex; align-items:center; justify-content:center; background:${mark.ink}; }
</style></head>
<body><div class="icon">${markSvg({ size: 180, color: mark.paper })}</div></body></html>`;

const OG_CARD = `<!doctype html>
<html><head><meta charset="utf-8">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link rel="stylesheet" href="${FONTS}">
<style>
  html,body { margin:0; padding:0; width:1200px; height:630px; overflow:hidden; }
  body {
    background:${mark.paper};
    color:${mark.ink};
    font-family:Inter, system-ui, sans-serif;
    box-sizing:border-box;
    padding:64px 72px;
    display:flex;
    flex-direction:column;
  }
  .frame { border:2px solid ${mark.ink}; padding:44px 48px; flex:1; display:flex; flex-direction:column; }
  .lockup { display:flex; align-items:center; gap:18px; }
  .tile { width:58px; height:58px; background:${mark.ink}; display:flex; align-items:center; justify-content:center; }
  .word { font-family:Fraunces, Georgia, serif; font-size:34px; font-weight:700; letter-spacing:-0.01em; }
  .rule { height:2px; background:${mark.ink}; opacity:0.22; margin:28px 0; }
  h1 { font-family:Fraunces, Georgia, serif; font-size:84px; line-height:0.99; letter-spacing:-0.02em; margin:0; font-weight:600; }
  h1 em { font-style:normal; color:${mark.accent}; }
  .sub { font-size:22px; line-height:1.5; color:${mark.ink}; opacity:0.72; max-width:700px; margin:26px 0 0; }
  .foot { margin-top:auto; padding-top:26px; border-top:2px solid rgba(22,19,14,0.16); display:flex; justify-content:space-between; align-items:baseline; gap:32px; }
  .stamp { font-family:'IBM Plex Mono', ui-monospace, monospace; font-size:15px; letter-spacing:0.02em; color:${mark.ink}; opacity:0.5; white-space:nowrap; }
</style></head>
<body>
  <div class="frame">
    <div class="lockup">
      <div class="tile">${markSvg({ size: Math.round(58 * mark.tileRatio), color: mark.paper })}</div>
      <div class="word">Placemark</div>
    </div>
    <div class="rule"></div>
    <h1>Your placement,<br>in four <em>deliberate</em> steps.</h1>
    <p class="sub">Search the listings, draft the application, drill the interview — and approve every step before anything moves.</p>
    <div class="foot">
      <span class="stamp">nothing moves without your approval</span>
      <span class="stamp">placement search · applications · interview prep</span>
    </div>
  </div>
</body></html>`;

async function shoot(page, html, width, height, out) {
  await page.setViewportSize({ width, height });
  await page.setContent(html, { waitUntil: 'networkidle' });
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(400);
  await page.screenshot({ path: out });
  console.log('wrote', out);
}

mkdirSync(PUBLIC, { recursive: true });

const faviconPath = resolve(PUBLIC, 'favicon.svg');
writeFileSync(faviconPath, faviconSvg(64), 'utf8');
console.log('wrote', faviconPath);

const browser = await chromium.launch();
try {
  const page = await browser.newPage({ deviceScaleFactor: 1 });

  await shoot(page, APPLE_ICON, 180, 180, resolve(PUBLIC, 'apple-touch-icon.png'));
  await shoot(page, OG_CARD, 1200, 630, resolve(PUBLIC, 'og.png'));
} finally {
  await browser.close();
}
