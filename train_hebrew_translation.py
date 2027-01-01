import argparse
import copy
import json
import math
from pathlib import Path
import random
import tempfile

from translation_data import (
    BOS_ID,
    EOS_ID,
    PAD_ID,
    SPECIAL_TOKENS,
    TRANSLATIONS,
    TrainingExample,
    VerseCorpus,
)


HIDDEN_SIZE = 64
BATCH_SIZE = 16
LEARNING_RATE = 0.001
REPLAY_CAPACITY = 512
REPLAY_PER_INCREMENT = 24
CHECKPOINT_VERSION = 2
DEFAULT_OUTPUT_DIR = Path(__file__).resolve().parent / "artifacts" / "hebrew_translation"


def _torch():
    try:
        import torch
    except ImportError as error:
        raise RuntimeError(
            "Instale as dependências de treinamento com `pip install -r requirements-ml.txt`."
        ) from error
    return torch


def _model_type():
    torch = _torch()
    from torch import nn

    class AttentiveGRU(nn.Module):
        def __init__(self, vocabulary_size, hidden_size=HIDDEN_SIZE):
            super().__init__()
            self.hidden_size = hidden_size
            self.embedding = nn.Embedding(vocabulary_size, hidden_size, padding_idx=PAD_ID)
            self.encoder = nn.GRU(hidden_size, hidden_size, batch_first=True)
            self.decoder = nn.GRU(hidden_size, hidden_size, batch_first=True)
            self.output = nn.Linear(hidden_size * 2, vocabulary_size)

        def forward(self, source_tokens, decoder_tokens):
            source_mask = source_tokens.ne(PAD_ID)
            initial_hidden = self.embedding.weight.new_zeros(
                (1, source_tokens.size(0), self.hidden_size)
            )
            source_states, hidden = self.encoder(
                self.embedding(source_tokens), initial_hidden
            )
            decoder_states, _ = self.decoder(self.embedding(decoder_tokens), hidden)
            scores = torch.bmm(decoder_states, source_states.transpose(1, 2))
            scores = scores / math.sqrt(self.hidden_size)
            scores = scores.masked_fill(~source_mask.unsqueeze(1), -1e4)
            attention = torch.softmax(scores, dim=-1)
            context = torch.bmm(attention, source_states)
            logits = self.output(torch.cat((decoder_states, context), dim=-1))
            return logits, attention

    return AttentiveGRU


def _encode(text, character_ids):
    return [character_ids.get(character, character_ids["<unk>"]) for character in text]


def _make_batch(examples, character_ids, device):
    torch = _torch()
    from torch.nn.utils.rnn import pad_sequence

    sources = []
    targets = []
    for example in examples:
        source = [BOS_ID, *_encode(example.source, character_ids), EOS_ID]
        target = [BOS_ID, *_encode(example.target, character_ids), EOS_ID]
        sources.append(torch.tensor(source, dtype=torch.long))
        targets.append(torch.tensor(target, dtype=torch.long))
    sources = pad_sequence(sources, batch_first=True, padding_value=PAD_ID).to(device)
    targets = pad_sequence(targets, batch_first=True, padding_value=PAD_ID).to(device)
    return sources, targets[:, :-1], targets[:, 1:]


def _train_increment(model, optimizer, examples, character_ids, device, generator):
    torch = _torch()
    from torch import nn

    if not examples:
        return 0.0
    order = list(examples)
    generator.shuffle(order)
    model.train()
    class_weights = torch.ones(len(character_ids), device=device)
    class_weights[EOS_ID] = 3.0
    loss_function = nn.CrossEntropyLoss(
        weight=class_weights,
        ignore_index=PAD_ID,
    )
    total_loss = 0.0
    batches = 0
    for start in range(0, len(order), BATCH_SIZE):
        batch = order[start : start + BATCH_SIZE]
        sources, decoder_inputs, labels = _make_batch(batch, character_ids, device)
        optimizer.zero_grad(set_to_none=True)
        logits, _ = model(sources, decoder_inputs)
        loss = loss_function(logits.reshape(-1, logits.size(-1)), labels.reshape(-1))
        loss.backward()
        nn.utils.clip_grad_norm_(model.parameters(), max_norm=1.0)
        optimizer.step()
        total_loss += loss.item()
        batches += 1
    return total_loss / batches


def _update_replay(memory, examples, seen_examples, generator):
    for example in examples:
        seen_examples += 1
        if len(memory) < REPLAY_CAPACITY:
            memory.append(example)
            continue
        replacement = generator.randrange(seen_examples)
        if replacement < REPLAY_CAPACITY:
            memory[replacement] = example
    return seen_examples


def _reverse_examples(examples):
    return [
        TrainingExample(
            example.translation,
            example.book_id,
            example.chapter,
            example.verse,
            example.target,
            example.source,
        )
        for example in examples
    ]


def _save_checkpoint(
    path,
    model,
    optimizer,
    vocabulary,
    progress,
    replay_memory,
    replay_seen,
    generator,
):
    torch = _torch()

    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as handle:
        temporary_path = Path(handle.name)
    try:
        torch.save(
            {
                "model": model.state_dict(),
                "optimizer": optimizer.state_dict(),
                "vocabulary": vocabulary,
                "progress": progress,
                "hidden_size": HIDDEN_SIZE,
                "checkpoint_version": CHECKPOINT_VERSION,
                "replay_memory": [
                    example.__dict__ for example in replay_memory
                ],
                "replay_seen": replay_seen,
                "random_state": generator.getstate(),
            },
            temporary_path,
        )
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)


def _export_onnx(model, vocabulary, output_dir):
    torch = _torch()
    output_dir.mkdir(parents=True, exist_ok=True)
    model_path = output_dir / "hebrew_translation.onnx"
    vocabulary_path = output_dir / "hebrew_translation.json"
    export_model = copy.deepcopy(model).to("cpu").eval()
    sample_source = torch.tensor([[BOS_ID, EOS_ID]], dtype=torch.long)
    sample_target = torch.tensor([[BOS_ID]], dtype=torch.long)
    with tempfile.NamedTemporaryFile(
        dir=output_dir, suffix=".onnx", delete=False
    ) as model_handle:
        temporary_model_path = Path(model_handle.name)
    with tempfile.NamedTemporaryFile(
        dir=output_dir, suffix=".json", delete=False
    ) as metadata_handle:
        temporary_metadata_path = Path(metadata_handle.name)
    try:
        torch.onnx.export(
            export_model,
            (sample_source, sample_target),
            str(temporary_model_path),
            input_names=("source_tokens", "decoder_tokens"),
            output_names=("logits", "attention"),
            dynamic_axes={
                "source_tokens": {0: "batch", 1: "source_length"},
                "decoder_tokens": {0: "batch", 1: "target_length"},
                "logits": {0: "batch", 1: "target_length"},
                "attention": {
                    0: "batch",
                    1: "target_length",
                    2: "source_length",
                },
            },
            opset_version=17,
            dynamo=False,
        )
        metadata = {
            "format": "onnx",
            "architecture": "character-level attentive GRU",
            "hidden_size": HIDDEN_SIZE,
            "special_tokens": list(SPECIAL_TOKENS),
            "vocabulary": vocabulary,
            "input_names": ["source_tokens", "decoder_tokens"],
            "output_names": ["logits", "attention"],
            "decode": "autoregressive greedy; begin with <bos>, stop at <eos>",
        }
        temporary_metadata_path.write_text(
            json.dumps(metadata, ensure_ascii=False, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )
        temporary_model_path.replace(model_path)
        temporary_metadata_path.replace(vocabulary_path)
    finally:
        temporary_model_path.unlink(missing_ok=True)
        temporary_metadata_path.unlink(missing_ok=True)


def inspect_data(corpus):
    examples, unmatched = corpus.seed_examples()
    print(f"Verso inicial: {len(examples)} pares; {unmatched} pares sem correspondência hebraica.")
    total_examples = 0
    total_unmatched = 0
    chapter_count = 0
    for book_id in range(1, 40):
        for chapter in corpus.chapters(book_id):
            examples, unmatched = corpus.chapter_examples(book_id, chapter)
            total_examples += len(examples)
            total_unmatched += unmatched
            chapter_count += 1
    print(
        f"Corpus completo: {chapter_count} capítulos, {total_examples} pares "
        f"e {total_unmatched} pares tradução–versículo sem correspondência hebraica."
    )


def train(phase, output_dir, max_increments=None):
    torch = _torch()
    AttentiveGRU = _model_type()
    output_dir.mkdir(parents=True, exist_ok=True)
    checkpoint_path = output_dir / "training_checkpoint.pt"
    device = torch.device("cuda" if torch.cuda.is_available() else "cpu")
    print(f"Dispositivo: {device}")
    generator = random.Random(1729)

    with VerseCorpus() as corpus:
        vocabulary = corpus.vocabulary()
        character_ids = {character: index for index, character in enumerate(vocabulary)}
        model = AttentiveGRU(len(vocabulary)).to(device)
        optimizer = torch.optim.Adam(model.parameters(), lr=LEARNING_RATE)
        progress = {
            "seed_translation": -1,
            "last_chapter": [0, 0],
            "reverse_seed_translation": -1,
            "reverse_last_chapter": [0, 0],
        }
        replay_memory = []
        replay_seen = 0
        if checkpoint_path.exists():
            checkpoint = torch.load(checkpoint_path, map_location=device, weights_only=True)
            checkpoint_version = checkpoint.get("checkpoint_version")
            if checkpoint_version != CHECKPOINT_VERSION:
                raise ValueError(
                    "O formato do checkpoint mudou; remova training_checkpoint.pt para reiniciar."
                )
            if checkpoint["vocabulary"] != vocabulary:
                raise ValueError(
                    "O vocabulário das bases mudou desde o checkpoint; remova-o para reiniciar."
                )
            model.load_state_dict(checkpoint["model"])
            optimizer.load_state_dict(checkpoint["optimizer"])
            progress = checkpoint["progress"]
            progress.setdefault("reverse_seed_translation", -1)
            progress.setdefault("reverse_last_chapter", [0, 0])
            replay_memory = [
                TrainingExample(**example) for example in checkpoint["replay_memory"]
            ]
            replay_seen = checkpoint["replay_seen"]
            generator.setstate(checkpoint["random_state"])

        increments = 0
        seed_examples, unmatched_seed = corpus.seed_examples()
        if unmatched_seed or len(seed_examples) != len(TRANSLATIONS):
            raise ValueError(
                "Não foi possível alinhar Gênesis 1:1 nas três traduções portuguesas."
            )
        for translation_index, translation in enumerate(TRANSLATIONS):
            if translation_index <= progress["seed_translation"]:
                continue
            example = next(item for item in seed_examples if item.translation == translation)
            loss = _train_increment(
                model, optimizer, [example], character_ids, device, generator
            )
            replay_seen = _update_replay(
                replay_memory, [example], replay_seen, generator
            )
            progress["seed_translation"] = translation_index
            _save_checkpoint(
                checkpoint_path,
                model,
                optimizer,
                vocabulary,
                progress,
                replay_memory,
                replay_seen,
                generator,
            )
            increments += 1
            print(f"Incremento inicial {translation}: loss={loss:.4f}")
            if max_increments is not None and increments >= max_increments:
                _export_onnx(model, vocabulary, output_dir)
                return

        for translation_index, translation in enumerate(TRANSLATIONS):
            if translation_index <= progress["reverse_seed_translation"]:
                continue
            example = next(item for item in seed_examples if item.translation == translation)
            reverse_example = _reverse_examples([example])[0]
            loss = _train_increment(
                model,
                optimizer,
                [example, reverse_example],
                character_ids,
                device,
                generator,
            )
            replay_seen = _update_replay(
                replay_memory, [reverse_example], replay_seen, generator
            )
            progress["reverse_seed_translation"] = translation_index
            _save_checkpoint(
                checkpoint_path,
                model,
                optimizer,
                vocabulary,
                progress,
                replay_memory,
                replay_seen,
                generator,
            )
            increments += 1
            print(f"Incremento bidirecional inicial {translation}: loss={loss:.4f}")
            if max_increments is not None and increments >= max_increments:
                _export_onnx(model, vocabulary, output_dir)
                return

        if phase == "seed":
            _export_onnx(model, vocabulary, output_dir)
            return

        for book_id in range(1, 40):
            for chapter in corpus.chapters(book_id):
                if (book_id, chapter) <= tuple(progress["last_chapter"]):
                    continue
                examples, unmatched = corpus.chapter_examples(book_id, chapter)
                if not examples:
                    raise ValueError(
                        f"Não há pares alinhados para livro {book_id}, capítulo {chapter}."
                    )
                replay_examples = generator.sample(
                    replay_memory, min(REPLAY_PER_INCREMENT, len(replay_memory))
                )
                loss = _train_increment(
                    model,
                    optimizer,
                    [*examples, *replay_examples],
                    character_ids,
                    device,
                    generator,
                )
                replay_seen = _update_replay(
                    replay_memory, examples, replay_seen, generator
                )
                progress["last_chapter"] = [book_id, chapter]
                _save_checkpoint(
                    checkpoint_path,
                    model,
                    optimizer,
                    vocabulary,
                    progress,
                    replay_memory,
                    replay_seen,
                    generator,
                )
                increments += 1
                print(
                    f"Capítulo {book_id}:{chapter}: {len(examples)} pares, "
                    f"{unmatched} sem hebraico, loss={loss:.4f}"
                )
                if max_increments is not None and increments >= max_increments:
                    _export_onnx(model, vocabulary, output_dir)
                    return

        for book_id in range(1, 40):
            for chapter in corpus.chapters(book_id):
                if (book_id, chapter) <= tuple(progress["reverse_last_chapter"]):
                    continue
                examples, unmatched = corpus.chapter_examples(book_id, chapter)
                if not examples:
                    raise ValueError(
                        f"Não há pares alinhados para livro {book_id}, capítulo {chapter}."
                    )
                reverse_examples = _reverse_examples(examples)
                replay_examples = generator.sample(
                    replay_memory, min(REPLAY_PER_INCREMENT, len(replay_memory))
                )
                loss = _train_increment(
                    model,
                    optimizer,
                    [*reverse_examples, *replay_examples],
                    character_ids,
                    device,
                    generator,
                )
                replay_seen = _update_replay(
                    replay_memory, reverse_examples, replay_seen, generator
                )
                progress["reverse_last_chapter"] = [book_id, chapter]
                _save_checkpoint(
                    checkpoint_path,
                    model,
                    optimizer,
                    vocabulary,
                    progress,
                    replay_memory,
                    replay_seen,
                    generator,
                )
                increments += 1
                print(
                    f"Capítulo bidirecional {book_id}:{chapter}: "
                    f"{len(reverse_examples)} pares, {unmatched} sem hebraico, "
                    f"loss={loss:.4f}"
                )
                if max_increments is not None and increments >= max_increments:
                    _export_onnx(model, vocabulary, output_dir)
                    return

        _export_onnx(model, vocabulary, output_dir)


def main():
    parser = argparse.ArgumentParser(
        description="Treina incrementalmente um tradutor supervisionado bidirecional português-hebraico."
    )
    parser.add_argument(
        "--phase",
        choices=("seed", "full"),
        default="full",
        help="treina apenas Gênesis 1:1 ou continua por todos os capítulos do Antigo Testamento",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=DEFAULT_OUTPUT_DIR,
        help="diretório para checkpoint, vocabulário e modelo ONNX",
    )
    parser.add_argument(
        "--max-increments",
        type=int,
        help="limita os incrementos para testes e execução por etapas",
    )
    parser.add_argument(
        "--inspect-data",
        action="store_true",
        help="valida a cobertura do corpus sem importar ou executar o modelo",
    )
    args = parser.parse_args()
    if args.max_increments is not None and args.max_increments < 1:
        parser.error("--max-increments deve ser maior que zero.")
    if args.inspect_data:
        with VerseCorpus() as corpus:
            inspect_data(corpus)
        return
    train(args.phase, args.output_dir, args.max_increments)


if __name__ == "__main__":
    main()
