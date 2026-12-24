"""A clean fork point for CLIs whose setup through parser construction is static.

Only use this for explicit opt-ins. No tests, requests, command state or test
results run in the template. Every parse, command and exit runs in a new PID.
"""

import argparse
import atexit
import gc
import json
from multiprocessing.util import Finalize
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile


def serve():
    fds = list(map(int, sys.argv[1:4]))
    sys.argv = sys.argv[4:]
    sys.path[0] = os.path.dirname(sys.argv[0])
    parse = argparse.ArgumentParser.parse_args

    def start(parser, args=None, namespace=None):
        argparse.ArgumentParser.parse_args = parse
        if args is not None and args != sys.argv[1:]:
            raise RuntimeError('CLI no longer parses sys.argv')
        # The recorder imports its other commands lazily. Warm only code and
        # the content-checked installation digest, never a workspace or schema.
        if Path(sys.argv[0]).name in ('run.py', 'quality.py', 'recover.py', 'intake.py') and (
                Path(sys.argv[0]).with_name('persistence.py').is_file()):
            import decisions, lifecycle, persistence, planning, quality, run
            decisions.resolver()
            if Path(sys.argv[0]).parent.parent.name == 'orchestrating-work':
                import amp_cards, binding, findings, intake, launch_policy, presentation, resources, routing
                binding.fingerprint(binding.SKILL)
        gc.collect()
        gc.freeze()
        for line in sys.stdin.buffer:
            argv, cwd, env, capture_stderr = json.loads(line)
            pid = os.fork()
            if pid:
                _, status = os.waitpid(pid, 0)
                print(os.waitstatus_to_exitcode(status), flush=True)
                continue
            for target, fd in enumerate(fds):
                if target != 2 or capture_stderr:
                    os.dup2(fd, target)
                os.close(fd)
            os.chdir(cwd)
            for name in os.environ.keys() - env.keys():
                del os.environ[name]
            os.environ.update({k: v for k, v in env.items() if os.environ.get(k) != v})
            sys.argv[:] = argv
            if args is not None:
                args[:] = argv[1:]
            return parse(parser, args, namespace)
        os._exit(0)

    argparse.ArgumentParser.parse_args = start
    try:
        runpy.run_path(sys.argv[0], run_name='__main__')
        status = 0
    except SystemExit as exc:
        status = exc.code
        if status is not None and not isinstance(status, int):
            print(status, file=sys.stderr)
            status = 1
    # Run normal exit handlers and flush, but don't traverse the entire
    # interpreter heap just to release a fork's copy-on-write pages.
    atexit._run_exitfuncs()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(status or 0)


class ForkCLI:
    def __init__(self, args, kw):
        self.files = [tempfile.TemporaryFile() for _ in range(3)]
        fds = [f.fileno() for f in self.files]
        self.process = subprocess.Popen([*args[:2], __file__, *map(str, fds), *args[2:]],
                                        cwd=kw.get('cwd'), env=kw.get('env'), pass_fds=fds,
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE)
        Finalize(None, self.close, exitpriority=0)

    def close(self):
        self.process.stdin.close()
        self.process.wait()
        self.process.stdout.close()
        for f in self.files:
            f.close()

    def call(self, args, kw):
        stdin, stdout, stderr = self.files
        for f in self.files:
            f.seek(0)
            f.truncate()
        if kw.get('input'):
            stdin.write(kw['input'])
            stdin.seek(0)
        env = kw.get('env')
        capture_stderr = kw.get('capture_output') or kw.get('stderr') == subprocess.PIPE
        request = [list(map(os.fsdecode, args[2:])), os.path.abspath(kw.get('cwd') or '.'),
                   dict(os.environ if env is None else env), capture_stderr]
        self.process.stdin.write(json.dumps(request).encode() + b'\n')
        self.process.stdin.flush()
        reply = self.process.stdout.readline()
        if not reply:
            raise RuntimeError(f'{args[2]} fork server stopped: {self.process.wait()}')

        def read(f):
            f.seek(0)
            value = f.read()
            return value.decode().replace('\r\n', '\n').replace('\r', '\n') if kw.get('text') else value

        result = subprocess.CompletedProcess(args, int(reply), read(stdout), read(stderr) if capture_stderr else None)
        if kw.get('check'):
            result.check_returncode()
        return result


def install(scripts, names):
    """Use only the captured form of subprocess.run used by these fixtures."""
    if sys.platform != 'linux' or not names or getattr(sys.flags, 'safe_path', False):
        return
    launch = subprocess.run
    entries = {str(scripts / name) for name in names}
    servers = {}

    def sources():
        with os.scandir(scripts) as files:
            return {f.name: Path(f.path).read_bytes() for f in files if f.name.endswith('.py') and f.is_file()}

    original = sources()

    def captured(args, *pos, **kw):
        if (not isinstance(args, list) or len(args) < 4 or args[:2] != [sys.executable, '-B']
                or str(args[2]) not in entries or pos
                or kw.keys() - {'text', 'check', 'capture_output', 'env', 'cwd', 'input', 'stdin', 'stdout', 'stderr', 'timeout'}
                or kw.get('timeout') is not None or kw.get('stderr') not in (None, subprocess.PIPE)
                or not (kw.get('capture_output') or kw.get('stdout') == subprocess.PIPE)
                or (kw.get('capture_output') and (kw.get('stdout') is not None or kw.get('stderr') is not None))
                or (kw.get('input') is not None and (kw.get('stdin') is not None or kw.get('text')))
                or kw.get('stdin') not in (None, subprocess.DEVNULL) or isinstance(kw.get('input'), str)
                or any(isinstance(arg, bytes) for arg in args) or sources() != original):
            return launch(args, *pos, **kw)
        entry = str(args[2])
        if entry not in servers:
            servers[entry] = ForkCLI(args, kw)
        return servers[entry].call(args, kw)

    subprocess.run = captured


if __name__ == '__main__':
    serve()
