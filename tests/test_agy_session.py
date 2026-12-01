import io
import os
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from recallweave import agy_session as agy


class AntigravityTests(TestCase):
    item = agy.COLLECTION + "/123"

    def test_discovery_accepts_only_one_item_from_native_denied_reads(self):
        def entry(item):
            return f"c9: -> org.freedesktop.secrets call org.freedesktop.Secret.Item.GetSecret at {item}\n".encode()
        self.assertEqual(agy._requested_item(io.BytesIO(entry(self.item) * 2)), self.item)
        for header in (b"", entry(self.item) + entry(self.item + "4"), entry("/other/path"), b"x" * 65537):
            with self.assertRaises(ValueError):
                agy._requested_item(io.BytesIO(header))

    def test_proxy_never_grants_bulk_or_other_item_secrets(self):
        with TemporaryDirectory() as name, patch.object(agy.subprocess, "Popen") as launch:
            def started(args, **options):
                fd, = options["pass_fds"]
                self.assertIn(f"--fd={fd}", args)
                os.write(fd, b"x")
                return Mock()
            launch.side_effect = started
            folder = Path(name)
            for selected, socket in [(None, "probe-bus"), (self.item, "login-bus")]:
                (folder / socket).touch()
                with agy._proxy(folder, selected):
                    args = launch.call_args.args[0]
                    grants = [a for a in args if "GetSecret" in a]
                    self.assertEqual(grants, [] if selected is None else
                                     [f"--call={agy.SERVICE}=org.freedesktop.Secret.Item.GetSecret@{selected}"])
                    self.assertFalse(any("Prompt" in a or "SetSecret" in a or "--talk=" in a for a in args))

    def test_desktop_discovery_only_checks_local_metadata(self):
        with patch.object(agy, "_discover", return_value=(self.item, "fixture")), patch.object(agy, "_RPC") as rpc:
            self.assertEqual(agy.local_identity(), "fixture")
            rpc.assert_not_called()

    def test_account_selector_tracks_single_credential_generation(self):
        with patch.object(agy.time, "time", return_value=500):
            with patch.object(agy, "_metadata", side_effect=["false", "uint64 101", "uint64 300"]):
                first = agy._account(self.item)
            with patch.object(agy, "_metadata", side_effect=["false", "uint64 101", "uint64 450"]):
                self.assertNotEqual(agy._account(self.item), first)
            with patch.object(agy, "_metadata", side_effect=["false", "uint64 101", "uint64 500"]):
                with self.assertRaises(ValueError):
                    agy._account(self.item)

    def test_exact_model_and_effort_required_before_briefing(self):
        rows = [{"id": "model", "currentValue": agy.FAMILY}, {"id": "thought_level", "currentValue": "low"}]
        agy._check_model(rows)
        for bad in ([], [rows[0]], [dict(rows[0], currentValue="gemini-4-carbon"), rows[1]],
                    [rows[0], dict(rows[1], currentValue="high")]):
            with self.assertRaises(ValueError):
                agy._check_model(bad)
        with patch.object(agy, "_session") as connect:
            for model, effort, account in [(agy.MODEL, "high", "personal-" + "a" * 24),
                                           ("gemini-3.7-flash", "low", "personal-" + "a" * 24),
                                           (agy.MODEL, "low", "unverified")]:
                with self.assertRaises(ValueError):
                    agy.run("synthetic", model, effort, account=account)
            connect.assert_not_called()

    def test_worker_rejects_tool_events_and_rerouted_models(self):
        rpc = object.__new__(agy._RPC)
        rpc.proc = Mock()
        rpc.seq, rpc.session = 0, "s"
        rpc._ready = Mock()
        for event in [
            {"id": 99, "method": "session/request_permission", "params": {}},
            {"method": "session/update", "params": {"sessionId": "s", "update": {"sessionUpdate": "tool_call"}}},
            {"method": "session/update", "params": {"sessionId": "s", "update": {
                "sessionUpdate": "config_option_update", "configOptions": [{"id": "model", "currentValue": "another"}]}}},
            {"method": "session/update", "params": {"sessionId": "other", "update": {"sessionUpdate": "agent_thought_chunk"}}}
        ]:
            with self.subTest(event=event), patch.object(agy.os, "write", side_effect=lambda _,d: len(d)), \
                    patch.object(rpc, "_event", return_value=event), self.assertRaises(ValueError):
                rpc.call("session/prompt", {}, chunks=[])

    def test_changed_account_blocks_before_authenticated_client_or_prompt(self):
        @contextmanager
        def probe(folder, item=None):
            self.assertIsNone(item, "unexpected authenticated keyring proxy")
            yield folder / "probe", io.BytesIO()
        with (patch.object(agy, "_proxy", probe), patch.object(agy, "_command", return_value=["metadata"]),
                patch.object(agy.subprocess, "run"), patch.object(agy, "_requested_item", return_value=self.item),
                patch.object(agy, "_account", return_value="personal-" + "f" * 24), patch.object(agy, "_RPC") as rpc):
            with self.assertRaisesRegex(ValueError, "login changed"):
                agy.run("synthetic", agy.MODEL, "low", account="personal-" + "e" * 24)
            rpc.assert_not_called()
