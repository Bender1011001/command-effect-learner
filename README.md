# Command effect learner

This experiment asks which observable items an argument changes, and what happens if two arguments affect the same item. The learner receives opaque IDs for arguments and output items. It can ask for results from pairs that distinguish its remaining rules. It can run offline on observations from either application.

Run `python3 -B effects.py observations.json` on the included example. The response gives the predicted item counts and, when possible, the next pair of arguments worth measuring. The learner has four supplied rules. Its output describes visible effects of commands whose arguments were measured individually.

## Results

Give a command a directory and a file inside it. Git staged the edited file once. GNU tar put it into the archive twice. The same learner selected the appropriate rule for each program. A separate readback used `git diff --cached` and `git show` to identify the staged change and its contents, and GNU tar's own listing to confirm both copies. [Readback](evidence/readback.json)

| Native program | Teaching inputs measured individually | Pairs chosen by the learner | New inputs measured individually | Held-out batches matching every observed item and count |
|---|---:|---:|---:|---:|
| Git 2.43.0 | 15 | 2 | 27 | 822 / 822 |
| GNU tar 1.35 | 15 | 2 | 27 | 822 / 822 |

The 15 teaching inputs gave 105 possible unordered pairs. In Git, 20 pairs shared an output item. In tar, 23 did. In each program the learner chose one disjoint pair and one overlapping pair. The disjoint pair tested whether both arguments contributed. The overlapping pair distinguished keeping one shared item from counting it twice. [Frozen teaching queries](evidence/predictions.json.gz)

The 27 new inputs gave **351 unordered pairs**. Of those, **39 in Git and 46 in tar** shared at least one visible output item when each argument was measured alone. The grader then checked all 702 ordered pairs, plus 40 cases each at widths three, five and eight. [Frozen predictions](evidence/predictions.json.gz) · [Native observations](evidence/native.json.gz)

- Always adding counts would have mispredicted 155 of the 822 Git batches. [Scores](evidence/results.json)
- Always deduplicating would have mispredicted 174 of the 822 tar batches. [Scores](evidence/results.json)
- Three clean files produced no visible staging change when named alone. An unchanged index could not reveal whether Git inspected those files. [Scores](evidence/results.json)

The experimenter supplied the candidate arguments, the two output readers and four possible rules. The learner received no original paths, parent/child relationships or program names. Output identity represented a file's path, byte length and SHA-256 digest. The Git reader already exposes one normal staged entry per path. The tar reader preserves repeated members. What the learner inferred was how to predict each program's batch from its isolated observations. Reversing two filename arguments produced the same tar counts and reversed the actual archive order, showing a property outside the prediction. A clean rerun reproduced the five evidence files byte for byte. [Native listings](evidence/readback.json)

## Test design

Use native Git staging and GNU tar archive creation on ordinary files under two different directory layouts. Include nested directories, same-named files in different places, binary and empty payloads, and a mix of clean, modified and untracked files. Use successful batches of distinct literal files or directories. For Git, observe changes to the staged file contents compared with a restored starting index. For tar, read the archive and count each occurrence of a regular filename and its contents. Directory records, member order and timestamps are outside this test.

Measure all single arguments in the teaching layout. Offer four combining rules for the observed items. A batch could retain the maximum count for each item, sum its counts, use the first argument alone or use the last alone. Query a pair only if the remaining predictions differ. Hold the learned rule fixed on the second layout and allow one isolated measurement for each new argument. Hide all path strings, the directory tree and the target identity from the learner. Save the model and predictions before running any combined command on the second layout.

Grade every ordered pair of distinct arguments on the second layout, plus 40 unique cases each of width three, five and eight. Report complete item-and-count matches, disagreements with always deduplicating or always adding counts, and abstentions. A singleton with no visible effect reveals nothing about which files the application read. A prediction here describes the observable selected for that program.

## Use the learner on observations

`effects.py` uses the Python standard library. Put a set of observations like the following in `observations.json` and run `python3 -B effects.py observations.json`. On Windows, use `python` in place of `python3` throughout. The learner also accepts a JSON object from standard input.

```json
{
  "singletons": {"A": {"record-1": 1, "record-2": 1}, "B": {"record-2": 1}},
  "observations": [{"args": ["A", "B"], "effects": {"record-1": 1, "record-2": 2}}],
  "queries": [["B", "A"]]
}
```

Here the learner reports that A and B both affect `record-2`. The teaching batch distinguishes summing counts from the other rules. The query predicts one occurrence of `record-1` and two of `record-2`. With less teaching data, the output supplies a proposed separating pair when one is available. It returns `null` for a prediction when the surviving rules disagree or a requested input has never been measured. An empty rule list means the observations contradicted every supplied rule. [Standalone learner](effects.py)

## Reproduce the native experiment

Use Python 3.11 or later, Git and GNU tar. The included fixture creates disposable repositories. From this directory, run the following with an unused output directory so the archived evidence is preserved.

```console
python3 -B trial.py forecast --out reproduced
python3 -B trial.py grade --out reproduced
python3 -B trial.py readback --out reproduced
```

The code and generated test observations use the [MIT license](LICENSE).
