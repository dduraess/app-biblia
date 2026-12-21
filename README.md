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
- Consulta do hebraico OSHB, da Septuaginta LXX e da morfologia do dicionário Strong.
- Complemento incremental dos Strong da LXX pelo lema e, quando não há correspondência, pela forma grega validada no XML SBLGNT.
- Busca por expressões hebraicas contíguas com no mínimo duas palavras, comparando o versículo correspondente em LXX e ARA.

As correspondências entre traduções são feitas no nível de capítulo e versículo, não como alinhamento lexical palavra a palavra. A aplicação lê o XML de palavras, lemas, códigos morfológicos e Strong da tabela `bible` em `db/sbl.db`, quando disponível; caso contrário, usa `db/gnt.db` apenas se os metadados identificarem o texto como SBLGNT. O Strong XML só é aproveitado se tiver cinco dígitos, corresponder a um `number` grego existente em `strongs.sqlite` e for único para a forma encontrada. Nenhuma base original é alterada.
