"""Execute a fixed editing and staging interface inside a fresh disposable Git repository."""
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory, gettempdir


VALUES = (b"off\n", b"on\n")


class GitFixture:
    def __init__(self, size, namespace):
        self.names = [f"{namespace}-{i:02d}.txt" for i in range(size)]
        self.temp = TemporaryDirectory(prefix="shovel-git-staging-")
        self.path = Path(self.temp.name).resolve()
        if self.path.parent != Path(gettempdir()).resolve():
            raise ValueError("Unexpected temporary repository path")
        self.env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        self.env.update(GIT_CONFIG_NOSYSTEM="1", GIT_CONFIG_GLOBAL=os.devnull, LC_ALL="C",
                        GIT_AUTHOR_NAME="Fixture", GIT_AUTHOR_EMAIL="fixture@example.invalid",
                        GIT_COMMITTER_NAME="Fixture", GIT_COMMITTER_EMAIL="fixture@example.invalid",
                        GIT_AUTHOR_DATE="2020-01-01T12:00:00Z", GIT_COMMITTER_DATE="2020-01-01T12:00:00Z")
        self.git("init", "--quiet", "--template=", "--initial-branch=trial")
        top = Path(os.fsdecode(self.git("rev-parse", "--show-toplevel").stdout.strip())).resolve()
        if top != self.path or not (top / ".git").is_dir():
            raise ValueError("Native Git did not select the disposable repository")
        for name in self.names:
            (self.path / name).write_bytes(VALUES[0])
        self.git("add", "--", *self.names)
        self.git("commit", "-qm", "initial")
        self.initial = self.git("rev-parse", "HEAD").stdout.decode().strip()

    def git(self, *arguments, check=True):
        return subprocess.run(["git", "-c", "core.hooksPath=" + str(self.path / ".git/no-hooks"),
                               "-c", "core.autocrlf=false", "-c", "gc.auto=0", "-c", "commit.gpgSign=false",
                               *arguments], cwd=self.path, env=self.env, capture_output=True, check=check)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.temp.cleanup()
