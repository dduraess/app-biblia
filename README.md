# Texto & Palavra

Aplicação Flask para navegar pela Bíblia ARA, consultar versos em hebraico/grego e visualizar morfologia e referências Strong.

## Executar

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
flask --app app run
```

Abra <http://127.0.0.1:5000>. As bases SQLite originais devem permanecer em `db/` e são sempre abertas em modo somente leitura (`mode=ro`), nunca modificadas. Para depuração local, use `flask --app app run --debug` apenas em ambiente de desenvolvimento (não exponha o debugger na rede). Executar `python app.py` sobe o servidor sem `debug` por padrão.

## Testes

```bash
python -m unittest discover -v
```

Os testes de interface e camada de dados exigem apenas `requirements.txt`. Os testes que exercitam tensores e treinamento usam `numpy`/`torch` e são pulados automaticamente se essas bibliotecas opcionais não estiverem instaladas; a inferência ONNX real exige `onnxruntime`.

## Alinhamento, tradução e inferência ONNX (opcional)

As dependências completas de treinamento e inferência estão em `requirements-ml.txt` (inclui `torch`, `numpy`, `onnx` e `onnxruntime`):

```bash
pip install -r requirements-ml.txt

# Inspeciona a cobertura do corpus sem importar/executar o modelo:
python train_hebrew_translation.py --inspect-data

# Treina por fase (salva checkpoint incrementalmente e exporta ONNX):
python train_hebrew_translation.py --phase seed
python train_hebrew_translation.py --phase full

# Para testes curtos:
python train_hebrew_translation.py --phase full --max-increments 10 --output-dir /tmp/alinhamento
```

Os artefatos padrão ficam em `artifacts/hebrew_translation/` (`training_checkpoint.pt`, `hebrew_translation.onnx` e `hebrew_translation.json`). O checkpoint é retomado na mesma versão de formato e vocabulário; o treinamento reverso (hebraico → português) também alimenta a memória de replay com exemplos reversos. A exportação ONNX grava arquivos temporários no mesmo diretório e só então os move para os nomes finais, evitando que uma falha durante a exportação sobrescreva um modelo ou metadados válidos com conteúdo parcial.

## Extração do interlinear (JavaScript)

Requer Node.js `>=22.12.0` (exigido pelo Puppeteer 26):

```bash
npm ci
npm run extract:hebraico   # equivalente a: node extrair_port_interlinear.js hebraico
npm run extract:grego      # equivalente a: node extrair_port_interlinear.js grego
```

Variáveis de ambiente suportadas:
- `OUTPUT_PATH`: caminho do TSV de saída (padrão: `db/alinha_ara.tsv`).
- `LAST_BOOK_INDEX`: índice base 0 do último livro do bloco a extrair (AT: `0` a `38`; NT: `39` a `65`).
- `MAX_CHAPTERS` e `MAX_VERSES`: inteiros positivos para limitar o número de capítulos/versículos extraídos a partir do ponto de retomada, útil em testes e extrações parciais (capítulos e versículos subsequentes continuam disponíveis para retomadas seguintes).

A retomada é feita a partir do último versículo gravado no TSV para aquele bloco (livros 1–39 para `hebraico`, 40–66 para `grego`): o script reextrai esse versículo, confere linha a linha se as linhas já gravadas coincidem com o prefixo da extração atual e grava apenas as linhas que faltam. Se a última linha do arquivo não terminar com quebra de linha, ela é descartada antes de retomar. Se as linhas existentes divergirem da extração atual (ex.: versículo incompleto por mudança de extração ou execução interrompida em outro ponto), o script aborta com erro em vez de misturar dados.

O script usa lockfile (`<saida>.lock`) para impedir gravações simultâneas no mesmo TSV e valida colunas (10 colunas), referências numéricas, pares forma/Strong (`H...` ou `G...`) e a presença de âncora original no início de cada versículo antes de gravar.

**Coluna `punct`:** o scraper grava novas linhas apenas com a coluna do idioma do bloco executado e deixa `punct` vazio. No `db/alinha_ara.tsv` atual, `punct` foi preenchida por pós-processamento com de/para a partir do texto de `db/ARA.sqlite` (tabela `verse`), anexando a pontuação que segue cada palavra alinhada sem duplicar a pontuação já presente em `port`. Na exibição, `bible_data._alignment_indexes()` já concatena cada token como `port + punct` (em `group["port"]`) e `templates/verse.html` junta os tokens do grupo com espaço (`group.port|join(' ')`). Se o TSV for reextraído ou estendido pelo scraper, as linhas novas voltam com `punct` vazio até novo pós-processamento (a retomada não é afetada, pois compara apenas as colunas `0,1,2,3,originalWord,strong,port`). Para repovoar outro idioma em linhas já existentes, é necessário um processo de mesclagem externo.

**Colunas `grego` e `strong_grg` no AT:** no `db/alinha_ara.tsv` atual, as colunas `grego`/`strong_grg` das linhas âncora dos livros 1–39 foram preenchidas por pós-processamento usando a equivalência com os agrupamentos de `port` dos livros 40–66 (NT), sempre em par. O preenchimento tenta primeiro o grupo normalizado de `port` (NFC, minúsculas, sem pontuação nas bordas) e, quando não há correspondência, escolhe uma âncora `port` por classe de palavra (substantivo > adjetivo > numeral > verbo > advérbio > pronome > artigo > preposição; auxiliares, conjunções, partículas e interjeições ficam como último recurso) e consulta o mapa de equivalência do NT pela forma/lema. Valores `grego` multi-palavra do NT (17 pares, como `εἰ μή`/`G1508`) não são transferidos, para manter `grego` como lema/entrada atômica. Linhas de continuação sem âncora hebraica permanecem vazias; grupos sem `port` ou sem correspondência segura na categoria escolhida também ficam vazios (189.671 grupos preenchidos; 35.694 sem preenchimento, dos quais 1.244 sem `port`). É uma equivalência lexical heurística mediada pelo português, não um alinhamento contextual direto com a LXX; o estudo do AT na aplicação continua usando `forma_hbr`/`strong_hbr`.

## Funcionalidades

- Navegação por testamento, livro, capítulo e versículo, usando `ARA.sqlite`.
- Busca por referência (`João 3:16`) e por texto em português: a busca textual ignora caixa e acentos, trata `%` e `_` literalmente e usa `ARA.sqlite` como fonte.
- Estudo do Antigo Testamento alinhado por palavra hebraica a partir de `db/alinha_ara.tsv`, agrupando os segmentos `port`/`punct` alinhados com o hebraico. Quando o grupo tem `grego`/`strong_grg` na TSV, a palavra correspondente é buscada em `db/lxx.db` (por Strong grego ou lema/forma normalizados, preservando a ordem do versículo) e exibida abaixo do português, na ordem hebraico → português → grego. O quadro separado `GREGO SEPTUAGINTA · LXX` permanece quando faltam palavras da LXX sem correspondência e é ocultado quando todo o versículo grego foi alinhado nos grupos. Os grupos não quebram linha internamente: o fluxo quebra apenas na largura da página. Versículos sem alinhamento na TSV mantêm o hebraico OSHB e seus Strong continuam consultáveis na concordância hebraica.
- Estudo do Novo Testamento alinhado por palavra grega usando `grego` e `strong_grg` da TSV, agrupado com o português `port` mais `punct`.
- Consulta da Septuaginta LXX, da morfologia Strong e da concordância cruzada LXX/GNT.
- Nas concordâncias hebraica (`hebrew`) e NT Strong (`nt-strong`), `port_text` exibe o versículo completo de `ARA.sqlite` (a TSV pode omitir palavras finais de alguns versículos e é usada apenas para os agrupamentos e contagens Strong). Na concordância LXX, o quadro aninhado de Strong NT lista as ocorrências de `strong_grg` e o texto ARA correspondente, com totais por versículo, capítulo, livro e geral.
- Complemento dos Strong da LXX pelo lema, pela forma validada no XML SBLGNT e pelo léxico grego TBESG.

### Mapeamento da LXX (`lxx.db`)

Para não alterar `lxx.db` (que não tem índices em `chapter_nr`/`verse_nr`), o acesso a versículos e a concordância usam um índice em memória construído sob demanda, lendo `JudgB` para Juízes e `JoshB` para Josué (sem concatenar edições paralelas `JudgA`/`JoshA`, que duplicavam ou misturavam textos). `2Esdr` capítulos 1–10 mapeiam para Esdras e capítulos 11–23 para Neemias (deslocamento de capítulo de 10).

Limitações textuais conhecidas: a numeração dos Salmos na LXX difere da hebraica/ARA (por exemplo, o Salmo 9 da LXX combina os Salmos 9 e 10 hebraicos, deslocando capítulos seguintes, e há salmos adicionais como o 151), e Ester grego contém acréscimos com versículos alfanuméricos (`1a`–`1s`, etc.) e deslocamentos de numeração. Esses casos não são reenumerados automaticamente; referências sem equivalência exata na ARA aparecem marcadas com `!` na concordância. Versículos com sufixo alfabético preservam sua ordenação natural (`35` antes de `35a`).

As correspondências entre traduções são feitas no nível de capítulo e versículo, não como alinhamento lexical palavra a palavra. A aplicação lê o XML de palavras, lemas, códigos morfológicos e Strong da tabela `bible` em `db/sbl.db`, quando disponível; caso contrário, usa `db/gnt.db` apenas se os metadados identificarem o texto como SBLGNT. O Strong XML só é aproveitado se tiver cinco dígitos, corresponder a um `number` grego existente em `strongs.sqlite` e for único para a forma encontrada. Nenhuma base original é alterada.

O léxico [TBESG](https://github.com/STEPBible/STEPBible-Data) é lido sob demanda de `../STEPBible-Data/Lexicons/TBESG - Translators Brief lexicon of Extended Strongs for Greek - STEPBible.org CC BY.txt`; defina `TBESG_LEXICON_PATH` para usar outro local. A aplicação normaliza acentos e caixa, tokeniza os lemas gregos e considera a ordem dos componentes em compostos. Usa `eStrong` para manter compatibilidade com Strong: na LXX, consulta o lema após as correspondências existentes; no GNT, usa o código Strong do XML e, quando ausente, o par lemma–Strong da LXX normalizado e tokenizado, somente se houver um candidato único. A transliteração, o gloss e a definição TBESG complementam os dados de `strongs.sqlite`. Se o arquivo não estiver disponível, a aplicação registra um aviso e mantém os mapeamentos anteriores.

Os tooltips Strong exibem também a transliteração (`xlit`) e a pronúncia (`pronounce`) da entrada correspondente em `strongs.sqlite`.

No estudo do versículo, clicar em uma palavra grega abre a concordância no outro corpus: palavras LXX pesquisam o GNT e palavras GNT pesquisam a LXX pelo mesmo Strong. Cada versículo aparece uma vez, com todas as ocorrências correspondentes destacadas em vermelho, a contagem por versículo e subtotais por capítulo e livro. O número do versículo é um link para seu estudo quando existe referência correspondente na ARA; o tooltip do link exibe o texto em português. Referências sem equivalência aparecem marcadas com `!` e explicadas no rodapé do quadro.
