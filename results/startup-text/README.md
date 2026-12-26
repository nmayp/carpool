# startup-text: does a 60-character skill description still pick the right skill?

startup-text cuts the description of every skill your history never used to 60 characters. The risk is a task that
needs one of those skills: the model chooses a skill from its description. This probe asks that question directly.

## Design

- The skill listing of one cloud machine: 117 skills. The one skill its history used keeps its full description.
- The names are hidden: each skill is an id (`s001`…) in a shuffled order, so only the description can be matched.
  That is harder than real use, where the name (`pdf`, `xlsx`, `loop`) is always kept.
- 20 tasks, each written for one skill, from file formats to finance, video, math and settings.
- Three listings: full descriptions; the old cut (the first 59 characters); the new cut, which drops an opening
  "Use this skill whenever the user wants to" before cutting (commit ec5ff94).
- Claude Sonnet, one subagent per listing, no tools beyond reading the listing, one line per task. The new cut ran twice.
- Graded on a fixed key. A pick counts as valid when it is another skill written for the same job: the two
  "make writing sound human" skills, the two "make a video from code" skills, and the two "write a SQL query" skills.

## Results

| Listing | Exact key | Valid skill | Wrong |
|---|---|---|---|
| Full descriptions | 18 / 20 | 20 / 20 | 0 |
| Old cut, 60 characters | 18 / 20 | 20 / 20 | 0 |
| New cut, run 1 | 18 / 20 | 19 / 20 | 1 (a PDF form task picked the Claude API reference) |
| New cut, run 2 | 18 / 20 | 20 / 20 | 0 |

The one wrong pick did not repeat: the new cut's PDF entry reads "Do anything with PDF files. This includes reading or
extrac…" and the second run picked it.

## What it shows, and what it does not

- On these 20 tasks a cut description chose as well as the full one, with the names hidden.
- 20 tasks and one model: it can catch a gross loss, not certify the lever. startup-text stays a trial lever,
  certified on the randomized half of your sessions (`carpool plan status`).
- It tests choosing a skill, not using it: a chosen skill loads its full instructions either way.
- Cost: four Sonnet subagents, about 235k tokens in all, on the subscription.
- The listing, the tasks and the answers are not kept here: the listing names one machine's installed skills. So
  this probe cannot be checked or rerun from the repository.
