from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from translation_data import TrainingExample, TRANSLATIONS

try:
    import torch
    import train_hebrew_translation as trainer
    HAS_TORCH = True
except ModuleNotFoundError:
    HAS_TORCH = False


class FakeCorpus:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def vocabulary(self):
        return ["<pad>", "<bos>", "<eos>", "<unk>", "P", "T", "H", "E"]

    def seed_examples(self):
        return (
            [
                TrainingExample(name, 1, 1, 1, f"PT seed {name}", f"HE seed {name}")
                for name in TRANSLATIONS
            ],
            0,
        )

    def chapters(self, book_id):
        return [1, 2] if book_id == 1 else []

    def chapter_examples(self, book_id, chapter, verses=None):
        return (
            [
                TrainingExample(
                    name, book_id, chapter, 1, f"PT {chapter} {name}", f"HE {chapter} {name}"
                )
                for name in TRANSLATIONS
            ],
            0,
        )


def is_reverse_example(example):
    return example.source.startswith("HE") and example.target.startswith("PT")


@unittest.skipUnless(HAS_TORCH, "torch não instalado; instale requirements-ml.txt")
class TrainingPipelineRegressionTests(unittest.TestCase):
    def test_reverse_phase_updates_replay_with_reverse_examples(self):
        real_update = trainer._update_replay
        with tempfile.TemporaryDirectory() as tmpdir, redirect_stdout(io.StringIO()):
            with (
                patch.object(trainer, "VerseCorpus", return_value=FakeCorpus()),
                patch.object(trainer, "_train_increment", return_value=0.0),
                patch.object(trainer, "_save_checkpoint"),
                patch.object(trainer, "_export_onnx"),
                patch.object(trainer, "_update_replay", wraps=real_update) as update_spy,
            ):
                trainer.train("full", Path(tmpdir))

        # 3 forward seed + 3 reverse seed + 2 forward chapters + 2 reverse chapters
        self.assertEqual(update_spy.call_count, 10)
        updates = [call.args[1] for call in update_spy.call_args_list]

        for reverse_seed_update in updates[3:6]:
            self.assertEqual(len(reverse_seed_update), 1)
            self.assertTrue(all(is_reverse_example(e) for e in reverse_seed_update))

        for chapter_update in updates[6:8]:
            self.assertTrue(all(not is_reverse_example(e) for e in chapter_update))

        for chapter_update in updates[8:10]:
            self.assertEqual(len(chapter_update), 3)
            self.assertTrue(all(is_reverse_example(e) for e in chapter_update))

    def test_legacy_checkpoint_version_1_is_rejected_with_clear_error(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            output_dir = Path(tmpdir)
            (output_dir / "training_checkpoint.pt").write_bytes(b"placeholder")
            with (
                patch.object(trainer, "VerseCorpus", return_value=FakeCorpus()),
                patch("torch.load", return_value={"checkpoint_version": 1}),
            ):
                with self.assertRaisesRegex(ValueError, "formato do checkpoint"):
                    trainer.train("seed", output_dir)

    def test_failed_onnx_export_preserves_existing_artifacts_and_live_model(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            output_dir = Path(tmpdir)
            model_path = output_dir / "hebrew_translation.onnx"
            metadata_path = output_dir / "hebrew_translation.json"
            model_path.write_bytes(b"previous-onnx")
            metadata_path.write_text('{"previous": true}\n', encoding="utf-8")

            model = torch.nn.Linear(4, 4)
            model.train()

            def broken_export(_model, _args, target_path, **_kwargs):
                Path(target_path).write_bytes(b"partial-corrupt")
                raise RuntimeError("simulated export failure")

            vocabulary = ["<pad>", "<bos>", "<eos>", "<unk>", "x"]
            with patch("torch.onnx.export", side_effect=broken_export):
                with self.assertRaisesRegex(RuntimeError, "simulated export failure"):
                    trainer._export_onnx(model, vocabulary, output_dir)

            self.assertEqual(model_path.read_bytes(), b"previous-onnx")
            self.assertEqual(metadata_path.read_text(encoding="utf-8"), '{"previous": true}\n')
            self.assertEqual(
                sorted(path.name for path in output_dir.iterdir()),
                ["hebrew_translation.json", "hebrew_translation.onnx"],
            )
            self.assertTrue(model.training)

    def test_successful_onnx_export_writes_matching_pair_atomically(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            output_dir = Path(tmpdir)
            model = torch.nn.Linear(4, 4)
            model.train()

            def fake_export(exported_model, _args, target_path, **_kwargs):
                self.assertIsNot(exported_model, model)
                self.assertFalse(exported_model.training)
                Path(target_path).write_bytes(b"complete-onnx")

            vocabulary = ["<pad>", "<bos>", "<eos>", "<unk>", "y"]
            with patch("torch.onnx.export", side_effect=fake_export):
                trainer._export_onnx(model, vocabulary, output_dir)

            self.assertEqual(
                (output_dir / "hebrew_translation.onnx").read_bytes(), b"complete-onnx"
            )
            metadata = json.loads(
                (output_dir / "hebrew_translation.json").read_text(encoding="utf-8")
            )
            self.assertEqual(metadata["vocabulary"], vocabulary)
            self.assertTrue(model.training)
            self.assertEqual(len(list(output_dir.iterdir())), 2)


if __name__ == "__main__":
    unittest.main()
