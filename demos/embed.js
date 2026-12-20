if (window.self !== window.top) {
  document.documentElement.classList.add('in-iframe');
}

// Only resize frames on our own demo pages. Other embeds keep their given size.
function fitDemoFrame(redraw) {
  const frame = window.frameElement;
  if (!frame?.hasAttribute('data-demo')) return window;

  const container = document.querySelector('.container');
  const observer = new ResizeObserver(() => {
    const height = Math.ceil(container.getBoundingClientRect().height);
    if (frame.clientHeight !== height) {
      const borders = frame.offsetHeight - frame.clientHeight;
      frame.style.height = (height + borders) + 'px';
    }
  });
  observer.observe(container, { box: 'border-box' });
  window.parent.addEventListener('resize', redraw);
  window.addEventListener('pagehide', () => window.parent.removeEventListener('resize', redraw));
  window.addEventListener('pageshow', () => window.parent.addEventListener('resize', redraw));
  return window.parent;
}
