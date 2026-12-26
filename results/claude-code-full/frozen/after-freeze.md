# Written after the freeze: deviations, a note and the run log

## Deviation 1 (about 10:20Z, before any chat but 206 and 207 was graded)
The grading message carried the full test files (up to 27 KB), which the helpers could not send 310 times. It now
tells the chat to fetch the same checks from this repository (commit c33f550f, the branch tip that restores
bench/claude-code/checks) into a temporary folder and run them. Same runner, same tests, same moment; only the delivery
changed. Plan v1 kept as runplan-full-v1.jsonl. The helpers also read only the newest result before grading.

## Deviation 2 (about 10:25Z)
The first chats (1-8, 51-58, 101-102, 206-207) were created without naming an environment, so they ran in the
account's Default environment, where the plugin is not installed and both arms are the same. They are discarded
(kept apart as *-default-env.jsonl) and run again in the "carpool" environment, where the pilot ran. Starts refused by
the account's limit on running sessions are archived and tried again after 5 minutes; a refused start never ran, so
this changes no measurement.

## Note (about 10:30Z)
The mode rule gives 53 interactive projects (chats 1-106) and 102 queued (107-310).

## Log
- Chats 110-113: at the running-session limit the grading message was accepted but no turn started, so it was sent
  again; the recorded cost is from before grading. Chat 115 (queued) got step 2 3.5 minutes after it was created.
- The limit is on running containers (org_container_limit, "Too many tasks at once"); an idle chat gives up its
  container. Waking a chat for its grade (151-154) or its step 2 can be refused until one frees; the message is sent
  again. Recorded cost is unchanged by this; an interactive pause can only grow past 65 minutes.
- Chats 17-19 got a one-line retry message before step 2 ran (their pause was 87-95 minutes); 23, 24 and 28 got it
  before grading. From now on a stalled chat gets only that fixed line, never a second copy of its message. The
  analysis is also reported without the pairs that got a retry before step 2.
- Chats 7-14 (four pairs, both arms) got step 2 twice in one turn, sent again at 11:59Z after the first copy stalled
  at the container limit; their grade was also sent twice. They join the pairs left out of the check below.
- Check without perturbed pairs: projects whose chats got anything extra before step 2 ended (7-14, 17-20) are left
  out and the analysis is run again.
- Chats 36 and 39 got a different one-line retry message together with step 2; they join the perturbed list
  (drop list now 7-14,17-20,36,39). Chats 29-34 and 37-38 got retry lines only before grading.
- Chat 211 (queued) got step 2 5 minutes after it was created, as 115 did at 3.5 minutes; both are inside the cache's
  life, so they stay in, and the check without perturbed pairs also leaves them out (drop list 7-14,17-20,36,39,115,211).
- Chats 61, 67, 68 and 70 got the retry line while step 2 waited for a container, so it ran with step 2. From here the
  check without perturbed pairs takes its list from verify_steps.py (any extra message before step 2 ended, plus
  7-14, 36, 115 and 211), not by hand.
- Grading audit: result events of every all-arm grading turn; turns with more than 8 model calls are read in full (309: a safety read of the check before one run, no edit).
