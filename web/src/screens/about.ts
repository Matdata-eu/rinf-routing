// About (#338): what RINF Routing is and who makes it, the disclaimer, where the data comes from
// and which version of it is loaded, links, and What's new from CHANGELOG.md. Opening it clears
// the dot on its menu item.
import { whenMeta } from '../api/client';
import { h } from '../ui/dom';
import { disclaimerText } from '../ui/disclaimer';
import { dayEl, rich, t, type MessageKey } from '../i18n';
import { markNewsSeen, releases } from '../state/whats-new';
import { helpLink } from './help';
import type { ScreenDef } from './index';

const REPO = 'https://github.com/Matdata-eu/rinf-routing';
const ATLAS = 'https://rinf-atlas.matdata.eu';
const MATDATA = 'https://matdata.eu';

const ext = (href: string, text: string, name = false) => h('a', { href, target: '_blank', rel: 'noopener', ...(name ? { translate: 'no' } : {}) }, text);
const p = (k: MessageKey, params: Record<string, string | Node> = {}) => h('p', {}, ...rich(k, params));
const section = (id: string, title: MessageKey, ...body: (Node | string | null)[]) =>
  h('section', { id: `about-${id}`, class: 'about-section', 'aria-labelledby': `about-${id}-title` }, h('h3', { id: `about-${id}-title` }, t(title)), ...body);

function whatsNew(): HTMLElement[] {
  if (!releases.length) return [h('p', { class: 'muted' }, t('about.news.none'))];
  return releases.map((r, i) => {
    const id = `about-news-${i}`;
    const title = r.version
      ? h('h4', { id }, ...rich(r.date ? 'about.news.release' : 'about.news.version', { version: h('span', { translate: 'no' }, r.version), day: r.date ? dayEl(r.date) : '' }))
      : h('h4', { id }, t('about.news.unreleased'));
    return h('div', { class: 'news-release' }, title,
      // The changes are written in English in CHANGELOG.md, as the code is.
      h('ul', { 'aria-labelledby': id, lang: 'en' }, ...r.items.map((x) => h('li', { 'data-kind': x.kind }, x.text))),
      r.more ? h('p', { class: 'small' }, ...rich('about.news.more', { n: r.more, link: ext(`${REPO}/blob/main/CHANGELOG.md`, t('about.news.changelog')) })) : null);
  });
}

export const aboutScreen: ScreenDef = {
  id: 'about',
  render(panel, { store }) {
    markNewsSeen();
    const item = document.querySelector('.screens a[data-screen="about"]');
    item?.classList.remove('has-news');
    item?.querySelectorAll('.news-dot, .news-sr').forEach((x) => x.remove());
    const versions = h('ul', { class: 'about-versions' }, h('li', { class: 'muted' }, t('app.loading')));
    let gone = false;
    whenMeta().then((m) => {
      if (gone) return;
      versions.replaceChildren(...m.environments.map((e) => h('li', {},
        ...rich(e.data_version ? 'about.dataVersion' : 'about.dataVersionUnknown', { env: h('b', { translate: 'no' }, e.label), version: h('span', { translate: 'no' }, e.data_version ?? '') }))),
      h('li', {}, ...rich('about.appVersion', { version: h('span', { translate: 'no' }, __APP_VERSION__) })),
      h('li', {}, t('about.rules', { n: m.rules.length })));
    });
    panel.replaceChildren(
      h('h2', { id: 'screen-title', tabindex: '-1' }, t('about.title')),
      p('about.what'),
      p('about.who', { matdata: ext(MATDATA, 'Matdata', true) }), // i18n-ok: the company's name
      section('disclaimer', 'about.disclaimer', ...disclaimerText()),
      section('data', 'about.data',
        h('ul', {}, ...(['about.data.rinf', 'about.data.eratv', 'about.data.curated'] as const).map((k) => h('li', {}, ...rich(k)))),
        h('p', {}, t('about.data.loaded')), versions,
        h('p', { class: 'small' }, ...rich('about.data.more', { help: helpLink('data', store, t('help.data.title')) }))),
      section('links', 'about.links', h('ul', {},
        h('li', {}, ...rich('about.links.atlas', { link: ext(ATLAS, 'RINF Atlas', true) })), // i18n-ok: the product's name
        h('li', {}, ...rich('about.links.repo', { link: ext(REPO, t('about.links.repoName')) })),
        h('li', {}, ...rich('about.links.privacy', { link: helpLink('privacy', store, t('help.privacy.title')) })),
        h('li', {}, ...rich('about.links.a11y', { link: ext(`${REPO}/blob/main/docs/accessibility.md`, t('about.links.a11yName')) }))),
        p('about.licence')),
      section('news', 'about.news', ...whatsNew()),
    );
    return () => { gone = true; };
  },
};
