(() => {
  const tokens = [...document.querySelectorAll(".word-token")];
  const openTokens = new Set();
  const pendingClose = new WeakMap();
  const concordancePanel = document.querySelector("#strong-concordance");
  const concordanceTitle = document.querySelector("#strong-concordance-title");
  const concordanceStrong = document.querySelector("#strong-concordance-strong");
  const concordanceStatus = document.querySelector("#strong-concordance-status");
  const concordanceResults = document.querySelector("#strong-concordance-results");
  const concordanceTitles = {
    gnt: "CONCORDÂNCIA - GREGO GNT",
    hebrew: "CONCORDÂNCIA - HEBRAICO STRONG",
    lxx: "CONCORDÂNCIA - GREGO LXX",
  };
  let activeRequest = 0;
  let selectedToken = null;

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

  function appendVerseText(cell, segments) {
    for (const segment of segments) {
      if (segment.highlight) {
        const mark = document.createElement("mark");
        mark.className = "concordance-highlight";
        mark.textContent = segment.text;
        cell.append(mark);
      } else {
        cell.append(document.createTextNode(segment.text));
      }
    }
  }

  function renderConcordance(data, corpus) {
    concordanceResults.replaceChildren();
    if (!data.verse_count) {
      concordanceStatus.textContent = `Nenhuma ocorrência de ${data.strong} encontrada.`;
      return;
    }

    let unlinkedVerseCount = 0;
    concordanceStatus.textContent =
      `${data.total_occurrences.toLocaleString("pt-BR")} ocorrências em ` +
      `${data.verse_count.toLocaleString("pt-BR")} versículos.`;

    const table = document.createElement("table");
    table.className = "concordance-table";
    const header = document.createElement("thead");
    const headerRow = document.createElement("tr");
    const textLabel = corpus === "hebrew" ? "Texto português" : "Texto grego";
    for (const label of ["Livro", "Capítulo", "Versículo", textLabel, "Ocorrências"]) {
      const cell = document.createElement("th");
      cell.scope = "col";
      cell.textContent = label;
      headerRow.append(cell);
    }
    header.append(headerRow);
    table.append(header);

    for (const book of data.books) {
      const body = document.createElement("tbody");
      for (const chapter of book.chapters) {
        for (const verse of chapter.verses) {
          const row = document.createElement("tr");
          row.className = "concordance-verse";
          for (const value of [book.book, chapter.chapter]) {
            const cell = document.createElement("td");
            cell.textContent = value;
            row.append(cell);
          }
          const verseCell = document.createElement("td");
          if (
            Number.isInteger(verse.study_verse) &&
            Number.isInteger(book.book_id) &&
            Number.isInteger(chapter.chapter)
          ) {
            const link = document.createElement("a");
            link.className = "concordance-reference";
            link.href =
              `/versiculo/${book.book_id}/${chapter.chapter}/${verse.study_verse}`;
            link.textContent = verse.verse;
            link.title = `ARA: ${verse.ara_text || verse.port_text || ""}`;
            link.setAttribute(
              "aria-label",
              `Abrir estudo de ${book.book} ${chapter.chapter}:${verse.verse}`,
            );
            verseCell.append(link);
          } else {
            verseCell.textContent = verse.verse;
            const marker = document.createElement("a");
            marker.className = "concordance-unlinked-marker";
            marker.href = "#concordance-footnote";
            marker.textContent = "!";
            marker.setAttribute("aria-label", "Consultar observação sobre numeração");
            verseCell.append(document.createTextNode(" "), marker);
            unlinkedVerseCount += 1;
          }
          row.append(verseCell);
          const textCell = document.createElement("td");
          if (corpus === "hebrew") {
            textCell.lang = "pt";
            textCell.textContent = verse.port_text;
          } else {
            textCell.className = "concordance-greek";
            textCell.lang = "el";
            appendVerseText(textCell, verse.segments);
          }
          row.append(textCell);
          const countCell = document.createElement("td");
          countCell.className = "concordance-count";
          countCell.textContent = verse.occurrences.toLocaleString("pt-BR");
          row.append(countCell);
          body.append(row);
        }

        const chapterTotal = document.createElement("tr");
        chapterTotal.className = "concordance-subtotal";
        const chapterLabel = document.createElement("td");
        chapterLabel.colSpan = 4;
        const chapterCount = document.createElement("td");
        chapterCount.className = "concordance-count";
        chapterCount.textContent = chapter.occurrences.toLocaleString("pt-BR");
        chapterTotal.append(chapterLabel, chapterCount);
        body.append(chapterTotal);
      }

      const bookTotal = document.createElement("tr");
      bookTotal.className = "concordance-book-total";
      const bookLabel = document.createElement("td");
      bookLabel.colSpan = 4;
      const bookCount = document.createElement("td");
      bookCount.className = "concordance-count";
      bookCount.textContent = book.occurrences.toLocaleString("pt-BR");
      bookTotal.append(bookLabel, bookCount);
      body.append(bookTotal);
      table.append(body);
    }

    concordanceResults.append(table);
    if (unlinkedVerseCount) {
      const footnote = document.createElement("p");
      footnote.id = "concordance-footnote";
      footnote.className = "concordance-footnote";
      footnote.textContent = corpus === "lxx"
        ? "A numeração destes versículos na Septuaginta não corresponde à numeração da Bíblia ARA; por isso, os números marcados aparecem sem link para evitar abrir uma referência incorreta."
        : corpus === "hebrew"
          ? "Este versículo do alinhamento hebraico não possui correspondência na Bíblia ARA; por isso, o número marcado aparece sem link."
          : "Esta referência grega não possui correspondência na Bíblia ARA; por isso, o número marcado aparece sem link.";
      concordanceResults.append(footnote);
    }
  }

  function renderNtStrongConcordance(data, section) {
    const status = section.querySelector(".concordance-status");
    const results = section.querySelector(".table-scroll");
    if (!data.verse_count) {
      status.textContent = `Nenhuma ocorrência de ${data.strong} encontrada no GNT.`;
      return;
    }

    status.textContent =
      `${data.total_occurrences.toLocaleString("pt-BR")} ocorrências em ` +
      `${data.verse_count.toLocaleString("pt-BR")} versículos.`;

    const table = document.createElement("table");
    table.className = "concordance-table";
    const header = document.createElement("thead");
    const headerRow = document.createElement("tr");
    for (const label of ["Livro", "Capítulo", "Versículo", "Texto português", "Ocorrências"]) {
      const cell = document.createElement("th");
      cell.scope = "col";
      cell.textContent = label;
      headerRow.append(cell);
    }
    header.append(headerRow);
    table.append(header);

    let unlinkedVerseCount = 0;
    for (const book of data.books) {
      const body = document.createElement("tbody");
      for (const chapter of book.chapters) {
        for (const verse of chapter.verses) {
          const row = document.createElement("tr");
          row.className = "concordance-verse";
          for (const value of [book.book, chapter.chapter]) {
            const cell = document.createElement("td");
            cell.textContent = value;
            row.append(cell);
          }

          const verseCell = document.createElement("td");
          if (
            Number.isInteger(verse.study_verse) &&
            Number.isInteger(book.book_id) &&
            Number.isInteger(chapter.chapter)
          ) {
            const link = document.createElement("a");
            link.className = "concordance-reference";
            link.href =
              `/versiculo/${book.book_id}/${chapter.chapter}/${verse.study_verse}`;
            link.textContent = verse.verse;
            link.title = `ARA: ${verse.port_text}`;
            link.setAttribute(
              "aria-label",
              `Abrir estudo de ${book.book} ${chapter.chapter}:${verse.verse}`,
            );
            verseCell.append(link);
          } else {
            verseCell.textContent = verse.verse;
            unlinkedVerseCount += 1;
          }
          row.append(verseCell);

          const textCell = document.createElement("td");
          textCell.lang = "pt";
          textCell.textContent = verse.port_text;
          row.append(textCell);

          const countCell = document.createElement("td");
          countCell.className = "concordance-count";
          countCell.textContent = verse.occurrences.toLocaleString("pt-BR");
          row.append(countCell);
          body.append(row);
        }

        const chapterTotal = document.createElement("tr");
        chapterTotal.className = "concordance-subtotal";
        const chapterLabel = document.createElement("td");
        chapterLabel.colSpan = 4;
        chapterLabel.textContent = `Subtotal do capítulo ${chapter.chapter}`;
        const chapterCount = document.createElement("td");
        chapterCount.className = "concordance-count";
        chapterCount.textContent = chapter.occurrences.toLocaleString("pt-BR");
        chapterTotal.append(chapterLabel, chapterCount);
        body.append(chapterTotal);
      }

      const bookTotal = document.createElement("tr");
      bookTotal.className = "concordance-book-total";
      const bookLabel = document.createElement("td");
      bookLabel.colSpan = 4;
      bookLabel.textContent = `Subtotal do livro ${book.book}`;
      const bookCount = document.createElement("td");
      bookCount.className = "concordance-count";
      bookCount.textContent = book.occurrences.toLocaleString("pt-BR");
      bookTotal.append(bookLabel, bookCount);
      body.append(bookTotal);
      table.append(body);
    }

    const footer = document.createElement("tfoot");
    const total = document.createElement("tr");
    total.className = "concordance-total";
    const totalLabel = document.createElement("td");
    totalLabel.colSpan = 4;
    totalLabel.textContent = "Total geral";
    const totalCount = document.createElement("td");
    totalCount.className = "concordance-count";
    totalCount.textContent = data.total_occurrences.toLocaleString("pt-BR");
    total.append(totalLabel, totalCount);
    footer.append(total);
    table.append(footer);
    results.append(table);

    if (unlinkedVerseCount) {
      const footnote = document.createElement("p");
      footnote.className = "concordance-footnote";
      footnote.textContent =
        "Algumas referências não possuem correspondência na Bíblia ARA e aparecem sem link.";
      results.append(footnote);
    }
  }

  async function loadNtStrongConcordance(strong, requestId) {
    const section = document.createElement("section");
    section.className = "nt-strong-concordance";
    const title = document.createElement("h3");
    title.className = "concordance-title";
    title.textContent = "CONCORDÂNCIA - GREGO STRONG NT";
    const status = document.createElement("div");
    status.className = "concordance-status";
    status.setAttribute("role", "status");
    status.setAttribute("aria-live", "polite");
    status.textContent = `Buscando ocorrências de ${strong} no GNT…`;
    const results = document.createElement("div");
    results.className = "table-scroll";
    section.append(title, status, results);
    concordanceResults.append(section);

    try {
      const response = await fetch(
        `/api/concordancia/nt-strong/${encodeURIComponent(strong)}`,
        { headers: { Accept: "application/json" } },
      );
      if (!response.ok) {
        throw new Error(`Resposta HTTP ${response.status}`);
      }
      const data = await response.json();
      if (requestId === activeRequest) {
        renderNtStrongConcordance(data, section);
      }
    } catch (error) {
      if (requestId === activeRequest) {
        status.textContent =
          `Não foi possível carregar a concordância GNT Strong: ${error.message}`;
      }
    }
  }

  async function openConcordance(token) {
    const requestId = ++activeRequest;
    const corpus = token.dataset.concordance;
    const strong = token.dataset.strong;
    closeTooltip(token);
    token.blur();
    concordancePanel.hidden = false;
    concordanceTitle.textContent = concordanceTitles[corpus];
    concordanceStrong.textContent = strong || "";
    concordanceStatus.textContent = strong
      ? `Buscando ocorrências de ${strong}…`
      : "Esta palavra não possui um código Strong para consulta.";
    concordanceResults.replaceChildren();

    if (selectedToken) selectedToken.classList.remove("is-selected");
    selectedToken = token;
    token.classList.add("is-selected");
    concordancePanel.scrollIntoView({
      behavior: window.matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth",
      block: "start",
    });
    if (!strong) return;

    try {
      const response = await fetch(
        `/api/concordancia/${corpus}/${encodeURIComponent(strong)}`,
        { headers: { Accept: "application/json" } },
      );
      if (!response.ok) {
        throw new Error(`Resposta HTTP ${response.status}`);
      }
      const data = await response.json();
      if (requestId === activeRequest) {
        renderConcordance(data, corpus);
        if (corpus === "lxx") {
          void loadNtStrongConcordance(strong, requestId);
        }
      }
    } catch (error) {
      if (requestId === activeRequest) {
        concordanceStatus.textContent =
          `Não foi possível carregar a concordância: ${error.message}`;
      }
    }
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
    if (token.dataset.concordance) {
      token.addEventListener("click", () => {
        void openConcordance(token);
      });
      token.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") {
          event.preventDefault();
          token.click();
        }
      });
    }
  }

  function repositionOpenTooltips() {
    for (const token of openTokens) positionTooltip(token);
  }

  window.addEventListener("resize", repositionOpenTooltips);
  window.addEventListener("scroll", repositionOpenTooltips, { passive: true });
})();
