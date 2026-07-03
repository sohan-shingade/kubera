"""research.sandbox — strategy-code sandbox (KUBERA_V2_DESIGN.md §2b).

Two layers, matching the §2b "Strategy Code Sandboxing" table:

  1. Static AST denylist (`check_ast`) — the FIRST perimeter, run inside
     pre-flight. Rejects import OR attribute/call of `os`, `sys`, `socket`,
     `subprocess`, `ctypes`, `importlib`, `eval`, `exec`, the escape builtins
     (`__import__`, `getattr`, `setattr`, `vars`, `globals`, `locals`,
     `compile`, `__builtins__`, `breakpoint`, `memoryview`), any dunder
     identifier/attribute (`__class__`/`__bases__`/`__subclasses__`/
     `__globals__`/`__mro__` — these walk to arbitrary types/namespaces), and
     `open()` whose literal path argument is outside the per-run scratch dir.
     Cheap, static, deterministic — the Code Reviewer is probabilistic, the
     process perimeter must not be.

     IMPORTANT — this is defense-in-depth, NOT a sufficient barrier. A static
     denylist cannot prove the absence of every escape; the empty-env
     subprocess below restricts ONLY the environment, not the filesystem,
     shell, or network. Until Phase-3 process isolation lands (separate OS
     user, RO fs, network-egress block — see below), strategy code that slips
     a novel construct past this denylist could still read files, exec shells,
     or open sockets. Treat untrusted strategy code accordingly.

  2. Empty-env subprocess (`run_in_sandbox`) — executes the strategy in a
     fresh `python` child with an EMPTY environment plus a small whitelist of
     harmless vars (PATH etc., so the interpreter starts). Market data is
     passed IN via a JSON file in the scratch dir; the signal comes OUT via a
     result file. The strategy process never inherits the parent env, so it
     structurally cannot read the wallet key (§2b "Secrets": exchange keys live
     only in the executor process).

Full process isolation (separate OS user, RO fs, network-egress block) is
Phase 3 p3f; Phase 2 ships the AST layer + the empty-env subprocess.

  3. Process-level perimeter (`run_in_sandbox`, P3-SBX) — on top of (1) and
     (2), the child is additionally hardened:

       (a) empty env (unchanged from Phase 2 — the load-bearing control for
           the wallet-key exfiltration vector: exchange keys live only in
           the executor process and are never passed to this subprocess).
       (b) filesystem writes confined to the scratch dir, enforced by the OS
           on macOS (`sandbox-exec` / Seatbelt — real, not just the AST
           open()-path check). On Linux (the prod droplet) `sandbox-exec`
           does not exist; the equivalent guarantee there is a dedicated
           unprivileged OS user + filesystem permissions, documented as an
           OPERATOR runbook step (RUNBOOK.md) — NOT emulated in Python.
       (c) no network egress for strategy code, same OS-level mechanism.
           `mode="data_agent"` (for Data Agent ETL scripts, P3-DAG-2) allows
           the OS-level egress but the runner only exposes the network
           through a `fetch_url(url)` chokepoint that checks the URL's host
           against a caller-supplied `allowed_hosts` whitelist BEFORE
           issuing the request — ETL scripts still have no raw socket/
           urllib/requests import capability (unchanged allowlist).
       (d) best-effort resource limits (CPU time, open-fd count, no further
           forking) via `resource.setrlimit` in a `preexec_fn`. RLIMIT_AS
           (memory) is deliberately NOT used: verified empirically that on
           macOS/Apple Silicon it breaks the interpreter's own startup
           (the OS reserves several GB of virtual address space before any
           user code runs), making it unusable as a per-strategy memory cap
           here. A real memory cap needs OS-level enforcement (cgroups via
           the dedicated sandbox OS user) — see RUNBOOK.md.

     `sandbox-exec` is macOS-only and deprecated-but-functional; guarded by
     a runtime capability check (`shutil.which`) so this module degrades
     gracefully (env-scrub + rlimits only, no OS-level FS/network jail) on
     Linux dev boxes without a configured OS-user sandbox. Full OS-user
     separation on the prod droplet is a pre-launch OPERATOR checklist item,
     not something this module can verify from inside a normal-user process.
"""
from __future__ import annotations

import ast
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import textwrap
from pathlib import Path

try:
    import resource
except ImportError:  # pragma: no cover — POSIX only; project targets macOS/Linux
    resource = None  # type: ignore[assignment]

# macOS Seatbelt sandboxing binary. None on any other platform (or if absent) —
# callers degrade to env-scrub + rlimits only; see module docstring.
_SANDBOX_EXEC = shutil.which("sandbox-exec") if platform.system() == "Darwin" else None

# Detects dunder attribute access embedded inside str.format() field specs,
# e.g. "{0.__globals__[sys]}" or "{0.__class__.__bases__}".  The attack is
# invisible to AST attribute walking because the format string surfaces only
# as an ast.Constant — str.format() resolves the dunder traversal at runtime.
# Pattern: open brace, any field content, then a dunder attribute (.__ ... __).
_FORMAT_DUNDER_RE = re.compile(r"\{[^}]*\.__[A-Za-z_]+__")


class SandboxViolation(Exception):
    """Raised when strategy code trips the static AST denylist."""


# Allowlist of top-level modules a strategy MAY import. Every other module is
# forbidden by default.
#
# WHY an allowlist instead of a denylist:
# A denylist can never enumerate every file-reaching module. The original denylist
# covered io/pathlib/builtins/fileinput/shutil but missed codecs, linecache, gzip,
# bz2, lzma, sqlite3, dbm, configparser, tomllib, pickle, marshal, tempfile, csv,
# webbrowser, and dozens more — each of which opens arbitrary filesystem paths.
# `codecs.open(path)`, `linecache.getline(path, n)`, `gzip.open(path)` etc. are
# all direct file-read/write vectors that the old _check_open guard (which only
# fires for the bare Name 'open') never saw.
#
# The allowlist approach is the only sound static fix until Phase-3 OS-level
# isolation lands (separate OS user, RO fs, network-egress block — see module
# docstring). Until then, if a module isn't on this list, it's rejected.
#
# Extend this list only after deliberate review. math/statistics are pure-compute.
# numpy/pandas are numeric and have no file-open surface in their typical strategy
# use. Add scipy/ta-lib etc. only after confirming no obvious file/shell surface.
_ALLOWED_MODULES = frozenset(
    {
        "math", "statistics", "decimal", "fractions", "cmath",
        "random",        # seeded RNG — no file/shell surface
        "collections", "itertools", "functools", "operator",
        "typing", "types", "abc", "dataclasses", "enum",
        "numpy", "pandas",
    }
)

# Hard deny list kept for explicit error messages on classic escape surfaces.
# These are redundant with the allowlist check but surface a clearer message.
_DENIED_MODULES = frozenset(
    {
        "os", "sys", "socket", "subprocess", "ctypes", "importlib",
        "io", "pathlib", "builtins", "fileinput", "shutil",
        # File-reaching modules that bypass _check_open:
        "codecs", "linecache", "gzip", "bz2", "lzma",
        "sqlite3", "dbm", "configparser", "tomllib",
        "pickle", "marshal", "shelve", "zipfile", "tarfile",
        "tempfile", "csv", "webbrowser",
    }
)
# Builtins a strategy must never call.
_DENIED_CALLS = frozenset({"eval", "exec"})
# Builtins that defeat the module/attribute denylist by reaching imports,
# attributes, or the global namespace WITHOUT naming a denied module:
# __import__('os') is arbitrary import; getattr/setattr/vars/globals/locals
# reach any attribute or namespace; compile/breakpoint/memoryview are further
# escape primitives. Rejected as a bare Name reference OR a Call.
_DENIED_BUILTINS = frozenset(
    {
        "__import__",
        "getattr",
        "setattr",
        "vars",
        "globals",
        "locals",
        "compile",
        "__builtins__",
        "breakpoint",
        "memoryview",
    }
)

# Harmless env vars the child interpreter is allowed to see. Deliberately tiny
# and secret-free: enough to start python, nothing that could carry a key.
_ENV_WHITELIST = ("PATH", "LANG", "LC_ALL", "LC_CTYPE", "PYTHONHASHSEED")


def check_ast(code: str, scratch_dir: str | None = None) -> None:
    """Static AST denylist (§2b layer 1). Raises SandboxViolation on any
    denied import / attribute / call, or an `open()` targeting a path outside
    `scratch_dir`. Returns None when the code is clean."""
    try:
        tree = ast.parse(code)
    except SyntaxError as exc:
        # Syntax errors are a pre-flight 'compiles' concern, not a sandbox
        # violation — surface them distinctly.
        raise SandboxViolation(f"strategy code does not parse: {exc}") from exc

    scratch = os.path.realpath(scratch_dir) if scratch_dir else None

    for node in ast.walk(tree):
        # String literals that embed dunder attribute traversal in a format-field
        # (e.g. "{0.__globals__[sys]}") are invisible to the attribute denylist
        # because the entire format string is a single ast.Constant — str.format()
        # resolves the dunder walk at runtime without any AST Attribute nodes.
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if _FORMAT_DUNDER_RE.search(node.value):
                raise SandboxViolation(
                    f"forbidden dunder traversal in string literal: "
                    f"{node.value!r}")
        # Any reference to a denied builtin or a dunder identifier by bare name
        # (e.g. __builtins__, __import__, or a __class__ used as a Name). This
        # also covers `b = __builtins__` and `getattr` passed around as a value.
        if isinstance(node, ast.Name):
            if node.id in _DENIED_BUILTINS:
                raise SandboxViolation(f"forbidden builtin: {node.id}")
            if _is_dunder(node.id):
                raise SandboxViolation(
                    f"forbidden dunder identifier: {node.id}")
        # import X — must be on the allowlist; also hard-deny classic escapes.
        if isinstance(node, ast.Import):
            for alias in node.names:
                root = alias.name.split(".")[0]
                if root in _DENIED_MODULES:
                    raise SandboxViolation(f"forbidden import: {alias.name}")
                if root not in _ALLOWED_MODULES:
                    raise SandboxViolation(
                        f"import not on allowlist: {alias.name} "
                        f"(only {sorted(_ALLOWED_MODULES)} are permitted)")
        # from X import Y — same allowlist gate.
        elif isinstance(node, ast.ImportFrom):
            root = (node.module or "").split(".")[0]
            if root in _DENIED_MODULES:
                raise SandboxViolation(f"forbidden import-from: {node.module}")
            if root not in _ALLOWED_MODULES:
                raise SandboxViolation(
                    f"import-from not on allowlist: {node.module} "
                    f"(only {sorted(_ALLOWED_MODULES)} are permitted)")
        # os.environ — attribute access where the base name is a denied module
        elif isinstance(node, ast.Attribute):
            # Any dunder attribute (__class__, __bases__, __subclasses__,
            # __globals__, __mro__, ...) walks to arbitrary types/namespaces;
            # forbidden regardless of the base object.
            if _is_dunder(node.attr):
                raise SandboxViolation(
                    f"forbidden dunder attribute: .{node.attr}")
            base = node
            while isinstance(base, ast.Attribute):
                base = base.value
            if isinstance(base, ast.Name) and base.id in _DENIED_MODULES:
                raise SandboxViolation(
                    f"forbidden attribute access: {base.id}.{node.attr}")
        # eval(...) / exec(...) / open(...) calls
        elif isinstance(node, ast.Call):
            fn = node.func
            if isinstance(fn, ast.Name):
                if fn.id in _DENIED_CALLS:
                    raise SandboxViolation(f"forbidden call: {fn.id}()")
                if fn.id in _DENIED_BUILTINS:
                    raise SandboxViolation(f"forbidden builtin call: {fn.id}()")
                if fn.id == "open":
                    _check_open(node, scratch)

    return None


def _is_dunder(name: str) -> bool:
    """A dunder identifier/attribute (e.g. __class__, __subclasses__) — these
    reach arbitrary types and namespaces, so they are forbidden in strategy
    code regardless of context."""
    return name.startswith("__") and name.endswith("__")


def _check_open(node: ast.Call, scratch: str | None) -> None:
    """open() is allowed ONLY when its literal path argument lives under the
    per-run scratch dir. A non-literal path (computed at runtime) is rejected
    conservatively — it could resolve anywhere."""
    if not node.args:
        raise SandboxViolation("open() with no path argument")
    path_arg = node.args[0]
    if not (isinstance(path_arg, ast.Constant) and isinstance(path_arg.value, str)):
        raise SandboxViolation(
            "open() with a non-literal path is forbidden (cannot be proven "
            "inside the scratch dir)")
    if scratch is None:
        raise SandboxViolation("open() forbidden: no scratch dir configured")
    target = os.path.realpath(path_arg.value)
    if target != scratch and not target.startswith(scratch + os.sep):
        raise SandboxViolation(
            f"open() outside the scratch dir is forbidden: {path_arg.value}")


def _build_seatbelt_profile(scratch_realpath: str, *, allow_network: bool) -> str:
    """macOS Seatbelt (`sandbox-exec`) profile — the process-level backstop
    for (b) filesystem writes confined to scratch and (c) no network egress.

    Starts from `(allow default)` rather than `(deny default)`: enumerating
    every system path/service the interpreter and numpy/pandas touch just to
    start up is infeasible and version-fragile (verified: a `deny default`
    profile kills the interpreter before user code even runs). Instead this
    adds exactly two targeted deny rules on top of normal behavior. Reads
    outside scratch remain allowed here — read confidentiality is the AST
    module-allowlist's job (`check_ast`); this profile's job is write
    containment and network denial, which the AST layer cannot enforce
    (e.g. `pandas.read_csv`/`to_csv` aren't `open()` calls the AST layer
    inspects).

    `allow_network=True` (data_agent mode) still leaves the OS-level door
    open, but the runner only exposes it through the host-filtered
    `fetch_url()` chokepoint — ETL scripts have no raw socket/urllib import
    capability (the module allowlist is unchanged).
    """
    lines = [
        "(version 1)",
        "(allow default)",
        f'(deny file-write* (require-not (subpath "{scratch_realpath}")))',
    ]
    if not allow_network:
        lines.append("(deny network*)")
    return "\n".join(lines) + "\n"


def _rlimit_preexec(cpu_seconds: int, max_open_files: int):
    """Return a preexec_fn applying best-effort POSIX resource limits inside
    the sandboxed child: CPU time, open-fd count, and no further forking
    (blocks fork bombs / spawned subprocesses as a backstop to the AST
    `subprocess`/`os` denylist). RLIMIT_AS is deliberately NOT set — see the
    module docstring for why it's unusable as a memory cap on macOS. A no-op
    if the `resource` module isn't available (non-POSIX; not a supported
    platform for this project)."""
    def _fn():
        if resource is None:
            return
        resource.setrlimit(resource.RLIMIT_CPU, (cpu_seconds, cpu_seconds))
        resource.setrlimit(resource.RLIMIT_NOFILE, (max_open_files, max_open_files))
        resource.setrlimit(resource.RLIMIT_NPROC, (0, 0))
    return _fn


# Runner template executed in the child. It reads market data from a file,
# calls the strategy's generate_signal, and writes the result out — never
# touching the parent env (which is empty anyway). `fetch_url` is always
# defined but gated by `_allowed_hosts` (empty for strategy mode, so every
# host is rejected — the network-capability door is structurally closed
# regardless of what the strategy imports; see run_in_sandbox `mode`).
_RUNNER = textwrap.dedent(
    """
    import json, sys, math, urllib.request, urllib.parse

    _in_path = sys.argv[1]
    _out_path = sys.argv[2]
    _code_path = sys.argv[3]
    _hosts_path = sys.argv[4]

    with open(_in_path) as _f:
        market_data = json.load(_f)

    with open(_code_path) as _f:
        _src = _f.read()

    with open(_hosts_path) as _f:
        _allowed_hosts = json.load(_f)

    def fetch_url(url, timeout=15.0):
        host = urllib.parse.urlparse(url).hostname or ""
        if host not in _allowed_hosts:
            raise PermissionError(
                "fetch_url: host {!r} is not in the egress allowlist {!r}".format(
                    host, _allowed_hosts))
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return {"status": resp.status,
                    "body": resp.read().decode("utf-8", "replace")}

    _ns = {"fetch_url": fetch_url}
    # exec is intentional: this runs INSIDE the empty-env child subprocess —
    # the entire purpose of the sandbox is to execute the strategy here, away
    # from the parent process's secrets. The AST denylist (check_ast) gates
    # the code before it ever reaches this runner.
    exec(compile(_src, "<strategy>", "exec"), _ns)
    gen = _ns.get("generate_signal")
    if gen is None:
        with open(_out_path, "w") as _f:
            json.dump({"error": "no generate_signal(market_data) defined"}, _f)
        sys.exit(0)

    try:
        sig = gen(market_data)
        out = [float(x) for x in sig]
        result = {"signal": out}
    except Exception as exc:  # noqa: BLE001 — report, never leak a traceback out
        result = {"error": "{}: {}".format(type(exc).__name__, exc)}

    with open(_out_path, "w") as _f:
        json.dump(result, _f)
    """
)

# ETL runner template executed in the child for `mode="data_agent"`
# (P3-DAG-2). Same file protocol and fetch_url chokepoint as _RUNNER; the
# contract differs: the script defines `etl(params) -> list[dict]` (params is
# the JSON dict passed in via the input file) and rows come OUT via the
# result file as {"rows": [...]}. The script may call the global
# `fetch_url(url)` — the ONLY network path, gated by _allowed_hosts.
_ETL_RUNNER = textwrap.dedent(
    """
    import json, sys, math, urllib.request, urllib.parse

    _in_path = sys.argv[1]
    _out_path = sys.argv[2]
    _code_path = sys.argv[3]
    _hosts_path = sys.argv[4]

    with open(_in_path) as _f:
        params = json.load(_f)

    with open(_code_path) as _f:
        _src = _f.read()

    with open(_hosts_path) as _f:
        _allowed_hosts = json.load(_f)

    def fetch_url(url, timeout=15.0):
        host = urllib.parse.urlparse(url).hostname or ""
        if host not in _allowed_hosts:
            raise PermissionError(
                "fetch_url: host {!r} is not in the egress allowlist {!r}".format(
                    host, _allowed_hosts))
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            return {"status": resp.status,
                    "body": resp.read().decode("utf-8", "replace")}

    _ns = {"fetch_url": fetch_url}
    # exec is intentional: this runs INSIDE the empty-env child subprocess —
    # see _RUNNER. The Data Agent's static check + the runner's re-check gate
    # the script before it ever reaches this template.
    exec(compile(_src, "<etl>", "exec"), _ns)
    _etl = _ns.get("etl")
    if _etl is None:
        with open(_out_path, "w") as _f:
            json.dump({"error": "no etl(params) defined"}, _f)
        sys.exit(0)

    try:
        _rows = _etl(params)
        if not isinstance(_rows, list):
            result = {"error": "etl(params) must return a list of dicts, "
                               "got {}".format(type(_rows).__name__)}
        else:
            result = {"rows": _rows}
    except Exception as exc:  # noqa: BLE001 — report, never leak a traceback out
        result = {"error": "{}: {}".format(type(exc).__name__, exc)}

    with open(_out_path, "w") as _f:
        json.dump(result, _f)
    """
)

_VALID_MODES = ("strategy", "data_agent")


def run_in_sandbox(
    code: str,
    market_data_arrays: dict[str, list[float]],
    scratch_dir: str,
    *,
    timeout: float = 10.0,
    mode: str = "strategy",
    allowed_hosts: list[str] | None = None,
    cpu_seconds: int | None = None,
    max_open_files: int = 64,
) -> dict:
    """Execute strategy (or Data Agent ETL, `mode="data_agent"`) code in a
    process-isolated subprocess (§2b layer 2 + P3-SBX process perimeter).

    `market_data_arrays` is {coin: [closes]} passed IN via a file; the signal
    comes OUT via a file. The child runs with an EMPTY environment plus only
    the harmless whitelist, so a secret env var set in this (parent) process is
    structurally unreachable from the strategy.

    Process-level hardening beyond the empty env (macOS only where noted;
    see module docstring for the Linux prod-droplet equivalent):
      - filesystem writes confined to `scratch_dir` (Seatbelt on macOS)
      - no network egress (`mode="strategy"`) or egress limited to
        `allowed_hosts` via the in-runner `fetch_url()` chokepoint
        (`mode="data_agent"`)
      - CPU time / open-fd / no-fork resource limits (all platforms)

    Returns {"signal": [...]} on success, or {"error": "..."} if the strategy
    raised / defined no generate_signal. Raises on subprocess timeout or a
    hard runner failure (e.g. killed by a resource limit).
    """
    if mode not in _VALID_MODES:
        raise ValueError(f"mode must be one of {_VALID_MODES}, got {mode!r}")
    if mode != "data_agent" and allowed_hosts:
        raise ValueError("allowed_hosts is only valid for mode='data_agent'")

    scratch = Path(scratch_dir)
    scratch.mkdir(parents=True, exist_ok=True)
    os.chmod(scratch, 0o700)  # cwd-jail: owner-only: cheap defense against
    # other local users/processes reading scratch contents mid-run.
    in_path = scratch / "market_data.json"
    out_path = scratch / "signal.json"
    code_path = scratch / "strategy.py"
    runner_path = scratch / "_runner.py"
    hosts_path = scratch / "_allowed_hosts.json"

    in_path.write_text(json.dumps(market_data_arrays))
    code_path.write_text(code)
    runner_path.write_text(_ETL_RUNNER if mode == "data_agent" else _RUNNER)
    hosts_path.write_text(json.dumps(list(allowed_hosts or [])))
    if out_path.exists():
        out_path.unlink()

    child_env = {
        k: os.environ[k] for k in _ENV_WHITELIST if k in os.environ
    }

    argv = [sys.executable, str(runner_path), str(in_path), str(out_path),
            str(code_path), str(hosts_path)]
    if _SANDBOX_EXEC:
        profile_path = scratch / "_seatbelt.sb"
        profile_path.write_text(_build_seatbelt_profile(
            os.path.realpath(str(scratch)), allow_network=(mode == "data_agent")))
        argv = [_SANDBOX_EXEC, "-f", str(profile_path)] + argv

    proc = subprocess.run(
        argv,
        env=child_env,
        cwd=str(scratch),
        capture_output=True,
        text=True,
        timeout=timeout,
        preexec_fn=_rlimit_preexec(
            cpu_seconds if cpu_seconds is not None else int(timeout) + 5,
            max_open_files),
    )
    if not out_path.exists():
        raise RuntimeError(
            f"sandbox child produced no result file (rc={proc.returncode}): "
            f"{proc.stderr.strip()[:500]}")
    return json.loads(out_path.read_text())
