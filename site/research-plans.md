# Research plans

Use a plan to decide what the review should cover before searching. Preview
is local and deterministic: it does not start a run, call a model, or send
queries to providers. Plan approval and approval of individual papers are
separate decisions. A [supplemental query proposal](supplemental-discovery.md)
is scoped to one later search round. Approving it neither edits the initial
plan nor authorizes any papers.

## Choose a profile

| Profile | When to use it |
| --- | --- |
| General | Start a new topic with a suggested eight-section outline. |
| Custom | Start from the same editable template and supply your own headings and assessment criteria. |
| Memory | Use the original agent-memory survey and fixed structure. A direct start without a plan keeps the previous behavior. |

The local Memory writer keeps its original manuscript template even when a
plan supplies new discovery queries. Use General or Custom to change the
outline and review criteria.

## Workbench

1. Open the new-run dialog, select **General** or **Custom**, and enter a topic.
2. For discovery only, leave the corpus path empty. For an offline review,
   turn off discovery and provide a local JSON corpus for your topic.
3. Choose **Preview plan**. Edit the questions, keywords, queries, selection
   criteria, section titles and rubric, one entry per line. Changing the topic
   or profile requires another preview.
4. Confirm the plan and start the run. Edits reset the approval checkbox.
5. Inspect **Research plan** and **Agent timeline** in the selected run.
   The Review Synthesizer entry lists the three reports it received: citation
   audit, domain review and structure review.
   If discovery is enabled, resolve all pending candidates before resuming.
   Without seed papers, approve at least one candidate or retry initial discovery.
6. If you enabled supplemental research, inspect **Research progress**.
   Manual mode asks about new queries after review. Decide, then resume.

## CLI

Generate a new JSON file. The command refuses to overwrite an existing file.

```bash
literature-review plan --profile general \
  --topic "Reinforcement Learning for Robotics" --output robotics.json
```

Inspect or edit the file before approving. For example, replace a broad
question with "Which policies transfer from simulation to physical robots?"
and add a search query for sim-to-real transfer.

```bash
literature-review start --topic "Reinforcement Learning for Robotics" \
  --plan robotics.json --approve-plan --discover --providers arxiv --max-results 5
```

For an offline run, replace the discovery flags with
`--corpus /path/to/robotics-papers.json`. A seed corpus is a JSON array of
records with `citation_key`, `title`, `authors`, `year`, `venue`, HTTPS `url`,
`category`, `contribution`, `evidence` and `tags`. Use unique citation keys and
arrays for authors and tags. Seed records are treated as already approved.

## Plan contract

Version 1 requires a matching topic and nonempty lists for `questions`,
`keywords`, `queries`, `inclusion_criteria`, `exclusion_criteria`, `sections` and
`rubric`. Use up to eight queries, each at most 300 characters. Provide
3–16 unique plain section titles (case-insensitive, up to 120 characters
each, no `#`), beginning with **Abstract** and ending with **References**.
Keep the version and profile fields. Do not pass separate
`--query` options with a plan. The equivalent Workbench command uses
`--plan-json` instead of a local file.

Discovery uses the queries and keyword overlap. Human reviewers apply the
inclusion and exclusion criteria. The deterministic Writer summarizes
approved metadata and contribution notes; it cannot infer empirical results
from a title. Rubric coverage is a heuristic. Enable [PDF verification](reliability.md)
and check source passages before relying on the findings.

The submitted snapshot stays with the run. Editing your original plan file
does not change it. Start a new run for a different plan. Keep private notes
and credentials out of the plan: the equivalent CLI, audit artifacts and
enabled model agents may include its contents.
