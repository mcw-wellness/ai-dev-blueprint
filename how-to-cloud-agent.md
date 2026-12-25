# How to work on the cloud agent box

A machine in the cloud where agents run for hours without Almir's Mac being awake. It sits on Almir's private
tailnet (Tailscale), so it is reached by a short ssh name, with no public address and no IP allow-list.

Which machine it is, the cloud account, the instance, the addresses and the short names: the private file
(`~/Documents/GitHub/kaza/ai-private/private.md`, „Cloud agent box"). The note next to its key on the Mac
(`~/.ssh/<box>.README.md`) carries the same connection details. Below, `<box>` stands for its short name.

## Connect

Tailscale has to be running on the Mac (`tailscale status`); when it is stopped, the short names do not answer.

| Short name | User on the box | For |
|---|---|---|
| `<box>` | Almir's own user | Almir's work. No sudo, and it cannot read the admin user's home folder, where the cloud credentials and repositories of the account's owner are |
| `<box>-admin` | the admin user | Administration, and the agent lanes that were on the box before |
| `<box>-ssm` | the admin user | Fallback through the cloud provider's session manager; works when Tailscale is down, needs the matching cloud login on the Mac |

```bash
ssh <box>                       # a shell
ssh <box> 'cd ~/work && git status'   # one command
```

## How it is set up

```
 Mac (Almir)  ──── tailnet ────►  cloud box  (device tagged for agent boxes)
      ▲                               │
      └── only the Mac and the work Mac ◄──┘      PCs, phones, kiosks: not reachable from the box
```

- **Tailscale on the box, as a tagged device.** A tagged device belongs to the tailnet, not to a person, so its key
  does not expire and the box stays reachable without a new sign-in.
- **One-way reach.** In the tailnet's access policy (Tailscale admin console → Access controls) Almir's devices
  reach everything, as before; the box's tag reaches only the Mac and the work Mac, on every port. A further device
  for the box is added to the destination list of that grant.
- **From the box to the work Mac:** `ssh work-mac` on the box, with the box's own key (accepted on the work Mac; the
  notes next to the keys say how to revoke it).
- **Two users.** Almir's own user for his work, without sudo and without access to the admin user's home folder; the
  admin user for everything that belongs to the account's owner.
- **Login key:** the Mac's own ssh key; the short names are blocks in `~/.ssh/config`:

```
Host <box>
    HostName <tailscale address of the box>
    User <Almir's user>
Host <box>-admin
    HostName <tailscale address of the box>
    User <admin user>
```

## A browser for the agents on the box

Agents on the box drive a separate Chrome on the Mac, not Almir's main one: its own profile folder, with only the
sign-ins Almir gives it.

- `~/bin/chrome-agent` on the Mac starts it: Chrome with `--user-data-dir` pointing at its own folder and
  `--remote-debugging-port=9222`, bound to the Mac's localhost.
- A LaunchAgent on the Mac keeps a reverse ssh tunnel to the box open and restarts it when it drops
  (`ssh -N -R 127.0.0.1:9222:127.0.0.1:9222 <box>`, `KeepAlive`). On the box, `http://localhost:9222` is that
  Chrome, for both users.
- Stop the tunnel: `launchctl bootout gui/$(id -u)/<label of the LaunchAgent>`.

## Claude accounts on the box: claude-swap

Claude Code on the box does not run on one account. It rotates over several Claude accounts with **claude-swap**
(command `cswap`, https://github.com/realiti4/claude-swap), the same tool and the same accounts as on the Mac. Which
accounts and their short names: the private file.

- **Only in Almir's own user.** Claude Code and `cswap` are installed in that user's home (`~/.local/bin`), and
  `cswap` manages the login in that user's `~/.claude`. The admin user has its own Claude Code with its own logins in
  its own home. The two installations share nothing, so they do not touch each other.
- **Always through `ssh <box>`, not `<box>-admin`.** Run as the admin user, `cswap` would change the login under that
  user's running sessions.
- **Each machine has its own sign-in per account** (`cswap login --email <address> --alias <short name>`, the link
  is opened on the Mac and the code pasted back). A login is not copied from the Mac: the tokens renew themselves,
  and a copy breaks one of the two sides.
- **Limits:** `cswap list` shows every account with its 5-hour and weekly percentage, `cswap watch` is the live
  view. The limit belongs to the account, so the Mac and the box draw from the same one.
- **A switch** takes effect on the next message of a running session. The setting `claude.disableAccountDialog` is
  on, so an unattended session is not stopped by „This session belongs to another account" after a switch.
- **Automatic switching** runs as a service of Almir's user (`cswap-auto.service`, a systemd user unit, starts with
  the box): every 60 seconds it looks at the active account, and at 95% of its 5-hour, weekly or Fable limit (90% until 2026-12-25) it moves
  to the account with the most left. What it did: `journalctl --user -u cswap-auto`.

## Work on the box: one agent per Jira ticket

Work is given to the box ticket by ticket. As a rule of thumb, one agent per Jira ticket: the agent gets the ticket's
key and works in that ticket's worktree and branch, named after the key as everywhere
([how-to-software-factory.md](how-to-software-factory.md), „A feature gets a feature branch with its Jira ticket in
the name"). When the ticket is finished, the agent is wound down and what it used is deleted: session stopped, worktree
removed, branch deleted („Done ends with closing", same playbook).

- **Nothing is special in the cloud.** The agent follows the same playbooks as on the Mac: spec, tests first,
  end-to-end test in Playwright, tour, recorded video.
- **Where the tests run.** A product's test suite never runs on the box, neither whole nor in slices. On the box:
  the few tests of the code being written, and Playwright with video recording (Chromium works for Almir's user).
  A suite runs on the work Mac when the Mac answers and is under 40% busy, otherwise on a spot machine that lives
  only for that run ([tools/spot-test](tools/spot-test/README.md)):

  | Suite | Work Mac answers and is under 40% busy | Otherwise: spot machine, newest ARM generation |
  |---|---|---|
  | Unit tests | there | 16 processors (`c8g.4xlarge`) |
  | Browser tests | there; a run that fails there with tests that pass alone is repeated on a spot machine, not on the Mac | 4 processors with 16 GB (`m8g.xlarge`) |

  The check, from the box: `ssh -o ConnectTimeout=8 work-mac 'sysctl -n vm.loadavg hw.ncpu'`; under 40% means the
  one-minute load is below 0.4 times the processors. Every other heavy run goes to the work Mac
  ([setup.md](setup.md)). A product that has no prepared spot image yet runs its suites on the work Mac.

  Why (Almir 2026-12-25, with five agents on the box and 24 test processes on its four processors): „they should
  not be running tests there that is the problem". The same day, after the work Mac stood at load 81 and dropped off
  the network three times: „the agents can check if they can you the work mac on tailscale and if it below 40% they
  should use that oterrwise tests should be run on a machine with a new shape"; „I am alo ok ot have different rules
  for unit tests and browser tsts". The shapes were measured that day
  ([findings](tools/spot-test/experiments/2026-12-25_machine-size-and-type/findings.md)): the unit suite fills every
  processor, the browser suite uses about three whatever the machine has and needs the memory.

Who decided: Almir, 2026-12-24: „we assign them based on Jira task ID … in the cloud, in general, as a rule of thumb,
we should have one agent per ticket. Once this ticket is finished, we wind it down, delete".

## A second person on the box

Someone outside Almir's tailnet reaches the box, and only the box, in three parts:

1. **Share the machine.** Tailscale admin console → Machines → the box → Share…, to the person's own Tailscale
   account. They accept the invitation and then see this one machine, nothing else on the tailnet.
2. **A rule for the guest.** Sharing alone is not enough: the access policy has to let that account in. One more
   entry in `grants` (admin console → Access controls → JSON editor), ssh only:

   ```json
   { "src": ["<the person's Tailscale address>"], "dst": ["<the box's tag>"], "ip": ["tcp:22"] }
   ```

   Without it the person sees the box and `tailscale ping` answers, but `ssh` hangs with „Connection timed out".
3. **Their public ssh key** as one more line in `~/.ssh/authorized_keys` of Almir's user on the box. The agents'
   chats belong to that user, so the person logs in as that user and holds what it holds (the Claude accounts, the
   GitHub sign-in, the key to the work Mac).

They connect with `ssh <Almir's user>@<tailscale address of the box>`. Take it away again: delete the key line, delete
the rule, and end the share (Machines → the box → Sharing). Who has access: the private file.

## Live agent sessions: herdr

[herdr](https://herdr.dev) keeps agents as live sessions several people can type into while they work; an agent
started headless (`claude -p`) cannot be talked to mid-run. It is installed for Almir's user on the box
(`~/.local/bin/herdr`, its own install, separate from the admin user's).

- **The server** runs as a service of Almir's user and starts with the box: `herdr.service`, a systemd user unit
  next to `cswap-auto.service` (`systemctl --user status herdr`, `journalctl --user -u herdr`).
- **Claude Code integration** is installed (`herdr integration install claude`), so herdr reads an agent's state
  (working, blocked, done) from Claude itself.
- **Connect from a laptop:** `herdr --remote <box>` (a second person: `herdr --remote <Almir's user>@<tailscale
  address of the box>`). It goes over ssh, so nothing but the ssh port is needed. Commands without the window:
  `herdr --machine <box> agent list`, `herdr --machine <box> agent prompt <name> "<text>"`.
- **With claude-swap:** herdr does not touch accounts; a switch takes effect on a session's next message, as above.
- The rest is in herdr's own documentation.

## Take the box off again

Tailscale admin console → Machines → the box → Remove. On the box: `sudo userdel -r <Almir's user>`.

## A new box

It gets the same parts: Tailscale as a tagged device, the grant in the access policy, the two users, the block in
`~/.ssh/config`, the note next to the key, and its row in the private file.
