"""Text-only personal Google OAuth via Antigravity's native ACP client on Linux."""
from contextlib import ExitStack, contextmanager
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import select
import socket
import stat
import subprocess
import sysconfig
import tempfile
import time

MODEL = "gemini-4-hydrogen-low"
FAMILY = "gemini-4-hydrogen"
# Google CLI 1.5.21, Linux x64. The release manifest, archive and extracted
# hash used to qualify this client are recorded in docs/antigravity-client.md.
CLIENT_SHA256 = "e8f95b916fc56ee3f79a00c246532cd38657735b1b7ae71a84a9933fbbc09813"
CLIENT_BYTES = 283603680
ITEM_ATTRIBUTES = "{'service': 'gemini', 'username': 'antigravity', 'xdg:schema': 'org.freedesktop.Secret.Generic'}"
LIMIT = 64 * 1024
REASON = "No verified personal Antigravity OAuth session with the supported economical Gemini model."
SERVICE = "org.freedesktop.secrets"
COLLECTION = "/org/freedesktop/secrets/collection/login"
ITEM = re.compile(re.escape(COLLECTION) + r"/[0-9]+")
ROOT = "/org/freedesktop/secrets"
DENY = [f"{action}(*)" for action in ("read_file", "write_file", "read_url", "execute_url",
                                      "download_url", "command", "mcp")]
POLICY = ("Respond with plain text to the supplied task using its briefing alone. "
          "Never invoke tools, commands, agents, skills, files or external services.")


def _stop(proc):
    if proc.poll() is None:
        proc.kill()
    proc.wait(timeout=3)


def _bus_address():
    bus = os.environ.get("DBUS_SESSION_BUS_ADDRESS") or f"unix:path=/run/user/{os.getuid()}/bus"
    if not re.fullmatch(r"unix:path=/[^,;\s]+(?:,guid=[A-Fa-f0-9]{32})?", bus):
        raise ValueError(REASON)
    return bus


def _metadata(item, field):
    if not ITEM.fullmatch(item) or field not in ("Locked", "Created", "Modified"):
        raise ValueError(REASON)
    p = subprocess.run(["/usr/bin/gdbus", "call", "--address", _bus_address(), "--dest", SERVICE, "--object-path", item,
                        "--method", "org.freedesktop.DBus.Properties.Get", "org.freedesktop.Secret.Item", field],
                       capture_output=True, timeout=3, check=True, env={}, cwd="/")
    result = re.fullmatch(rb"\(<(false|true|uint64 [0-9]+)>,\)\s*", p.stdout)
    if not result:
        raise ValueError(REASON)
    return result[1].decode()


def _check_login_item(item):
    """Require a single match from the collection, independently of the client."""
    if not ITEM.fullmatch(item):
        raise ValueError(REASON)
    proc = subprocess.run(["/usr/bin/gdbus", "call", "--address", _bus_address(), "--dest", SERVICE,
                           "--object-path", COLLECTION, "--method", "org.freedesktop.Secret.Collection.SearchItems",
                           ITEM_ATTRIBUTES], capture_output=True, timeout=3, check=True, env={}, cwd="/")
    if proc.stdout.strip() != f"([objectpath '{item}'],)".encode("ascii"):
        raise ValueError(REASON)


@contextmanager
def _verified_client():
    """Snapshot and seal the exact binary used for both phases of this session."""
    raw = Path.home() / ".local/libexec/agy/agy-raw"
    source_fd = os.open(raw, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK | os.O_CLOEXEC)
    with os.fdopen(source_fd, "rb") as source:
        info = os.fstat(source_fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size != CLIENT_BYTES:
            raise ValueError(REASON)
        snapshot_fd = os.memfd_create("recallweave-agy", os.MFD_ALLOW_SEALING | os.MFD_CLOEXEC)
        with os.fdopen(snapshot_fd, "w+b") as snapshot:
            digest = hashlib.sha256()
            remaining = CLIENT_BYTES
            while remaining:
                chunk = source.read(min(1024 * 1024, remaining))
                if not chunk:
                    raise ValueError(REASON)
                digest.update(chunk)
                snapshot.write(chunk)
                remaining -= len(chunk)
            if source.read(1) or digest.hexdigest() != CLIENT_SHA256:
                raise ValueError(REASON)
            snapshot.flush()
            seals = fcntl.F_SEAL_WRITE | fcntl.F_SEAL_GROW | fcntl.F_SEAL_SHRINK | fcntl.F_SEAL_SEAL
            fcntl.fcntl(snapshot_fd, fcntl.F_ADD_SEALS, seals)
            yield snapshot_fd


def _account(item):
    if _metadata(item, "Locked") != "false":
        raise ValueError(REASON)
    created, modified = (int(_metadata(item, field).split()[1]) for field in ("Created", "Modified"))
    # D-Bus timestamps have second resolution. Never bind an item in the same
    # second as an update, or a different credential could share its generation.
    if not 0 < created <= modified < int(time.time()) - 1:
        raise ValueError("The Antigravity login is changing; check the account again.")
    tag = hashlib.sha256(f"{os.getuid()}:{item}:{created}:{modified}".encode()).hexdigest()[:24]
    return "personal-" + tag


@contextmanager
def _proxy(folder, item=None):
    bus = _bus_address()
    address = folder / ("login-bus" if item else "probe-bus")
    methods = [f"org.freedesktop.Secret.Service.OpenSession@{ROOT}",
               f"org.freedesktop.Secret.Service.Unlock@{ROOT}",
               f"org.freedesktop.Secret.Collection.SearchItems@{COLLECTION}",
               f"org.freedesktop.DBus.Properties.Get@{ROOT}", f"org.freedesktop.Secret.Session.Close@{ROOT}/session/*"]
    if item is not None:
        _check_login_item(item)
        methods.append("org.freedesktop.Secret.Item.GetSecret@" + item)
    # No Prompt, writes, bulk GetSecrets or unrestricted Item.GetSecret.
    # The proxy signals readiness on this socket and exits on EOF, including
    # when the GTK process or its worker is killed before normal cleanup.
    lifetime, child = socket.socketpair()
    with lifetime, child, tempfile.TemporaryFile() as log:
        fd = child.fileno()
        args = ["/usr/bin/xdg-dbus-proxy", f"--fd={fd}", bus, str(address), "--filter", "--log",
                "--see=" + SERVICE, *["--call=" + SERVICE + "=" + method for method in methods]]
        proc = subprocess.Popen(args, pass_fds=(fd,), stdout=log, stderr=subprocess.DEVNULL, env={}, cwd="/")
        child.close()
        try:
            lifetime.settimeout(3)
            if lifetime.recv(1) != b"x":
                raise ValueError(REASON)
            yield address, log
        finally:
            lifetime.close()
            _stop(proc)


def _requested_item(log):
    # xdg-dbus-proxy logs message headers, not bodies. First pass denies every
    # GetSecret; accept only one target requested by the official client.
    log.seek(0)
    lines = log.read(65537)
    if len(lines) > 65536:
        raise ValueError(REASON)
    found = set(re.findall(rb"org\.freedesktop\.Secret\.Item\.GetSecret at (\S+)", lines))
    if len(found) != 1:
        raise ValueError(REASON)
    item = found.pop().decode("ascii")
    if not ITEM.fullmatch(item):
        raise ValueError(REASON)
    return item


def _command(folder, bus, client_fd, *, probe=False):
    scope = Path.home() / ".config/antigravity/credential-user-scope"
    if not scope.is_file() or scope.is_symlink():
        raise ValueError(REASON)
    os.lseek(client_fd, 0, os.SEEK_SET)
    settings = folder / "settings.json"
    settings.write_text(json.dumps({"auth": {"type": "oauth-personal"}, "useG1Credits": False,
                                    "toolPermission": "strict", "allowNonWorkspaceAccess": False,
                                    "permissions": {"deny": DENY}}))
    args = ["/usr/bin/bwrap", "--unshare-all", "--die-with-parent", "--new-session", "--cap-drop", "ALL",
            "--clearenv", "--setenv", "HOME", "/home/chat", "--setenv", "PATH", "/empty",
            "--setenv", "DBUS_SESSION_BUS_ADDRESS", "unix:path=/auth-bus",
            "--tmpfs", "/tmp", "--dev", "/dev", "--dir", "/work", "--dir", "/empty",
            "--perms", "0555", "--ro-bind-data", str(client_fd), "/bin/agy", "--ro-bind", str(bus), "/auth-bus",
            "--ro-bind", str(scope), "/home/chat/.config/antigravity/credential-user-scope",
            "--ro-bind", str(settings), "/home/chat/.gemini/antigravity-cli/settings.json"]
    # Only the native, dynamically linked client and its loader. No shell,
    # host workspace, personal settings, command utilities or other credential stores.
    triplet = sysconfig.get_config_var("MULTIARCH")
    if triplet != "x86_64-linux-gnu":
        raise ValueError("Antigravity isolation is qualified on Linux x86-64.")
    loader = "/lib64/ld-linux-x86-64.so.2"
    for path in (loader, *[f"/lib/{triplet}/{name}" for name in
                 ("libresolv.so.2", "libpthread.so.0", "libm.so.6", "libdl.so.2", "librt.so.1", "libc.so.6")]):
        args.extend(["--ro-bind", path, path])
    if not probe:
        args.append("--share-net")
        for path in ("/etc/resolv.conf", "/etc/ssl/certs/ca-certificates.crt"):
            args.extend(["--ro-bind", path, path])
    args.extend(["--chdir", "/work", "--", "/bin/agy"])
    return args + (["models"] if probe else ["acp", "--stdio", "--disable-telemetry", "--include-default-customizations=false"])


class _RPC:
    def __init__(self, args, client_fd):
        self.proc = subprocess.Popen(args, pass_fds=(client_fd,), env={}, cwd="/", stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        self.buffer = bytearray()
        self.seq = 0
        self.session = None
        self.deadline = time.monotonic() + 18
        os.set_blocking(self.proc.stdin.fileno(), False)

    def close(self):
        _stop(self.proc)
        self.proc.stdout.close()
        self.proc.stdin.close()

    def _ready(self, read, write):
        timeout = self.deadline - time.monotonic()
        if timeout <= 0 or not any(select.select(read, write, [], timeout)[:2]):
            raise ValueError("The Antigravity request timed out; its result is unknown.")

    def _event(self):
        while b"\n" not in self.buffer:
            self._ready([self.proc.stdout], [])
            chunk = os.read(self.proc.stdout.fileno(), LIMIT)
            if not chunk or len(self.buffer) + len(chunk) > LIMIT * 8:
                raise ValueError("Antigravity returned an incomplete or oversized event.")
            self.buffer.extend(chunk)
        line, _, rest = self.buffer.partition(b"\n")
        self.buffer = bytearray(rest)
        event = json.loads(line)
        if not isinstance(event, dict) or event.get("jsonrpc") != "2.0":
            raise ValueError("Invalid Antigravity event.")
        return event

    def call(self, method, params, *, chunks=None):
        self.seq += 1
        data = memoryview(json.dumps(dict(jsonrpc="2.0", id=self.seq, method=method, params=params)).encode() + b"\n")
        while data:
            self._ready([], [self.proc.stdin])
            data = data[os.write(self.proc.stdin.fileno(), data):]
        size = 0
        while True:
            event = self._event()
            if "method" not in event and event.get("id") == self.seq:
                if not isinstance(event.get("result"), dict):
                    raise ValueError("Antigravity rejected the selected subscription request.")
                return event["result"]
            if event.get("method") != "session/update" or "id" in event:
                raise ValueError("Antigravity requested an unsupported capability.")
            params = event["params"]
            if self.session and params.get("sessionId") != self.session:
                raise ValueError("Antigravity changed sessions.")
            update = params["update"]
            kind = update.get("sessionUpdate")
            if kind == "agent_message_chunk" and chunks is not None:
                content = update["content"]
                if content.get("type") != "text" or not isinstance(content.get("text"), str):
                    raise ValueError("Antigravity emitted non-text content.")
                text = content["text"]
                size += len(text.encode())
                if size > LIMIT:
                    raise ValueError("Antigravity response exceeded the text limit.")
                chunks.append(text)
            elif kind == "config_option_update":
                if chunks is not None:
                    _check_model(update.get("configOptions", []))
            elif kind not in ("agent_thought_chunk", "user_message_chunk", "usage_update", "session_info_update",
                              "available_commands_update", "current_mode_update"):
                raise ValueError("Antigravity attempted a capability outside text-only chat.")


def _check_model(options):
    active = {row["id"]: row.get("currentValue") for row in options}
    if active.get("model") != FAMILY or active.get("thought_level") != "low":
        raise ValueError("Antigravity did not confirm the economical model and low effort.")


def _discover(folder, client_fd):
    with _proxy(folder) as (bus, log):
        # No host network and no permission to retrieve any secret.
        subprocess.run(_command(folder, bus, client_fd, probe=True), pass_fds=(client_fd,),
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       stderr=subprocess.DEVNULL, env={}, cwd="/", timeout=6)
        item = _requested_item(log)
    _check_login_item(item)
    return item, _account(item)


def local_identity():
    """Discover only the local login item. Opening the app must not contact Google."""
    try:
        with tempfile.TemporaryDirectory(prefix="recallweave-agy-") as tmp, _verified_client() as client_fd:
            return _discover(Path(tmp), client_fd)[1]
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


@contextmanager
def _session(expected=None):
    with tempfile.TemporaryDirectory(prefix="recallweave-agy-") as tmp, ExitStack() as stack:
        folder = Path(tmp)
        client_fd = stack.enter_context(_verified_client())
        item, account = _discover(folder, client_fd)
        if expected is not None and account != expected:
            raise ValueError("The active Antigravity login changed. Select its destination again.")
        with _proxy(folder, item) as (bus, log):
            rpc = _RPC(_command(folder, bus, client_fd), client_fd)
            stack.callback(rpc.close)
            rpc.call("initialize", {"protocolVersion": 1, "clientCapabilities":
                     {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False}})
            result = rpc.call("session/new", {"cwd": "/work", "mcpServers": [], "_meta": {
                "antigravity": {"systemPrompt": {"append": POLICY}}}})
            rpc.session = result["sessionId"]
            tier = result.get("_meta", {}).get("antigravity", {}).get("tier", {})
            catalog = {m["modelId"] for m in result["models"]["availableModels"]}
            if (not isinstance(rpc.session, str) or not rpc.session or MODEL not in catalog
                    or not re.fullmatch(r"(?:google ai )?(?:pro|ultra)(?: plan)?", str(tier.get("name", "")), re.I)
                    or _requested_item(log) != item or _account(item) != account):
                raise ValueError(REASON)
        # From here, even the official client no longer has a live keyring proxy.
        for option, value in (("model", FAMILY), ("thought_level", "low")):
            result = rpc.call("session/set_config_option", {"sessionId": rpc.session, "configId": option, "value": value})
        _check_model(result["configOptions"])
        yield rpc, account


def identity():
    """Return the opaque generation-bound login selector without launching a sign-in."""
    try:
        with _session() as (_, account):
            return account
    except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError):
        return None


def run(context, model, effort, *, account):
    if (model != MODEL or effort not in ("Auto", "low") or not isinstance(account, str)
            or not re.fullmatch(r"personal-[0-9a-f]{24}", account) or not isinstance(context, str)
            or not context.strip() or len(context.encode()) > LIMIT):
        raise ValueError("Invalid Antigravity account, model, effort or briefing.")
    try:
        with _session(account) as (rpc, _):
            rpc.deadline = time.monotonic() + 120
            chunks = []
            result = rpc.call("session/prompt", {"sessionId": rpc.session,
                              "prompt": [{"type": "text", "text": context}]}, chunks=chunks)
            answer = "".join(chunks)
            if result.get("stopReason") != "end_turn" or not answer.strip():
                raise ValueError("Antigravity did not return a complete text reply.")
            return answer
    except (OSError, TypeError, KeyError, AttributeError, subprocess.SubprocessError, json.JSONDecodeError):
        raise ValueError("The isolated Antigravity request was interrupted. Its result is unknown.") from None
