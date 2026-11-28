"""Infer how a batch combines measured effects. Reads observations as JSON, with no native program dependency."""
import argparse
from collections import Counter
from itertools import combinations, permutations
import json
from pathlib import Path
import sys


RULES = ("maximum_per_item", "sum_per_item", "first_argument", "last_argument")


def counts(mapping):
    if not isinstance(mapping, dict) or any(type(value) is not int or value <= 0 for value in mapping.values()):
        raise ValueError("Effects must be an object mapping item IDs to positive integer counts")
    return Counter(mapping)


def combine(rule, singletons, args):
    if not args or any(arg not in singletons for arg in args):
        return None
    if rule == "first_argument":
        return dict(singletons[args[0]])
    if rule == "last_argument":
        return dict(singletons[args[-1]])
    result = Counter()
    for arg in args:
        if rule == "sum_per_item":
            result.update(singletons[arg])
        elif rule == "maximum_per_item":
            result |= Counter(singletons[arg])
        else:
            raise ValueError(f"Unknown rule {rule!r}")
    return dict(result)


def fit(singletons, observations):
    surviving = list(RULES)
    for row in observations:
        expected = counts(row["effects"])
        args = row["args"]
        if not args or any(a not in singletons for a in args):
            raise ValueError("A teaching batch must refer to measured arguments")
        surviving = [rule for rule in surviving if combine(rule, singletons, args) == expected]
    return surviving


def predict(rules, singletons, args):
    if not rules:
        return None
    options = [combine(rule, singletons, args) for rule in rules]
    return options[0] if all(option == options[0] for option in options) else None


def next_probe(rules, singletons):
    if len(rules) < 2:
        return None
    best, best_cost = None, len(rules)
    for args in permutations(sorted(singletons), 2):
        ballots = Counter(tuple(sorted(combine(rule, singletons, args).items())) for rule in rules)
        cost = max(ballots.values())
        if cost < best_cost:
            best, best_cost = args, cost
    return list(best) if best else None


def overlaps(singletons):
    for a, b in combinations(sorted(singletons), 2):
        common = sorted(singletons[a].keys() & singletons[b].keys())
        if common:
            yield {"args": [a, b], "shared": common}


def analyze(data):
    if not isinstance(data, dict) or not isinstance(data.get("singletons"), dict):
        raise ValueError("Expected an object with an observations map named 'singletons'")
    singletons = {name: counts(effects) for name, effects in data["singletons"].items()}
    observations, queries = data.get("observations", []), data.get("queries", [])
    if not isinstance(observations, list) or not isinstance(queries, list):
        raise ValueError("Teaching observations and prediction queries must be lists")
    if any(not isinstance(row, dict) for row in observations):
        raise ValueError("Each teaching observation needs arguments and effects")
    for args in [row["args"] for row in observations] + queries:
        if not isinstance(args, list) or not args or any(not isinstance(a, str) for a in args):
            raise ValueError("Each batch must be a nonempty list of argument IDs")
    rules = fit(singletons, observations)
    return {"consistent_rules": rules, "suggested_pair": next_probe(rules, singletons),
            "observed_overlaps": list(overlaps(singletons)),
            "predictions": [{"args": args, "effects": predict(rules, singletons, args)}
                            for args in queries]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input", nargs="?", type=Path, help="JSON file, or standard input if omitted")
    args = parser.parse_args()
    try:
        data = json.loads(args.input.read_text(encoding="utf-8") if args.input else sys.stdin.read())
        print(json.dumps(analyze(data), indent=2))
    except (OSError, KeyError, TypeError, ValueError) as error:
        parser.exit(2, f"Could not analyze observations: {error}\n")
