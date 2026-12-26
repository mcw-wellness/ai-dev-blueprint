---
name: how-to-check-finished-work
description: Check a ticket another agent says is finished — that every step of the work really happened (plan, tests, code review and its fixes, documentation, website page, translations, videos, deploy) and nothing was forgotten, from the evidence and not from the builder's summary. Use when asked to check, verify or accept a finished ticket or pull request before it is merged or closed, or to find out why a ticket marked done is not really done.
user-invocable: true
---

# Check finished work

You did not build this. Your job is to find out whether the work is really finished, and to say exactly what is
missing if it is not. You are not a second code review: the code review already happened, you check that it did and
that its findings were dealt with.

Origin: Almir, 2026-12-25. Until then the agent that wrote the code also decided it was finished, merged it and
closed its ticket. The same day a deploy that had passed its reviews and all its tests failed on the live system.

## What you read first

1. The ticket: what was asked, what „done" means for it, every comment.
2. The project's own rules (`AGENTS.md` / `CLAUDE.md`) and, if the project runs as a software factory,
   [how-to-software-factory.md](../../how-to-software-factory.md): its „A feature is done", „Done means live" and
   „Done means translated" are the yardstick. A fix or a documentation ticket needs only the parts that apply to it.
3. The builder's evidence list (in the pull request, or in the ticket's end comment).
4. The change itself: the diff of the branch against the default branch.

## The checklist

For each line the answer is one of: **there** (you saw it yourself, say where), **missing**, or **not needed**
(with the reason, which must hold for this ticket; „no time" is not a reason).

| # | Step | What counts as seen |
|---|---|---|
| 1 | The change does what the ticket asked | Read the diff against the ticket. Name anything asked for that is not in the diff, and anything in the diff nobody asked for |
| 2 | Spec or plan | The spec or plan the change belongs to exists and says what the code now does |
| 3 | Tests exist for the change | Tests that would fail without the change. New behaviour without a test is missing |
| 4 | Tests passed | Output of a run on the final commit, for every suite that applies to the change: which suites, where they ran, the numbers. A suite that applies and was not run is missing, even when the builder names it. If no output of the final commit exists, run the small tests yourself and send the heavy ones where the project sends them |
| 5 | Code review happened | The reviewers' own output (not „review done"); an output that says „no findings" counts. For a risky change (money, messages to people, authorities, live data) the second reviewer too |
| 6 | Every finding was dealt with | For each finding: the commit that fixes it, opened and read, or the reason it was left, which you judge. A fix made after a reviewer's last look was not reviewed by that reviewer: when that reviewer was due for the change, this line is missing until they have seen it |
| 7 | Documentation | The feature's page or the changed documentation, in the branch |
| 8 | Website page | The page is in the branch and builds; it is in the help index |
| 9 | Translations | Page, captions and voice-over exist in every language of the project's list (count them all); read at least two languages other than English |
| 10 | Videos and screenshots | The video plays from its URL; it shows the current screen, not an older one |
| 11 | Ticket and follow-ups | The ticket says what was done and what is left; work that was cut is a ticket of its own |
| 12 | Nothing left behind | No secrets or private data in the diff; no stray files; migrations run forwards on a copy of the current database |

Ask the builder when something is unclear rather than guess. A step the builder marked „not needed" is checked like
any other: is the reason true?

Lines 1 to 12 are looked at before the merge, on the branch. All of them „there" or a „not needed" that holds means
**ready to merge**.

## After the merge

13. **Deployed**, by the project's own deploy rules. A deploy that needs the owner's yes is asked for, not skipped
    and not done.
14. **Published:** the page opens on the public site in every language, the video plays there.
15. **One real run on the live system** of the changed feature: the page opens, the button does what the ticket
    says, the log shows no new errors. Tests passing is not this step.
16. **The feature database**, where the project has one: after that run the checker sets what a customer can use
    today for the feature the ticket covers. The project's own instructions say how.

## The verdict

- **Ready to merge:** lines 1 to 12 hold. **Done:** lines 13 to 16 hold too.
- **Not passed:** the list of what is missing, each with what would count as done. It goes back to the builder,
  also when the gap shows only after the merge. Do not fix the gaps yourself: the builder has the context, and a
  checker that builds is no longer a checker.

## The report

Short, on the ticket:

```
Check of <ticket, title in words>: ready to merge / done / not passed
1 Change does what was asked — there: <where you saw it>
2 …
Missing:
- <what>, done when <what you would need to see>
What I ran myself: <commands and numbers>
What I could not check: <and why>
```

„What I could not check" is never left out when it applies. A check that could not see something says so; it does
not count it as there.
