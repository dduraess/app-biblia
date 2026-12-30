const puppeteer = require('puppeteer');
const fs = require('fs');
const path = require('path');

(async () => {
    const block = process.argv[2]?.toLowerCase();
    if (block !== 'hebraico' && block !== 'grego') {
        throw new Error('Uso: node extrair_heb_port.js <hebraico|grego>');
    }

    const firstBookIndex = block === 'hebraico' ? 0 : 39;
    const blockLastBookIndex = block === 'hebraico' ? 38 : 65;
    const requestedLastBookIndex = Number(process.env.LAST_BOOK_INDEX ?? blockLastBookIndex);
    if (!Number.isInteger(requestedLastBookIndex) || requestedLastBookIndex < firstBookIndex) {
        throw new Error(`LAST_BOOK_INDEX deve ser um índice de livro entre ${firstBookIndex + 1} e ${blockLastBookIndex + 1}`);
    }

    const outputPath = path.resolve(process.env.OUTPUT_PATH || path.join(__dirname, 'db', 'alinha_ara.tsv'));
    const header = 'livro\tcapitulo\tverso\tind_expr\tforma_hbr\tstrong_hbr\tgrego\tstrong_grg\tport\tpunct';
    const originalWordColumn = block === 'hebraico' ? 4 : 6;
    const chapterLastVerses = new Map();

    if (!fs.existsSync(outputPath)) {
        if (block === 'grego') {
            throw new Error(`O arquivo ${outputPath} não existe; execute primeiro o bloco hebraico.`);
        }
        fs.writeFileSync(outputPath, header + '\n', 'utf8');
    }

    const existingLines = fs.readFileSync(outputPath, 'utf8').split(/\r?\n/);
    if (existingLines[0] !== header) {
        throw new Error(`Cabeçalho inesperado em ${outputPath}.`);
    }
    for (const line of existingLines.slice(1)) {
        const columns = line.split('\t');
        if (columns.length > originalWordColumn && columns[originalWordColumn]) {
            const key = `${columns[0]}:${columns[1]}`;
            const verse = Number(columns[2]);
            chapterLastVerses.set(key, Math.max(chapterLastVerses.get(key) || 0, verse));
        }
    }

    const browser = await puppeteer.launch({ headless: true });
    try {
        const page = await browser.newPage();
        await page.goto('https://bibliainterlinear.com.br/interlinear/', {
            waitUntil: 'networkidle2',
            timeout: 60000
        });

        await page.waitForSelector('span.mx-2.inline-block');

        const lastBookIndex = Math.min(requestedLastBookIndex, blockLastBookIndex);
        const maxChapters = process.env.MAX_CHAPTERS
            ? Number(process.env.MAX_CHAPTERS)
            : Infinity;
        const maxVerses = process.env.MAX_VERSES
            ? Number(process.env.MAX_VERSES)
            : Infinity;
        let totalRows = 0;

        const setSelect = async (index, optionIndex) => {
            await page.evaluate(({ index, optionIndex }) => {
                const select = document.querySelectorAll('select')[index];
                if (!select || !select.options[optionIndex]) return;
                select.selectedIndex = optionIndex;
                select.dispatchEvent(new Event('change', { bubbles: true }));
            }, { index, optionIndex });
        };

        const waitForSelection = async (bookIndex, chapterIndex, verseIndex) => {
            await page.waitForFunction(({ bookIndex, chapterIndex, verseIndex }) => {
                const selects = document.querySelectorAll('select');
                return selects.length === 3
                    && selects[0].selectedIndex === bookIndex
                    && selects[1].selectedIndex === chapterIndex
                    && selects[2].selectedIndex === verseIndex;
            }, { timeout: 10000 }, { bookIndex, chapterIndex, verseIndex });
            await page.waitForSelector('span.mx-2.inline-block', { timeout: 10000 });
            await new Promise(resolve => setTimeout(resolve, 150));
        };

        const extractVerse = async () => page.evaluate(language => {
            const selects = Array.from(document.querySelectorAll('select'));
            const expressions = Array.from(document.querySelectorAll('span.mx-2.inline-block')).map(container => {
                const clone = container.cloneNode(true);
                clone.querySelectorAll(`a[lang="${language}"]`).forEach(link => link.remove());
                const portWords = (clone.textContent || '')
                    .replace(/\s+/g, ' ')
                    .trim()
                    .split(' ')
                    .filter(Boolean);
                const originalWords = Array.from(container.querySelectorAll(`a[lang="${language}"]`)).map(link => ({
                    forma: link.textContent.trim(),
                    strong: (link.getAttribute('href') || '').replace(/^#strong/, '')
                }));
                return { portWords, originalWords };
            });

            return {
                sqLivro: selects[0] ? String(selects[0].selectedIndex + 1) : '',
                capitulo: selects[1]?.selectedOptions[0]?.textContent.trim() || '',
                verso: selects[2]?.selectedOptions[0]?.textContent.trim() || '',
                expressions
            };
        }, block === 'hebraico' ? 'he' : 'grc');

        for (let bookIndex = firstBookIndex; bookIndex <= lastBookIndex; bookIndex++) {
            await setSelect(0, bookIndex);
            await page.waitForFunction(bookIndex => {
                const selects = document.querySelectorAll('select');
                return selects.length === 3
                    && selects[0].selectedIndex === bookIndex
                    && selects[1].options.length > 0;
            }, { timeout: 10000 }, bookIndex);
            await setSelect(1, 0);
            await page.waitForFunction(bookIndex => {
                const selects = document.querySelectorAll('select');
                return selects.length === 3
                    && selects[0].selectedIndex === bookIndex
                    && selects[1].selectedIndex === 0
                    && selects[2].options.length > 0;
            }, { timeout: 10000 }, bookIndex);

            const chapterCount = await page.evaluate(() =>
                document.querySelectorAll('select')[1]?.options.length || 0);

            for (let chapterIndex = 0; chapterIndex < Math.min(chapterCount, maxChapters); chapterIndex++) {
                const chapterRows = [];
                await setSelect(1, chapterIndex);
                await page.waitForFunction(chapterIndex => {
                    const selects = document.querySelectorAll('select');
                    return selects.length === 3
                        && selects[1].selectedIndex === chapterIndex
                        && selects[2].options.length > 0;
                }, { timeout: 10000 }, chapterIndex);

                await setSelect(2, 0);
                await waitForSelection(bookIndex, chapterIndex, 0);

                const verseCount = await page.evaluate(() =>
                    document.querySelectorAll('select')[2]?.options.length || 0);
                const chapterKey = `${bookIndex + 1}:${chapterIndex + 1}`;
                const lastExtractedVerse = chapterLastVerses.get(chapterKey);
                if (lastExtractedVerse) {
                    if (lastExtractedVerse === verseCount) {
                        console.log(`Ignorado ${chapterKey}: capítulo já extraído`);
                        continue;
                    }
                    throw new Error(
                        `O capítulo ${chapterKey} está incompleto no TSV (até o versículo ${lastExtractedVerse} de ${verseCount}); remova suas linhas antes de repetir.`
                    );
                }

                for (let verseIndex = 0; verseIndex < Math.min(verseCount, maxVerses); verseIndex++) {
                    await setSelect(2, verseIndex);
                    await waitForSelection(bookIndex, chapterIndex, verseIndex);
                    const data = await extractVerse();
                    let indExpr = 1;

                    for (const expression of data.expressions) {
                        const length = Math.max(expression.portWords.length, expression.originalWords.length);
                        for (let i = 0; i < length; i++) {
                            const originalWord = expression.originalWords[i];
                            chapterRows.push({
                                sq_livro: data.sqLivro,
                                capitulo: data.capitulo,
                                verso: data.verso,
                                ind_expr: indExpr++,
                                forma_hbr: block === 'hebraico' ? originalWord?.forma || '' : '',
                                strong_hbr: block === 'hebraico' ? originalWord?.strong || '' : '',
                                grego: block === 'grego' ? originalWord?.forma || '' : '',
                                strong_grg: block === 'grego' ? originalWord?.strong || '' : '',
                                port: expression.portWords[i] || ''
                            });
                        }
                    }

                    console.log(`Extraído ${data.sqLivro}:${data.capitulo}:${data.verso}`);
                }

                const chapterData = chapterRows.map(row =>
                    `${row.sq_livro}\t${row.capitulo}\t${row.verso}\t${row.ind_expr}\t${row.forma_hbr}\t${row.strong_hbr}\t${row.grego}\t${row.strong_grg}\t${row.port}\t`
                ).join('\n');

                if (chapterData) {
                    fs.appendFileSync(outputPath, chapterData + '\n', 'utf8');
                    totalRows += chapterRows.length;
                    chapterLastVerses.set(chapterKey, Math.min(verseCount, maxVerses));
                }

                console.log(`Gravado ${bookIndex + 1}:${chapterRows[0]?.capitulo || chapterIndex + 1} com ${chapterRows.length} expressões`);
            }
        }

        console.log(`Extraídas ${totalRows} expressões do bloco ${block}`);
        console.log(outputPath);
    } finally {
        await browser.close();
    }
})();