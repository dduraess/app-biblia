(() => {
  const tokens = [...document.querySelectorAll(".word-token")];
  const openTokens = new Set();
  const pendingClose = new WeakMap();

  function positionTooltip(token) {
    const tooltip = token.querySelector(".word-tooltip");
    if (!tooltip) return;

    for (const openToken of openTokens) {
      if (openToken !== token) closeTooltip(openToken);
    }
    token.classList.add("is-open");
    const wordRect = token.getBoundingClientRect();
    const maxHeight = Math.min(window.innerHeight * 0.6, 360);
    tooltip.style.maxHeight = `${maxHeight}px`;

    const width = tooltip.getBoundingClientRect().width;
    const contentHeight = tooltip.scrollHeight;
    const above = Math.max(0, wordRect.top - 8);
    const below = Math.max(0, window.innerHeight - wordRect.bottom - 8);
    const desiredHeight = Math.min(contentHeight, maxHeight);
    const placeAbove = above >= desiredHeight || above >= below;
    const availableHeight = placeAbove ? above : below;
    tooltip.style.maxHeight = `${Math.min(maxHeight, availableHeight)}px`;

    const height = tooltip.getBoundingClientRect().height;
    const left = Math.max(
      8,
      Math.min(
        wordRect.left + wordRect.width / 2 - width / 2,
        window.innerWidth - width - 8,
      ),
    );
    const top = placeAbove
      ? Math.max(8, wordRect.top - height)
      : Math.min(window.innerHeight - height - 8, wordRect.bottom);
    tooltip.style.left = `${left}px`;
    tooltip.style.top = `${top}px`;
    openTokens.add(token);
  }

  function closeTooltip(token) {
    token.classList.remove("is-open");
    openTokens.delete(token);
  }

  function scheduleClose(token) {
    window.clearTimeout(pendingClose.get(token));
    const timeout = window.setTimeout(() => {
      const tooltip = token.querySelector(".word-tooltip");
      if (!token.matches(":hover") && !tooltip?.matches(":hover") && !token.matches(":focus")) {
        closeTooltip(token);
      }
    }, 1000);
    pendingClose.set(token, timeout);
  }

  for (const token of tokens) {
    const tooltip = token.querySelector(".word-tooltip");
    token.addEventListener("pointerenter", () => {
      window.clearTimeout(pendingClose.get(token));
      positionTooltip(token);
    });
    token.addEventListener("pointerleave", (event) => {
      if (token.contains(event.relatedTarget) || token.matches(":focus")) return;
      scheduleClose(token);
    });
    tooltip?.addEventListener("pointerenter", () => {
      window.clearTimeout(pendingClose.get(token));
    });
    tooltip?.addEventListener("pointerleave", (event) => {
      if (!token.contains(event.relatedTarget) && !token.matches(":focus")) scheduleClose(token);
    });
    token.addEventListener("focusin", () => positionTooltip(token));
    token.addEventListener("focusout", (event) => {
      if (!token.contains(event.relatedTarget) && !token.matches(":hover")) {
        closeTooltip(token);
      }
    });
  }

  function repositionOpenTooltips() {
    for (const token of openTokens) positionTooltip(token);
  }

  window.addEventListener("resize", repositionOpenTooltips);
  window.addEventListener("scroll", repositionOpenTooltips, { passive: true });
})();
