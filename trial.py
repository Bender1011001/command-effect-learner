"""Measure ordinary directory and file arguments with native Git and GNU tar in disposable repositories."""
import argparse
from collections import Counter
from contextlib import contextmanager
import gzip
from hashlib import sha256
from io import BytesIO
from itertools import permutations
import json
from pathlib import Path
import random
import subprocess
import tarfile

from effects import combine, fit, next_probe, overlaps, predict

HERE = Path(__file__).resolve().parent
from git_fixture import GitFixture


TREES = {
    "teach": ("rack/a/set.bin", "rack/a/meta.bin", "rack/a/inner/level.bin", "rack/b/set.bin",
              "rack/b/inner/phase.bin", "rack/audit/set.bin", "rack/top.bin", "loose/note.bin"),
    "holdout": ("jobs/r1/lead/data.bin", "jobs/r1/lead/time.bin", "jobs/r1/aux/data.bin",
                "jobs/r10/lead/data.bin", "jobs/r10/marker.bin", "jobs/r2/meta/data.bin",
                "jobs/r2/meta/range.bin", "jobs/label.bin", "bank/x/data.bin", "bank/x/final/stat.bin",
                "bank/xy/data.bin", "bank/top.bin", "spare/sample.bin", "spare/readme.bin"),
}
TARGETS = ("git", "tar")
EXAMPLE = ["jobs/r1/lead", "jobs/r1/lead/time.bin"]


def arg_id(name):
    return sha256(("argument\0" + name).encode()).hexdigest()[:20]


class Corpus:
    def __init__(self, repo, shape):
        self.repo = repo
        self.objects, self.blobs = {}, {}
        paths, tracked, working = set(), [], {}
        for index, name in enumerate(TREES[shape]):
            path = Path(name)
            paths.add(name)
            paths.update(parent.as_posix() for parent in path.parents if parent != Path("."))
            destination = repo.path / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            size = (0, 77, 1, 255, 1024)[index % 5]
            working[name] = random.Random(name).randbytes(size)
            if index % 3 == 0:
                baseline = working[name] if index % 6 == 0 else b"previous index contents"
                destination.write_bytes(baseline)
                tracked.append(name)
        repo.git("add", "--", *tracked)
        repo.git("commit", "-qm", "tracked fixture files")
        for name, data in working.items():
            (repo.path / name).write_bytes(data)
        self.names = {arg_id(n): n for n in sorted(paths)}
        if len(self.names) != len(paths):
            raise ValueError("Argument identifier collision")
        self.index = repo.path / ".git" / "index"
        self.initial_index = self.index.read_bytes()
        self.before = self.staged()
        self.tar_env = {k: v for k, v in repo.env.items() if k != "TAR_OPTIONS"}

    def item(self, name, data):
        fingerprint = [name, len(data), sha256(data).hexdigest()]
        key = sha256(json.dumps(fingerprint, separators=(",", ":")).encode()).hexdigest()
        self.objects[key] = fingerprint
        return key

    def staged(self):
        out = {}
        for record in self.repo.git("ls-files", "--stage", "-z").stdout.split(b"\0"):
            if not record:
                continue
            info, name = record.decode("ascii").split("\t")
            mode, blob, stage = info.split()
            if (mode, stage) != ("100644", "0"):
                raise ValueError("Expected ordinary staged files")
            if blob not in self.blobs:
                self.blobs[blob] = self.repo.git("cat-file", "blob", blob).stdout
            out[name] = self.item(name, self.blobs[blob])
        return out

    def observe(self, target, args):
        names = [self.names[key] for key in args]
        if target == "git":
            self.index.write_bytes(self.initial_index)
            self.repo.git("add", "--", *names)
            after = self.staged()
            if self.before.keys() - after.keys():
                raise ValueError("A tracked file disappeared")
            return {item: 1 for name, item in after.items() if self.before.get(name) != item}
        if target != "tar":
            raise ValueError("Unknown target")
        result = subprocess.run(["tar", "-cf", "-", "--", *names], cwd=self.repo.path, env=self.tar_env,
                                capture_output=True, check=True)
        counts = Counter()
        with tarfile.open(fileobj=BytesIO(result.stdout), mode="r:") as archive:
            for member in archive:
                if member.isdir():
                    continue
                if not member.isfile() and not member.islnk():
                    raise ValueError(f"Unexpected archive member type for {member.name}")
                counts[self.item(member.name, archive.extractfile(member).read())] += 1
        return dict(counts)

    def singles(self, target):
        return {key: self.observe(target, [key]) for key in sorted(self.names)}


@contextmanager
def corpus(shape):
    with GitFixture(1, "control") as repo:
        yield Corpus(repo, shape)


def challenges(keys):
    keys = sorted(keys)
    yield from (list(pair) for pair in permutations(keys, 2))
    rng = random.Random(93017)
    for width in (3, 5, 8):
        seen = set()
        while len(seen) < 40:
            batch = tuple(rng.sample(keys, width))
            if batch not in seen:
                seen.add(batch)
                yield list(batch)


def write(path, data):
    raw = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    with path.open("xb") as stream:
        stream.write(gzip.compress(raw, mtime=0) if path.suffix == ".gz" else raw + b"\n")


def read(path):
    raw = path.read_bytes()
    return json.loads(gzip.decompress(raw) if path.suffix == ".gz" else raw)


def digest(path):
    return sha256(path.read_bytes()).hexdigest()


def forecast(out):
    training = {}
    with corpus("teach") as fixture:
        for target in TARGETS:
            singles = fixture.singles(target)
            observations = []
            while True:
                rules = fit(singles, observations)
                pair = next_probe(rules, singles)
                if pair is None:
                    break
                observations.append({"args": pair, "effects": fixture.observe(target, pair)})
            training[target] = {"singletons": singles, "observations": observations, "rules": rules}
    held = {}
    with corpus("holdout") as fixture:
        for target in TARGETS:
            singles = fixture.singles(target)
            rows = [{"args": batch, "effects": predict(training[target]["rules"], singles, batch)}
                    for batch in challenges(singles)]
            held[target] = {"singletons": singles, "rows": rows}
            print(target, "training singletons", len(training[target]["singletons"]), "chosen pairs",
                  len(training[target]["observations"]), "held-out singletons", len(singles), "forecasts", len(rows),
                  "surviving rules", training[target]["rules"])
    path = out / "predictions.json.gz"
    write(path, {"training": training, "holdout": held})
    write(out / "seal.json", {"sha256": digest(path)})


def grade(out):
    path = out / "predictions.json.gz"
    seal = read(out / "seal.json")["sha256"]
    if digest(path) != seal:
        raise ValueError("Frozen predictions changed")
    saved = read(path)
    totals, native, example = {}, {}, {}
    with corpus("holdout") as fixture:
        for target in TARGETS:
            held = saved["holdout"][target]
            singles = held["singletons"]
            if singles != fixture.singles(target):
                raise ValueError(f"Changed starting observations for {target}")
            counts, rows, errors = Counter(), [], []
            for row in held["rows"]:
                args = row["args"]
                observed = fixture.observe(target, args)
                rows.append({"args": args, "effects": observed})
                counts["commands"] += 1
                counts["exact"] += row["effects"] == observed
                counts["withheld"] += row["effects"] is None
                union = combine("maximum_per_item", singles, args)
                added = combine("sum_per_item", singles, args)
                counts["with_shared_output"] += union != added
                counts["always_deduplicate_wrong"] += union != observed
                counts["always_add_counts_wrong"] += added != observed
                if row["effects"] != observed and len(errors) < 3:
                    errors.append({"args": args, "expected": row["effects"], "actual": observed})
                if [fixture.names[key] for key in args] == EXAMPLE:
                    example[target] = {fixture.objects[item][0]: count for item, count in observed.items()}
            totals[target] = {**counts, "first_differences": errors, "overlapping_pairs": len(list(overlaps(singles))),
                              "zero_effect_singletons": sum(not effects for effects in singles.values())}
            native[target] = rows
            print(target, dict(counts))
        native["argument_names"] = fixture.names
        native["observed_items"] = fixture.objects
        versions = {"git": fixture.repo.git("--version").stdout.decode().strip(),
                    "tar": subprocess.check_output(["tar", "--version"]).decode().splitlines()[0]}
    write(out / "native.json.gz", native)
    write(out / "results.json", {"versions": versions, "forecast_sha256": seal,
                                 "native_sha256": digest(out / "native.json.gz"),
                                 "scores": totals, "example_args": EXAMPLE, "example_outputs": example})
    if any(v["exact"] != v["commands"] for v in totals.values()):
        raise SystemExit(1)


def readback(out):
    with corpus("holdout") as fixture:
        repo = fixture.repo
        repo.git("add", "--", *EXAMPLE)
        changed = repo.git("diff", "--cached", "--name-only", "--", *EXAMPLE).stdout.decode().splitlines()
        child = EXAMPLE[-1]
        staged_bytes = repo.git("show", ":" + child).stdout
        if changed != [child] or staged_bytes != (repo.path / child).read_bytes():
            raise ValueError("Independent staging readback disagrees on the edited child")

        def listed(args):
            archive = subprocess.run(["tar", "-cf", "-", "--", *args], cwd=repo.path, env=fixture.tar_env,
                                     capture_output=True, check=True).stdout
            names = subprocess.run(["tar", "-tf", "-"], cwd=repo.path, env=fixture.tar_env, input=archive,
                                   capture_output=True, check=True).stdout.decode().splitlines()
            return [name for name in names if not name.endswith("/")]

        repeated = listed(EXAMPLE)
        pair = ["jobs/r1/lead/data.bin", child]
        forward, backward = listed(pair), listed(pair[::-1])
        if Counter(repeated) != Counter([*pair, child]) or forward != pair or backward != pair[::-1]:
            raise ValueError("Independent tar listing disagrees on repetitions or order")
        write(out / "readback.json", {"args": EXAMPLE, "git_staged_paths": changed,
                                       "git_staged_child_sha256": sha256(staged_bytes).hexdigest(),
                                       "tar_regular_names": repeated, "tar_forward": forward, "tar_reversed": backward})


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    actions = {"forecast": forecast, "grade": grade, "readback": readback}
    parser.add_argument("stage", choices=actions)
    parser.add_argument("--out", type=Path, default=HERE / "evidence")
    args = parser.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)
    actions[args.stage](args.out)
