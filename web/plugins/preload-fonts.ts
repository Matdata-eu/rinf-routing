import type { Plugin } from 'vite';

/**
 * Preloads the fonts the first screen draws with (#396). They are only discovered once the CSS is
 * parsed, so without a preload the text first paints in the fallback font and then shifts. Only the
 * build adds them: the file names carry Vite's hash.
 */
export function preloadFonts(names: RegExp = /IBMPlexSans-(Regular|SemiBold)-[\w-]+\.woff2$/): Plugin {
  let base = '/';
  return {
    name: 'rr-preload-fonts',
    apply: 'build',
    configResolved(config) { base = config.base; },
    transformIndexHtml: {
      order: 'post',
      handler(_html, ctx) {
        const files = Object.keys(ctx.bundle ?? {}).filter((f) => names.test(f)).sort();
        return files.map((f) => ({
          tag: 'link',
          attrs: { rel: 'preload', href: `${base}${f}`, as: 'font', type: 'font/woff2', crossorigin: '' },
          injectTo: 'head',
        }));
      },
    },
  };
}
