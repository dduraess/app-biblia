# Texto & Palavra

Aplicação Flask para navegar pela Bíblia ARA, consultar versos em hebraico/greco e visualizar morfologia e referências Strong.

## Executar

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
flask --app app run --debug
```

Abra <http://127.0.0.1:5000>. As bases SQLite originais devem permanecer em `db/`.

## Funcionalidades

- Navegação por testamento, livro, capítulo e versículo, usando `ARA.sqlite`.
- Busca por referência (`João 3:16`) e por texto em português.
- Estudo do Antigo Testamento alinhado por palavra hebraica a partir de `db/alinha_ara.tsv`, agrupando o português ARA com o hebraico; a LXX fica em um quadro separado. Versículos sem alinhamento na TSV mantêm o hebraico OSHB.
- Estudo do Novo Testamento alinhado por palavra grega usando `grego` e `strong_grg` da TSV, agrupado com o português `port` mais `punct`.
- Consulta da Septuaginta LXX, da morfologia Strong e da concordância cruzada LXX/GNT.
- Ao consultar a concordância LXX, o quadro aninhado de Strong NT lista as ocorrências de `strong_grg` e o texto português recomposto da TSV, com totais por versículo, capítulo, livro e geral.
- Complemento dos Strong da LXX pelo lema, pela forma validada no XML SBLGNT e pelo léxico grego TBESG.
- Busca por expressões hebraicas contíguas com no mínimo duas palavras, comparando o versículo correspondente em LXX e ARA.

As correspondências entre traduções são feitas no nível de capítulo e versículo, não como alinhamento lexical palavra a palavra. A aplicação lê o XML de palavras, lemas, códigos morfológicos e Strong da tabela `bible` em `db/sbl.db`, quando disponível; caso contrário, usa `db/gnt.db` apenas se os metadados identificarem o texto como SBLGNT. O Strong XML só é aproveitado se tiver cinco dígitos, corresponder a um `number` grego existente em `strongs.sqlite` e for único para a forma encontrada. Nenhuma base original é alterada.

O léxico [TBESG](https://github.com/STEPBible/STEPBible-Data) é lido sob demanda de `../STEPBible-Data/Lexicons/TBESG - Translators Brief lexicon of Extended Strongs for Greek - STEPBible.org CC BY.txt`; defina `TBESG_LEXICON_PATH` para usar outro local. A aplicação normaliza acentos e caixa, tokeniza os lemas gregos e considera a ordem dos componentes em compostos. Usa `eStrong` para manter compatibilidade com Strong: na LXX, consulta o lema após as correspondências existentes; no GNT, usa o código Strong do XML e, quando ausente, o par lemma–Strong da LXX normalizado e tokenizado, somente se houver um candidato único. A transliteração, o gloss e a definição TBESG complementam os dados de `strongs.sqlite`. Se o arquivo não estiver disponível, a aplicação registra um aviso e mantém os mapeamentos anteriores.

Os tooltips Strong exibem também a transliteração (`xlit`) e a pronúncia (`pronounce`) da entrada correspondente em `strongs.sqlite`.

No estudo do versículo, clicar em uma palavra grega abre a concordância no outro corpus: palavras LXX pesquisam o GNT e palavras GNT pesquisam a LXX pelo mesmo Strong. Cada versículo aparece uma vez, com todas as ocorrências correspondentes destacadas em vermelho, a contagem por versículo e subtotais por capítulo e livro. O número do versículo é um link para seu estudo quando existe referência correspondente na ARA; o tooltip do link exibe o texto em português. Referências sem equivalência aparecem marcadas com `!` e explicadas no rodapé do quadro.
