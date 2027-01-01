import json
from functools import lru_cache
from pathlib import Path
import re
import unicodedata

import numpy as np


ARTIFACT_DIR = Path(__file__).resolve().parent / "artifacts" / "hebrew_translation"
MODEL_PATH = ARTIFACT_DIR / "hebrew_translation.onnx"
METADATA_PATH = ARTIFACT_DIR / "hebrew_translation.json"
# Regularize diffuse attention by order, while allowing strong many-to-one alignments.
ORDER_PENALTY = 0.03
REPEAT_PENALTY = 0.2
MAX_GENERATED_CHARACTERS = 256
PORTUGUESE_FUNCTION_WORDS = frozenset(
    "a ante apos ate com contra de desde em entre para perante por sem sob sobre tras "
    "o os as um uma uns umas ao aos do da dos das no na nos nas pelo pela pelos pelas "
    "e ou mas nem".split()
)


@lru_cache(maxsize=1)
def _load_runtime():
    try:
        import onnxruntime as ort
    except ImportError as error:
        raise RuntimeError(
            "Instale as dependências de inferência com `pip install -r requirements-ml.txt`."
        ) from error
    if not MODEL_PATH.is_file() or not METADATA_PATH.is_file():
        raise FileNotFoundError(
            "Modelo de alinhamento não encontrado em artifacts/hebrew_translation."
        )
    metadata = json.loads(METADATA_PATH.read_text(encoding="utf-8"))
    special_tokens = metadata.get("special_tokens", [])
    vocabulary = metadata.get("vocabulary", [])
    if (
        not vocabulary
        or vocabulary[: len(special_tokens)] != special_tokens
        or len(set(vocabulary)) != len(vocabulary)
    ):
        raise RuntimeError("Metadados do modelo inválidos: vocabulário inconsistente.")
    session = ort.InferenceSession(
        str(MODEL_PATH),
        providers=["CPUExecutionProvider"],
    )
    logits_output = next(
        (item for item in session.get_outputs() if item.name == "logits"),
        None,
    )
    if logits_output is not None and logits_output.shape:
        last_dim = logits_output.shape[-1]
        if isinstance(last_dim, int) and last_dim != len(vocabulary):
            raise RuntimeError(
                "O modelo ONNX e o vocabulário dos metadados não correspondem."
            )
    return metadata, session


def group_portuguese_words(source_text):
    cleaned_text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]", " ", source_text)
    tokens = [
        (match.group(), match.start(), match.end())
        for match in re.finditer(r"\S+", cleaned_text)
    ]
    groups = []
    pending = []
    for token, start, end in tokens:
        normalized = "".join(
            character
            for character in unicodedata.normalize("NFD", token.casefold())
            if unicodedata.category(character) != "Mn"
        ).strip(".,;:!?()[]{}\"“”‘’")
        is_function_word = normalized in PORTUGUESE_FUNCTION_WORDS
        if pending or is_function_word:
            pending.append((token, start, end))
            if not is_function_word:
                groups.append(pending)
                pending = []
        else:
            groups.append([(token, start, end)])
    if pending:
        groups.append(pending)
    return [
        {
            "portuguese": " ".join(token for token, _, _ in group),
            "span": (group[0][1], group[-1][2]),
        }
        for group in groups
    ]


def align_by_attention(source_text, hebrew_words, attention):
    source_groups = group_portuguese_words(source_text)
    forms = [word["form"] for word in hebrew_words if word["form"]]
    target_text = " ".join(forms)
    if not source_groups or not forms:
        return []
    try:
        attention = np.asarray(attention)
    except ValueError as error:
        raise ValueError(
            "A matriz de atenção não corresponde ao texto tokenizado."
        ) from error
    if (
        attention.ndim != 2
        or attention.shape[0] < len(target_text)
        or attention.shape[1] < len(source_text) + 2
    ):
        raise ValueError("A matriz de atenção não corresponde ao texto tokenizado.")

    source_spans = [group["span"] for group in source_groups]
    columns = [
        {"portuguese": group["portuguese"], "hebrew": []}
        for group in source_groups
    ]
    word_scores = []
    target_offset = 0
    for word in hebrew_words:
        form = word["form"]
        if not form:
            continue
        scores = [0.0] * len(source_groups)
        for target_index in range(target_offset, target_offset + len(form)):
            row = attention[target_index]
            for source_index, (start, end) in enumerate(source_spans):
                scores[source_index] += sum(row[start + 1 : end + 1])
        total_score = sum(scores)
        if total_score:
            scores = [score / total_score for score in scores]
        word_scores.append(scores)
        target_offset += len(form) + 1

    aligned_words = [word for word in hebrew_words if word["form"]]
    source_count = len(source_groups)
    target_count = len(aligned_words)
    adjusted_scores = []
    for target_index, scores in enumerate(word_scores):
        expected_source = (
            target_index * (source_count - 1) / max(1, target_count - 1)
        )
        adjusted_scores.append([
            score - ORDER_PENALTY * abs(source_index - expected_source)
            for source_index, score in enumerate(scores)
        ])

    best_scores = adjusted_scores[0]
    backpointers = []
    for scores in adjusted_scores[1:]:
        current_scores = []
        current_backpointers = []
        for source_index, score in enumerate(scores):
            previous_scores = [
                previous_score
                - (REPEAT_PENALTY if previous_index == source_index else 0)
                for previous_index, previous_score in enumerate(best_scores[: source_index + 1])
            ]
            previous_index = max(
                range(len(previous_scores)),
                key=previous_scores.__getitem__,
            )
            current_scores.append(previous_scores[previous_index] + score)
            current_backpointers.append(previous_index)
        best_scores = current_scores
        backpointers.append(current_backpointers)

    source_index = max(range(len(best_scores)), key=best_scores.__getitem__)
    assignments = [source_index]
    for previous_indices in reversed(backpointers):
        source_index = previous_indices[source_index]
        assignments.append(source_index)
    assignments.reverse()
    for word, source_index in zip(aligned_words, assignments):
        columns[source_index]["hebrew"].append(word)
    return columns


def align_verse(source_text, hebrew_words):
    if not hebrew_words:
        return []
    metadata, session = _load_runtime()
    vocabulary = {
        character: index
        for index, character in enumerate(metadata["vocabulary"])
    }
    special_tokens = metadata["special_tokens"]
    bos_id = special_tokens.index("<bos>")
    eos_id = special_tokens.index("<eos>")
    unknown_id = special_tokens.index("<unk>")
    target_text = " ".join(
        word["form"] for word in hebrew_words if word["form"]
    )
    if not target_text:
        return []

    source_tokens = [
        bos_id,
        *(vocabulary.get(character, unknown_id) for character in source_text),
        eos_id,
    ]
    decoder_tokens = [
        bos_id,
        *(vocabulary.get(character, unknown_id) for character in target_text),
    ]
    attention = session.run(
        ["attention"],
        {
            "source_tokens": np.asarray([source_tokens], dtype=np.int64),
            "decoder_tokens": np.asarray([decoder_tokens], dtype=np.int64),
        },
    )[0][0]
    return align_by_attention(source_text, hebrew_words, attention)


def translate_hebrew_to_portuguese(source_text):
    if not source_text:
        return ""
    metadata, session = _load_runtime()
    vocabulary = {
        character: index
        for index, character in enumerate(metadata["vocabulary"])
    }
    special_tokens = metadata["special_tokens"]
    bos_id = special_tokens.index("<bos>")
    eos_id = special_tokens.index("<eos>")
    blocked_ids = [
        special_tokens.index(token)
        for token in ("<pad>", "<bos>", "<unk>")
    ]
    unknown_id = special_tokens.index("<unk>")
    source_tokens = [
        bos_id,
        *(vocabulary.get(character, unknown_id) for character in source_text),
        eos_id,
    ]
    decoder_tokens = [bos_id]
    generated = []
    max_steps = min(MAX_GENERATED_CHARACTERS, max(64, len(source_text) * 3))
    for _ in range(max_steps):
        logits = session.run(
            ["logits"],
            {
                "source_tokens": np.asarray([source_tokens], dtype=np.int64),
                "decoder_tokens": np.asarray([decoder_tokens], dtype=np.int64),
            },
        )[0][0, -1].copy()
        logits[blocked_ids] = -np.inf
        next_token = int(np.argmax(logits))
        if not 0 <= next_token < len(metadata["vocabulary"]):
            raise RuntimeError(
                "O modelo ONNX retornou um índice fora do vocabulário."
            )
        if next_token == eos_id:
            break
        decoder_tokens.append(next_token)
        generated.append(metadata["vocabulary"][next_token])
    else:
        generated.append("…")
    return "".join(generated).strip()
