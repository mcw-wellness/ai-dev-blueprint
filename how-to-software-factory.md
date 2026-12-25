# How to run a software factory

One expensive agent acts as product manager and delegates everything else: research, plans, code, reviews, tickets,
documentation and videos each go to the cheapest model that does them well. The product grows feature by feature,
and every feature ships with its test, its page and its video.

Origin: Almir, 2026-12-18, building a property management system to parity with the low-budget tools of its market in
one evening (project rules: the `product-manager` skill of the marketing repository, the build rules in that product's spec).
Use this playbook when a product is built feature by feature against a market of existing tools. It is opt-in per
project; a project's own `AGENTS.md` says whether it runs this way.

## The line

```
feature database ─► analysis ─► build order ─► tickets ─► per feature: plan ─► review ─► tests+code ─► review
                                                                   └─► end-to-end test ─► tour ─► video + screenshots ─► page
```

1. **Research into a feature database.** For every competing tool: prices and features, with source link and date.
   Status per feature and product: live, partial, designed, no, not found. Our own row is corrected from the code,
   not from memory, every time something is merged.
2. **Analysis across tools and features.** How many tools offer each feature on their cheapest plan; which features
   everybody has and we lack; where we are alone; what to skip. Data gaps are listed, not hidden.
3. **Build order.** One ordered proposal with the smallest useful first version of each feature in one line.
   The owner decides once; the product manager does not bring a menu.
4. **Tickets.** One per feature, in build order, each with: what, for whom, how many tools have it, the smallest first
   version, what is left out, and what "done" means (below).
5. **Build, per feature.** Plan → plan review → tests first → code → code review → merge. One plan per feature, not
   per slice.
6. **Document, per feature.** End-to-end test and tour from the same steps; the tour produces the video and the
   screenshots; the feature's page gets video, screenshots and explanation.

## Who does what

| Work | Model | Why |
|---|---|---|
| Product manager: reads results, decides, delegates | the main session | expensive, so it writes almost nothing itself |
| Research, collecting facts | Sonnet, GPT Luna | cheap; facts with links need no top model |
| Feature database load and analysis | Opus lead with Sonnet helpers | judgement on top of bulk reading |
| Plan of a feature | Fable | best at what to leave out and what bites later |
| Review of the plan | GPT Astra | another vendor catches what the planner assumes |
| Driving a build, cutting slices | Opus | judgement, not brilliance |
| Tests and code | Sonnet, one writer at a time per worktree | cheap and fine when the plan is good |
| Review of the code | GPT Astra; for risky features Fable too | risky = money, messages to people, authorities |
| Tours, videos, documentation pages | Sonnet | mechanical once the steps exist |

In doubt the product manager asks Fable and GPT Astra, not the owner.

## Rules of the line

- **KISS and YAGNI first.** Build the 20% of functionality that 80% of customers need; the yardstick is what the
  cheap tools of the market offer. Anything else waits until a customer asks.
- **Speed is a project choice.** A project may declare „fast over perfect": one review round, fix what is wrong, move
  on, an occasional snag is fine. It never loosens the rules on money, live data, authorities, or anything that
  cannot be undone, and it does not apply to a project that has not declared it.
- **Important flows have end-to-end tests** in Playwright, in the repo, on a throwaway local database, never on live
  data. The suite refuses to start against a remote database.
- **Test and tour from the same steps.** Each flow's steps are written once. The test runs them fast and asserts;
  the tour runs them slowly, paced to the narration, records the video and takes the screenshots. When the screen
  changes, one command re-makes video, screenshots and page; a broken tour means the documentation is stale.
- **Narration and captions are text files per language**, so a translated video is a re-run, not a re-recording.
- **Voice-overs come from one chosen studio voice**, the same for all languages; never a built-in operating-system
  voice or local text-to-speech. Generated lines are cached by a hash of text and voice.
- **Videos live in blob storage, public, never in the repo or the application**; pages reference them by URL, with a
  content hash in the name. Videos in the repo make every deploy slower.
- **Documentation pages copy the structure of a popular help centre**: the answer first, the video on top, numbered
  steps with the button names in bold and a screenshot under each, „what can go wrong", how the same thing is done
  elsewhere, related features, a sidebar with search. All text in the site's translation structure.
- **Agents work in worktrees, on their own branch**, and report numbers they ran themselves.
- **Before a branch merges: the test pass of every product the change touches, on the merged state, and it merges
  only when the pass is green.** Each product has its whole pass as one command that runs on spot machines
  ([tools/spot-test](tools/spot-test/README.md)); a repository with several products has one command over them that
  asks git what changed and runs only those passes, side by side. A whole pass of everything stays on demand.
  Measured the day the rule was written: 3 to 8 minutes and 1 to 7 US cents a pass. Why (Almir 2026-12-25, after
  each product got its one-command pass): „lets document and script this we should than run the tests as needed".
- **On the cloud box: one agent per Jira ticket**, wound down and deleted when the ticket is finished
  ([how-to-cloud-agent.md](how-to-cloud-agent.md), „Work on the box").
- **Done means live.** The feature's page is published on the product's public website, listed in its help index,
  and checked there: the page opens, the video plays from its URL. A page that exists only in a branch or a build
  does not count.
- **Done means translated.** Page, captions and voice-over exist in every language of the project's language list.
  Each project states its list (one product: English, German, Italian, Spanish, Portuguese; another: the same
  plus Croatian). Who decided: Almir, 2026-12-23, after one product had 34 help pages in English only.
- **A feature is done** when it is merged with unit tests and an end-to-end test, reviewed, its ticket updated, and
  its page shows video with voice-over, screenshots and explanation, live on the website and in every language of
  the project's list.
- **A feature gets a feature branch with its Jira ticket in the name** (`feat/VAULT-103-passkeys`). A branch for
  anything else without a ticket needs Almir's approval.
- **Done ends with closing.** Whoever opened the branch finishes it: merged, pushed, deployed, the feature's status
  updated in the feature database, the Jira ticket closed, the worktree removed, the local and the remote branch
  deleted. A fix or documentation ticket closes the same way, with only the parts of „a feature is done" that apply
  to it.
- **Where a project has a checker, the checker closes.** The builder ends with a pull request and its evidence
  list; a separate agent that did not build it checks that every step happened
  ([skills/how-to-check-finished-work](skills/how-to-check-finished-work/SKILL.md)), merges and closes the ticket.
  Who decided: Almir, 2026-12-25, after the agent that wrote the code had also been the one to decide it was
  finished.
- **A daily sweep cleans up old worktrees and branches**: the `worktree-sweep` skill
  ([skills/worktree-sweep](skills/worktree-sweep/SKILL.md)) removes worktrees that lose no work and were not touched
  for 24 hours, deletes merged local branches, and names the rest with their ticket.

  Who decided: Almir, 2026-12-24, after one machine held 56 worktrees, 31 of them finished work nobody had removed,
  and about a third of the branches had no ticket in their name: „I want to reduce the number of open branches and
  work trees".

## What stays with the owner

Spending money, anything sent in the owner's name, and anything that cannot be undone. Full auto mode, when the owner
grants it for a project, covers deciding the order, creating tickets, building, pushing, merging and deploying: a
feature is deployed to the live system once its documentation is done and its ticket is closed („thats not my job",
Almir 2026-12-18). Before a deploy: tests green, migrations checked against the live database, settings in place,
rollback known; after it: one real run on the live system.

## Briefing an agent

Every brief carries: the goal and what is already ruled out; the worktree and branch; the files to read first; the
rules above that apply; the safety limits of the project in full words; what to check before reporting; and the
exact report wanted (short, with numbers the agent ran itself, what was left out, what failed).
