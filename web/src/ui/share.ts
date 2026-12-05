// "Copy link": the address holds the whole journey (docs/urls.md), so sharing is copying it.
import { h } from './dom';
import { t } from '../i18n';

export function shareButton(): HTMLElement {
  const btn = h('button', { type: 'button', class: 'btn small' }, t('share.copy'));
  const said = h('span', { class: 'muted small', role: 'status' });
  btn.addEventListener('click', async () => {
    const url = location.href;
    try {
      await navigator.clipboard.writeText(url);
      said.textContent = t('share.copied');
    } catch {
      // No clipboard (permissions, insecure origin): show the link to copy by hand.
      const box = h('input', { class: 'fld', readonly: true, value: url, 'aria-label': t('share.linkLabel') }) as HTMLInputElement;
      said.replaceChildren(box);
      box.select();
    }
  });
  return h('span', { class: 'share' }, btn, ' ', said);
}
