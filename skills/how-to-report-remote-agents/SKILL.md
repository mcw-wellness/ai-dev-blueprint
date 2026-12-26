---
name: how-to-report-remote-agents
description: Report the status of the agents on the cloud agent box — CPU and memory over the last 5 and 15 minutes, and per agent its Jira ticket with title, state, running time, tokens and estimated cost. Use whenever Almir asks how the remote or cloud agents are doing, how many are running, what is running on the box, or what the load, CPU or memory of the server is.
user-invocable: true
allowed-tools:
  - Bash
---

# Report the remote agents

```bash
ssh <box> python3 -I - < ~/.claude/skills/how-to-report-remote-agents/box_status.py
```

`<box>`: the short name in the private file, „Cloud agent box". Look every time; never answer from an earlier look.

The script prints CPU and memory (5 and 15 minutes), how many agents are at work and how many open chats have ended their turn (a chat in a herdr pane stays there after its turn), and for each agent at work: ticket key (its folder), running time, tokens,
what they would cost on the API, and the last thing it said. The ticket's title and state come from Jira, with the project's Jira tool.

## The answer

1. How many agents are running.
2. The box:

   | | Last 5 min | Last 15 min |
   |---|---|---|
   | CPU | 60% | 45% |
   | Memory | 50% | 48% |

3. The agents:

   | Ticket | State | Running for | CPU now / 15 min | Doing now | Tokens written | Tokens read | Cost (API price) |
   |---|---|---|---|---|---|---|---|
   | ABC-12 (title in words) | In Progress | 1 h 10 min | 35% / 20% | waiting for its browser tests | 193,000 | 1.4 M new, 23.7 M from cache | ~20 USD |

   Below it the sum of the costs.

Load is said in plain words or left out: „load 11 on 4 cores" told Almir nothing (2026-12-25).

- **CPU** is what the agent and everything it started use, in percent of the whole box: the system counts it per
  agent, because the runner starts each one in its own named group. An agent started before that says „not counted".
  Tests in Docker containers and on rented machines are not in it.
- **Running for** is the current run; an agent that was stopped and resumed starts again at zero.
- **Tokens** are the ticket's total on this box, over all its runs and helper agents. „From cache" is text the agent
  had read before; it is the largest number and the cheapest.
- **Cost** is an estimate: what the same tokens would cost at Anthropic's API prices, per answer and model. The agents run
  on subscriptions, so it is no bill. Codex reviews and rented test machines are not in it. The prices are `PRICES` in the
  script, with the date they were read; when the script names a model without a price, add it from the
  [price page](https://platform.claude.com/docs/en/about-claude/pricing.md).
- **Memory** counts files in `/tmp` too: on the box they live in memory.

Who decided: Almir, 2026-12-25: „when I ask you about remote agent status, I want to know, cpu utilisation on the box in
the last 5 and 15 min, memory usage in 5 and 15 min, then each agent on which jira task it's running, in which state and
how long it's running and if possible how many tokens spent, and of course ticket name"; the same evening, on the first
report: „I like this format … can you add estimate in costs (using api costs? or similar)".

## Set up once per box

sysstat records every 10 minutes by default; the script needs every minute. As the admin user, in
`/etc/systemd/system/sysstat-collect.timer.d/every-minute.conf`:

```
[Timer]
OnCalendar=
OnCalendar=*:*:00
AccuracySec=1s
```

then `sudo systemctl daemon-reload && sudo systemctl restart sysstat-collect.timer`. Without it the script says „no data".

Tests: `python3 test_box_status.py` in this folder.
