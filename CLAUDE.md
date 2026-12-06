# bowdler

## Never show filter words

Do not write any word or phrase that the rules filter out (the words in
`rules/*.yaml`) in chat replies, questions, summaries, examples, or
commit messages. This includes quoting transcript lines that contain
them.

- Refer to a match by its rule `name` (for example `g-d-fused`) or by
  its timestamp.
- When transcript context is needed, mask each filtered word as
  `[cut]`, e.g. `[cut] it, Donut, I said.`
- In tests and docs, use neutral stand-ins such as `darn` or `heck`.
- Editing the rules files themselves is fine. Do not echo their word
  lists back.

**Why:** the user does not want to see these words; filtering them out
is the point of this project.
