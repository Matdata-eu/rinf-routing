// "Copy link": the address holds the whole journey (docs/urls.md), so sharing is copying it.
import { h } from './dom';

export function shareButton(): HTMLElement {
  const btn = h('button', { type: 'button', class: 'btn small' }, 'Copy link');
  const said = h('span', { class: 'muted small', role: 'status' });
  btn.addEventListener('click', async () => {
    const url = location.href;
    try {
      await navigator.clipboard.writeText(url);
      said.textContent = 'Link copied. It opens this journey and its train’s values; your saved trains and drivers stay here.';
    } catch {
      // No clipboard (permissions, insecure origin): show the link to copy by hand.
      const box = h('input', { class: 'fld', readonly: true, value: url, 'aria-label': 'Link to this journey' }) as HTMLInputElement;
      said.replaceChildren(box);
      box.select();
    }
  });
  return h('span', { class: 'share' }, btn, ' ', said);
}
