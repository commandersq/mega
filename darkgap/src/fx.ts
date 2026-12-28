export function shatter(el: Element | null | undefined) {
  if (!el || matchMedia('(prefers-reduced-motion: reduce)').matches) return;
  const r = el.getBoundingClientRect(), color = getComputedStyle(el).backgroundColor;
  for (let y = 0; y < 4; y++) for (let x = 0; x < 7; x++) {
    const p = document.createElement('i');
    p.style.cssText = `position:fixed;z-index:50;pointer-events:none;border-radius:3px;left:${r.left + x * r.width / 7}px;top:${r.top + y * r.height / 4}px;width:${r.width / 7}px;height:${r.height / 4}px;background:${color}`;
    document.body.append(p);
    p.animate([{ opacity: 1 }, { opacity: 0, transform: `translate(${(Math.random() - .5) * 140}px,${40 + Math.random() * 120}px) rotate(${(Math.random() - .5) * 280}deg) scale(.2)` }],
      { duration: 500 + Math.random() * 300, easing: 'cubic-bezier(.3,.1,.7,1)', fill: 'forwards' }).onfinish = () => p.remove();
  }
}
