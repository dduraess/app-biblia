const puppeteer = require('puppeteer');
const fs = require('fs');
const path = require('path');

function readIntEnv(name, defaultValue, minValue = 1) {
    const raw = process.env[name];
    if (raw === undefined) return defaultValue;
    if (!/^\d+$/.test(raw) || Number(raw) < minValue || !Number.isSafeInteger(Number(raw))) {
        throw new Error(`${name} deve ser um inteiro >= ${minValue}; recebido: ${JSON.stringify(raw)}`);
    }
    return Number(raw);
}

function cleanTsvField(value) {
    return String(value ?? '').replace(/[\t\r\n]+/g, ' ').replace(/\s+/g, ' ').trim();
}

(async () => {
    const block = process.argv[2]?.toLowerCase();
    if (block !== 'hebraico' && block !== 'grego') {
        throw new Error('Uso: node extrair_port_interlinear.js <hebraico|grego>');
    }

    const firstBookIndex = block === 'hebraico' ? 0 : 39;
    const blockLastBookIndex = block === 'hebraico' ? 38 : 65;
    const requestedLastBookIndex = readIntEnv('LAST_BOOK_INDEX', blockLastBookIndex, 0);
    if (requestedLastBookIndex < firstBookIndex || requestedLastBookIndex > blockLastBookIndex) {
        throw new Error(
            `LAST_BOOK_INDEX (índice base 0) deve estar entre ${firstBookIndex} e ${blockLastBookIndex}`
        );
    }
    const maxChapters = readIntEnv('MAX_CHAPTERS', Infinity, 1);
    const maxVerses = readIntEnv('MAX_VERSES', Infinity, 1);

    const outputPath = path.resolve(process.env.OUTPUT_PATH || path.join(__dirname, 'db', 'alinha_ara.tsv'));
    const lockPath = `${outputPath}.lock`;
    const header = 'livro\tcapitulo\tverso\tind_expr\tforma_hbr\tstrong_hbr\tgrego\tstrong_grg\tport\tpunct';
    const originalWordColumn = block === 'hebraico' ? 4 : 6;
    const strongColumn = block === 'hebraico' ? 5 : 7;
    const firstBookId = firstBookIndex + 1;
    const lastBookId = blockLastBookIndex + 1;
    const strongPattern = block === 'hebraico' ? /^H[1-9]\d*$/ : /^G[1-9]\d*$/;

    fs.mkdirSync(path.dirname(outputPath), { recursive: true });
    let lockDescriptor;
    try {
        lockDescriptor = fs.openSync(lockPath, 'wx');
    } catch (error) {
        if (error.code === 'EEXIST') {
            throw new Error(
                `Já existe um lock em ${lockPath}; verifique se há outra extração em execução antes de removê-lo.`
            );
        }
        throw error;
    }

    let browser = null;
    try {
        fs.writeFileSync(lockDescriptor, `${process.pid}\n`);

        if (!fs.existsSync(outputPath)) {
            if (block === 'grego') {
                throw new Error(`O arquivo ${outputPath} não existe; execute primeiro o bloco hebraico.`);
            }
            fs.writeFileSync(outputPath, header + '\n', 'utf8');
        }

        let existingContent = fs.readFileSync(outputPath, 'utf8');
        let existingLines = existingContent.split(/\r?\n/);
        if ((existingLines[0] || '').replace(/^\uFEFF/, '') !== header) {
            throw new Error(`Cabeçalho inesperado em ${outputPath}.`);
        }

        if (!existingContent.endsWith('\n')) {
            const lastNewline = existingContent.lastIndexOf('\n');
            if (lastNewline < 0) {
                existingContent = header + '\n';
            } else {
                existingContent = existingContent.slice(0, lastNewline + 1);
            }
            fs.writeFileSync(outputPath, existingContent, 'utf8');
            existingLines = existingContent.split(/\r?\n/);
            console.warn('Removida a última linha incompleta; ela será extraída novamente.');
        }

        let resumePosition = null;
        let resumeRows = [];
        for (let lineIndex = 1; lineIndex < existingLines.length; lineIndex++) {
            const line = existingLines[lineIndex];
            if (!line) continue;
            const columns = line.split('\t');
            if (columns.length !== 10) {
                throw new Error(
                    `Linha ${lineIndex + 1} de ${outputPath} tem ${columns.length} colunas em vez de 10.`
                );
            }
            const bookId = Number(columns[0]);
            if (!Number.isInteger(bookId) || bookId < firstBookId || bookId > lastBookId) continue;

            const position = {
                bookId,
                chapter: columns[1],
                verse: columns[2],
            };
            if (
                !resumePosition ||
                resumePosition.bookId !== position.bookId ||
                resumePosition.chapter !== position.chapter ||
                resumePosition.verse !== position.verse
            ) {
                resumePosition = position;
                resumeRows = [];
            }
            resumeRows.push(columns);
        }

        browser = await puppeteer.launch({ headless: true });
        const page = await browser.newPage();
        const response = await page.goto('https://bibliainterlinear.com.br/interlinear/', {
            waitUntil: 'networkidle2',
            timeout: 60000
        });
        if (response && !response.ok()) {
            throw new Error(`Falha ao abrir a página interlinear: HTTP ${response.status()}`);
        }

        await page.waitForSelector('span.mx-2.inline-block');

        const lastBookIndex = Math.min(requestedLastBookIndex, blockLastBookIndex);
        let totalRows = 0;

        const setSelect = async (index, optionIndex) => {
            await page.evaluate(({ index, optionIndex }) => {
                const select = document.querySelectorAll('select')[index];
                if (!select || !select.options[optionIndex]) {
                    throw new Error(`Opção ${optionIndex} ausente no seletor ${index}.`);
                }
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
                    forma: link.textContent.replace(/[\t\r\n]+/g, ' ').replace(/\s+/g, ' ').trim(),
                    strong: (link.getAttribute('href') || '').replace(/^#(?:strong)?/i, '').trim()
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

        const rowColumns = row => [
            row.sq_livro,
            row.capitulo,
            row.verso,
            row.ind_expr,
            row.forma_hbr,
            row.strong_hbr,
            row.grego,
            row.strong_grg,
            row.port,
            row.punct
        ];

        const serializeRows = rows => rows
            .map(row => rowColumns(row).join('\t'))
            .join('\n') + '\n';

        for (let bookIndex = firstBookIndex; bookIndex <= lastBookIndex; bookIndex++) {
            const bookId = bookIndex + 1;
            if (resumePosition && bookId < resumePosition.bookId) continue;
            if (resumePosition && bookId > resumePosition.bookId) {
                console.warn(
                    `O ponto de retomada ${resumePosition.bookId}:${resumePosition.chapter}:${resumePosition.verse} não foi encontrado; a extração foi interrompida.`
                );
                break;
            }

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

            let firstChapterIndex = 0;
            if (resumePosition && bookId === resumePosition.bookId) {
                firstChapterIndex = await page.evaluate(chapter => {
                    const select = document.querySelectorAll('select')[1];
                    return Array.from(select.options).findIndex(
                        option => option.textContent.trim() === chapter
                    );
                }, resumePosition.chapter);
                if (firstChapterIndex < 0) {
                    throw new Error(
                        `Capítulo de retomada ${bookId}:${resumePosition.chapter} não encontrado.`
                    );
                }
            }

            const chapterLimit = Math.min(
                chapterCount,
                firstChapterIndex + maxChapters
            );
            for (let chapterIndex = firstChapterIndex; chapterIndex < chapterLimit; chapterIndex++) {
                await setSelect(1, chapterIndex);
                await page.waitForFunction(chapterIndex => {
                    const selects = document.querySelectorAll('select');
                    return selects.length === 3
                        && selects[1].selectedIndex === chapterIndex
                        && selects[2].options.length > 0;
                }, { timeout: 10000 }, chapterIndex);

                await setSelect(2, 0);
                await waitForSelection(bookIndex, chapterIndex, 0);

                const chapterLabel = await page.evaluate(() =>
                    document.querySelectorAll('select')[1]?.selectedOptions[0]?.textContent.trim() || '');
                const verseCount = await page.evaluate(() =>
                    document.querySelectorAll('select')[2]?.options.length || 0);
                let firstVerseIndex = 0;
                if (
                    resumePosition &&
                    bookId === resumePosition.bookId &&
                    chapterLabel === resumePosition.chapter
                ) {
                    firstVerseIndex = await page.evaluate(verse => {
                        const select = document.querySelectorAll('select')[2];
                        return Array.from(select.options).findIndex(
                            option => option.textContent.trim() === verse
                        );
                    }, resumePosition.verse);
                    if (firstVerseIndex < 0) {
                        throw new Error(
                            `Versículo de retomada ${bookId}:${resumePosition.chapter}:${resumePosition.verse} não encontrado.`
                        );
                    }
                }

                const verseLimit = Math.min(
                    verseCount,
                    firstVerseIndex + maxVerses
                );
                for (let verseIndex = firstVerseIndex; verseIndex < verseLimit; verseIndex++) {
                    await setSelect(2, verseIndex);
                    await waitForSelection(bookIndex, chapterIndex, verseIndex);
                    const data = await extractVerse();
                    const referenceLabel = `${bookId}:${chapterIndex + 1}:${verseIndex + 1}`;
                    if (!data.expressions.length) {
                        throw new Error(`Nenhuma expressão encontrada no versículo ${referenceLabel}.`);
                    }
                    if (!/^\d+$/.test(data.capitulo) || !/^\d+$/.test(data.verso)) {
                        throw new Error(
                            `Referência inválida no versículo ${referenceLabel}: ${data.capitulo}:${data.verso}`
                        );
                    }

                    const verseRows = [];
                    let indExpr = 1;

                    for (const expression of data.expressions) {
                        const length = Math.max(expression.portWords.length, expression.originalWords.length);
                        for (let i = 0; i < length; i++) {
                            const originalWord = expression.originalWords[i];
                            const forma = cleanTsvField(originalWord?.forma || '');
                            const strong = cleanTsvField(originalWord?.strong || '');
                            if (forma && !strongPattern.test(strong)) {
                                throw new Error(
                                    `Strong inválido (${strong || 'ausente'}) para "${forma}" no versículo ${referenceLabel}.`
                                );
                            }
                            verseRows.push({
                                sq_livro: bookId,
                                capitulo: data.capitulo,
                                verso: data.verso,
                                ind_expr: indExpr++,
                                forma_hbr: block === 'hebraico' ? forma : '',
                                strong_hbr: block === 'hebraico' ? strong : '',
                                grego: block === 'grego' ? forma : '',
                                strong_grg: block === 'grego' ? strong : '',
                                port: cleanTsvField(expression.portWords[i] || ''),
                                punct: ''
                            });
                        }
                    }

                    const firstForm = block === 'hebraico' ? verseRows[0]?.forma_hbr : verseRows[0]?.grego;
                    if (!firstForm) {
                        throw new Error(
                            `O versículo ${referenceLabel} começa sem âncora original; gerar essa linha quebraria o alinhamento.`
                        );
                    }

                    let existingRowCount = 0;
                    if (
                        resumePosition &&
                        bookId === resumePosition.bookId &&
                        data.capitulo === resumePosition.chapter &&
                        data.verso === resumePosition.verse
                    ) {
                        if (resumeRows.length > verseRows.length) {
                            throw new Error(
                                `O versículo ${bookId}:${data.capitulo}:${data.verso} tem mais linhas no TSV do que na extração atual.`
                            );
                        }
                        const comparableColumns = [
                            0, 1, 2, 3, originalWordColumn, strongColumn, 8
                        ];
                        for (let rowIndex = 0; rowIndex < resumeRows.length; rowIndex++) {
                            const expected = rowColumns(verseRows[rowIndex]);
                            const mismatchedColumn = comparableColumns.find(
                                column => resumeRows[rowIndex][column] !== String(expected[column])
                            );
                            if (mismatchedColumn !== undefined) {
                                throw new Error(
                                    `Os dados existentes divergem da extração em ${bookId}:${data.capitulo}:${data.verso}, linha ${rowIndex + 1}, coluna ${mismatchedColumn + 1}; não foi possível retomar com segurança.`
                                );
                            }
                        }
                        existingRowCount = resumeRows.length;
                        console.log(
                            `Retomada em ${bookId}:${data.capitulo}:${data.verso}, após a linha ${resumeRows[resumeRows.length - 1]?.[3] || 0}`
                        );
                        resumePosition = null;
                        resumeRows = [];
                    }

                    const rowsToWrite = verseRows.slice(existingRowCount);
                    if (rowsToWrite.length) {
                        fs.appendFileSync(outputPath, serializeRows(rowsToWrite), 'utf8');
                        totalRows += rowsToWrite.length;
                    }

                    console.log(
                        `Gravado ${data.sqLivro}:${data.capitulo}:${data.verso} com ${rowsToWrite.length} linhas`
                    );
                }
            }
        }

        console.log(`Extraídas ${totalRows} linhas do bloco ${block}`);
        console.log(outputPath);
    } finally {
        if (browser) {
            try {
                await browser.close();
            } catch (closeError) {
                console.error(`Aviso ao fechar o navegador: ${closeError.message}`);
            }
        }
        if (lockDescriptor !== undefined) {
            try {
                fs.closeSync(lockDescriptor);
            } catch (_) {}
        }
        try {
            fs.unlinkSync(lockPath);
        } catch (_) {}
    }
})().catch(error => {
    console.error(error.stack || error.message);
    process.exitCode = 1;
});
