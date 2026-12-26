# Test 2b: does the fixed counting hold on tasks it has never seen? (frozen before any run)

Fixed rule (the band at efbfff9): each main request, the tool definitions Carpool takes out (T = 5,070 tokens) count
read at the plan's read weight if the request read the cache, else written (1); the cut skill text (K = 3,882
characters / 2.97 = 1,307 tokens) counts read only once the request's cache read exceeds what the chat's first request
read plus K, else written. Predicted share S / (W + S), plan units at the point weights (read 0.03, output 4).

Band range: the 9 plan-meter weight pairs x size factors 0.9 and 1.1.
Widened range, declared now from Test 2's residuals: the band range plus 2 points on each side, for Claude doing
slightly different work from one run to the next.

Tasks: the first 10, sorted by name, of bugfix_large2 and bugfix_large3 together (none used in Test 2 or in fitting the
rule). Same prompt, model (sonnet), tools, arms, coin and hidden checks as Test 2. Order alternates as in Test 2.
Warm-up, not scored: one run per arm on runsum_large first, so both arms start with the start-up cached, as a user's
chats do; this removes the cold-start artifact Test 2's first run had.

Scored once, after all runs:
1. Calibrated if at least 8 of 10 realized savings lie inside the widened range (also reported: inside the band range).
2. Pooled realized 1 - sum W_policy / sum W_control against the pooled prediction.
3. Requests per arm and hidden checks passed per arm.
If 1 passes, the band ships the widened range; if not, the band's range is not called calibrated.

Stop rule: stop starting runs once the runs so far cost more than USD 8 at list price.
