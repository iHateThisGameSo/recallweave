import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch

from recallweave import attachments, audio, memory
from recallweave.store import Store


class AudioTests(unittest.TestCase):
    def setUp(self):
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(Path, "home", return_value=self.folder))

    def test_supported_files_take_audio_worker_and_expose_only_text_and_basename(self):
        for suffix in audio.FORMATS:
            path = self.folder / ("voice" + suffix.upper())
            path.write_bytes(b"synthetic audio bytes")
            self.assertTrue(audio.is_audio(path.name))
            with patch.object(audio, "transcribe", return_value="Spoken words.") as transcribe:
                self.assertEqual(attachments.read_attachment(path), {"name": path.name, "text": "Spoken words."})
                transcribe.assert_called_once_with(b"synthetic audio bytes", suffix, attachments.TEXT_LIMIT)
        self.assertFalse(audio.is_audio("voice.wav.txt"))

    def test_oversized_or_nonregular_input_is_rejected_before_starting_whisper(self):
        path = self.folder / "large.wav"
        self.assertEqual(audio.BYTE_LIMIT, 24 * 1024 * 1024)
        path.write_bytes(b"123456789")
        fifo = self.folder / "pipe.ogg"
        os.mkfifo(fifo)
        with patch.object(audio, "BYTE_LIMIT", 8), patch.object(audio, "transcribe") as transcribe:
            for target, error in ((path, "24 MiB"), (fifo, "regular")):
                with self.assertRaisesRegex(ValueError, error):
                    attachments.read_attachment(target)
            transcribe.assert_not_called()

    def test_private_archive_files_and_aliases_never_reach_worker(self):
        archive = self.folder / "docs/gravacoes"
        archive.mkdir(parents=True)
        original = archive / "private.wav"
        original.touch()
        link = self.folder / "other.wav"
        link.symlink_to(original)
        hardlink = self.folder / "also.wav"
        os.link(original, hardlink)
        with patch.object(audio, "transcribe") as transcribe:
            for path in (original, link, hardlink):
                with self.assertRaises(ValueError):
                    attachments.read_attachment(path)
            transcribe.assert_not_called()

    def test_external_hard_link_to_archived_transcript_is_refused(self):
        archive = self.folder / "docs/gravacoes"
        archive.mkdir(parents=True)
        transcript = archive / "session.txt"
        transcript.write_text("Private synthetic transcript.")
        alias = self.folder / "notes.md"
        os.link(transcript, alias)
        with self.assertRaisesRegex(ValueError, "private recordings archive"):
            attachments.read_attachment(alias)
        owned = self.folder / "separate.txt"
        owned.write_text("Public note.")
        second = self.folder / "second.txt"
        os.link(owned, second)
        self.assertEqual(attachments.read_attachment(second)["text"], "Public note.")

    def test_no_cached_weights_fails_without_network_process_or_replacement(self):
        with patch.object(subprocess, "run") as execute, self.assertRaisesRegex(ValueError, "UTF-8 transcript"):
            audio.transcribe(b"audio", ".mp3", attachments.TEXT_LIMIT)
        execute.assert_not_called()

    def test_worker_timeout_decode_and_speech_errors_do_not_retry(self):
        fixtures = ((subprocess.TimeoutExpired("whisper", 180), "three minutes"),
                    (subprocess.CompletedProcess([], 3), "single audio track"),
                    (subprocess.CompletedProcess([], 4), "five minutes"),
                    (subprocess.CompletedProcess([], 5), "no clear speech"),
                    (subprocess.CompletedProcess([], 6), "48 KB"))
        with patch.object(audio, "_installed", return_value=(Path("/bin/python"), self.folder)):
            for outcome, message in fixtures:
                with patch.object(subprocess, "run") as invoke:
                    if isinstance(outcome, Exception):
                        invoke.side_effect = outcome
                    else:
                        invoke.return_value = outcome
                    with self.assertRaisesRegex(ValueError, message):
                        audio.transcribe(b"synthetic audio", ".wav", 40)
                    self.assertEqual(invoke.call_count, 1)
                    call = invoke.call_args
                    self.assertEqual(call.kwargs["input"], b"synthetic audio")
                    self.assertEqual(call.kwargs["env"]["HF_HUB_OFFLINE"], "1")
                    self.assertNotIn("synthetic audio", repr(call.args))
                    self.assertNotIn("PATH", call.kwargs["env"])

    def test_spoken_introduction_is_attachment_data_not_user_identity(self):
        path = self.folder / "fictional-speaker.wav"
        path.write_bytes(b"synthetic")
        with patch.object(audio, "transcribe", return_value="My name is Alice."):
            attached = attachments.read_attachment(path)
        store = Store(self.folder / "test.sqlite")
        self.addCleanup(store.close)
        project = store.project("Harbor")
        chat = store.create_chat(project)
        turn = store.begin(project, audio.TRANSCRIPT_TASK, "Local", "Offline", "{}", [], chat_id=chat)
        proposal = {"kind": "fact", "subject": "My name", "value": "Alice", "evidence": attached["text"]}
        self.assertEqual(memory.apply_proposals(store, project, chat, turn, [proposal])[0]["status"], "rejected")
        self.assertEqual(store.memories(project), [])
