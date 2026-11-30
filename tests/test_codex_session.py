import hashlib
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import Mock, patch

from recallweave import codex_session as codex


EMAIL = "reader@example.org"
WORKSPACE = "project-harbor"
SELECTOR = EMAIL + "#" + hashlib.sha256(WORKSPACE.encode()).hexdigest()[:16]


def account(email=EMAIL, workspace=WORKSPACE, kind="chatgpt"):
    return {"account": {"type": kind, "email": email},
            "workspaceRouting": {"backendOrigin": "https://chatgpt.com", "chatgptAccountId": workspace}}


def session():
    return {"model": "gpt-6.2-sol", "modelProvider": "openai", "approvalPolicy": "never", "cwd": "/work",
            "thread": {"id": "t", "ephemeral": True}, "instructionSources": [], "runtimeWorkspaceRoots": [],
            "sandbox": {"type": "readOnly", "networkAccess": False}}


def events(text="HARBOR"):
    return [{"method": "item/completed", "params": {"threadId": "t", "turnId": "u", "item": {
                "type": "agentMessage", "phase": "final_answer", "text": text}}},
            {"method": "turn/completed", "params": {"threadId": "t", "turn": {"id": "u", "status": "completed"}}}]


class CodexSessionTests(unittest.TestCase):
    def setUp(self):
        self.rpc = Mock()
        self.rpc.early = []
        rpc_class = patch.object(codex, "_RPC", return_value=self.rpc)
        self.rpc_class = rpc_class.start()
        self.addCleanup(rpc_class.stop)

    def stub(self, auth=None, started=None, output=None):
        self.rpc.call.side_effect = [{}, auth or account(), started or session(), {"turn": {"id": "u"}}]
        self.rpc.read.side_effect = output or events()

    def run_turn(self):
        return codex.run("Draft the harbor memo.", "gpt-6.2-sol", "low", account=SELECTOR)

    def test_identity_requires_official_chatgpt_workspace(self):
        self.stub()
        self.assertEqual(codex.identity(), SELECTOR)
        self.rpc.call.assert_called_with("account/read", {"refreshToken": False})
        for result in (account(kind="apiKey"), account(email=None), account(workspace=""),
                       {**account(), "workspaceRouting": {"backendOrigin": "https://thirdparty.example",
                                                        "chatgptAccountId": WORKSPACE}}):
            self.stub(auth=result)
            self.assertFalse(codex.available())

    def test_different_workspace_same_email_stops_before_prompt(self):
        self.stub(auth=account(workspace="another-workspace"))
        with self.assertRaisesRegex(ValueError, "account changed"):
            self.run_turn()
        self.assertEqual([call.args[0] for call in self.rpc.call.call_args_list], ["initialize", "account/read"])
        self.rpc.close.assert_called_once()

    def test_exact_model_and_environment_before_single_turn(self):
        self.stub()
        self.assertEqual(self.run_turn(), "HARBOR")
        calls = [(c.args[0], c.args[1]) for c in self.rpc.call.call_args_list]
        self.assertEqual([name for name, _ in calls], ["initialize", "account/read", "thread/start", "turn/start"])
        self.assertIs(calls[2][1]["allowProviderModelFallback"], False)
        self.assertIs(calls[2][1]["ephemeral"], True)
        for _, p in calls[-2:]:
            self.assertEqual((p["model"], p["environments"], p["runtimeWorkspaceRoots"]), ("gpt-6.2-sol", [], []))
        self.assertEqual(calls[3][1]["effort"], "low")
        self.assertEqual(calls[3][1]["input"], [{"type": "text", "text": "Draft the harbor memo."}])
        self.assertNotIn("Draft the harbor memo.", repr(calls[:-1]))

    def test_changed_thread_preflight_blocks_all_model_calls(self):
        for key, bad in (("model", "alternate"), ("modelProvider", "custom"), ("instructionSources", ["AGENTS.md"]),
                         ("runtimeWorkspaceRoots", ["/home"]), ("sandbox", {"type": "readOnly", "networkAccess": True}),
                         ("thread", {"id": "t", "ephemeral": False}), ("approvalPolicy", "on-request"), ("cwd", "/home")):
            self.rpc.reset_mock()
            self.stub(started={**session(), key: bad})
            with self.subTest(key=key), self.assertRaisesRegex(ValueError, "could not verify"):
                self.run_turn()
            self.assertNotIn("turn/start", [c.args[0] for c in self.rpc.call.call_args_list])

    def test_commentary_and_partial_answers_are_not_returned_or_replayed(self):
        for phase, status in (("commentary", "completed"), ("final_answer", "interrupted")):
            self.rpc.reset_mock()
            output = events()
            output[0]["params"]["item"]["phase"] = phase
            output[-1]["params"]["turn"]["status"] = status
            self.stub(output=output)
            with self.assertRaisesRegex(ValueError, "no complete final text"):
                self.run_turn()
            self.assertEqual([c.args[0] for c in self.rpc.call.call_args_list].count("turn/start"), 1)

    def test_reject_unknown_model_and_oversized_text_before_startup(self):
        for context, model in (("x", "other"), ("x" * (codex.LIMIT + 1), "gpt-6.2-sol")):
            with self.assertRaisesRegex(ValueError, "Invalid"):
                codex.run(context, model, "Auto", account=SELECTOR)
        self.rpc_class.assert_not_called()


class IsolationTests(unittest.TestCase):
    def test_only_required_files_are_mounted_and_no_cli_secrets_or_user_config(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(Path, "home", return_value=Path(temp)), \
                patch.object(codex.shutil, "which", return_value="/usr/bin/bwrap"):
            home = Path(temp)
            (home / ".codex").mkdir()
            (home / ".codex/auth.json").touch()
            exe = home / ".local/bin/codex"
            exe.parent.mkdir(parents=True)
            exe.touch(mode=0o700)
            cmd = codex._command()
        sources = [cmd[n + 1] for n, v in enumerate(cmd) if v == "--ro-bind"]
        self.assertEqual(set(sources), {str(home / ".codex/auth.json"), str(exe), "/etc/resolv.conf",
                                       "/etc/ssl/certs/ca-certificates.crt"})
        self.assertNotIn("--bind", cmd)
        self.assertIn("--clearenv", cmd)
        self.assertIn("--stdio", cmd)
        for value in ('forced_login_method="chatgpt"', 'web_search="disabled"', 'features.shell_tool=false',
                      'features.apps=false', 'features.plugins=false', 'features.image_generation=false'):
            self.assertIn(value, cmd)

    def test_rpc_rejects_server_requests_external_tools_and_model_reroutes(self):
        rpc = object.__new__(codex._RPC)
        rpc.proc = Mock()
        rpc.expected_model = "gpt-6.2-sol"
        for event in ({"id": 9, "method": "item/tool/call"}, {"method": "model/rerouted"},
                      {"method": "remoteControl/status/changed", "params": {"status": "connected"}},
                      {"method": "thread/settings/updated", "params": {"threadSettings": {"model": "different"}}},
                      {"method": "item/started", "params": {"item": {"type": "commandExecution"}}}):
            rpc.buffer = bytearray(json.dumps(event).encode() + b"\n")
            with self.subTest(event=event), self.assertRaises(ValueError):
                rpc.read()

    def test_bounded_timeout_reaps_unresponsive_process(self):
        with patch.object(codex, "_command", return_value=["/bin/sleep", "5"]):
            rpc = codex._RPC(time.monotonic() + 0.04)
        try:
            with self.assertRaisesRegex(ValueError, "timed out"):
                rpc.call("initialize", {})
        finally:
            rpc.close()
        self.assertIsNotNone(rpc.proc.returncode)
