from dataclasses import dataclass


@dataclass(frozen=True)
class Livro:
    id: int
    nome: str
    referencia_id: int
    testamento: str


@dataclass(frozen=True)
class Capitulo:
    livro: Livro
    numero: int


@dataclass(frozen=True)
class Morfologia:
    codigo: str
    lema: str = ""
    strong: str = ""
    transliteracao: str = ""
    pronuncia: str = ""
    descricao: str = ""


@dataclass(frozen=True)
class Versiculo:
    livro: Livro
    capitulo: int
    numero: int
    texto: str
    palavras: tuple[dict, ...] = ()
