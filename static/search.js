document.querySelectorAll("[data-search-options]").forEach(options => {
  const mode = options.querySelector('[name="mode"]');
  const partialOption = options.querySelector("[data-partial-option]");
  const partialInput = partialOption?.querySelector('input[name="partial"]');
  if (!mode || !partialOption || !partialInput) return;

  const updatePartialOption = () => {
    const enabled = mode.value !== "literal";
    partialOption.hidden = !enabled;
    partialInput.disabled = !enabled || mode.disabled;
    if (!enabled) partialInput.checked = false;
  };
  mode.addEventListener("change", updatePartialOption);
  updatePartialOption();
});

document.querySelectorAll("[data-greek-search]").forEach(form => {
  const strongToggle = form.querySelector('input[name="strong"]');
  const textControls = form.querySelector("[data-greek-text-controls]");
  const strongControls = form.querySelector("[data-greek-strong-controls]");
  const query = form.querySelector('input[name="q"]');
  if (!strongToggle || !textControls || !strongControls || !query) return;

  const updateSearchType = () => {
    const searchingStrong = strongToggle.checked;
    textControls.hidden = searchingStrong;
    textControls.querySelectorAll("select, input").forEach(control => {
      control.disabled = searchingStrong;
    });
    strongControls.hidden = !searchingStrong;
    strongControls.disabled = !searchingStrong;
    query.placeholder = searchingStrong
      ? "Ex.: G3056, G25"
      : "Ex.: λόγος ἀγάπη";
    textControls.querySelector('[name="mode"]')?.dispatchEvent(
      new Event("change")
    );
  };

  strongToggle.addEventListener("change", updateSearchType);
  updateSearchType();
});
