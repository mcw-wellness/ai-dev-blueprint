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
      └────── only the Mac ◄──────────┘      PCs, phones, kiosks: not reachable from the box
```

- **Tailscale on the box, as a tagged device.** A tagged device belongs to the tailnet, not to a person, so its key
  does not expire and the box stays reachable without a new sign-in.
- **One-way reach.** In the tailnet's access policy (Tailscale admin console → Access controls) Almir's devices
  reach everything, as before; the box's tag reaches only the Mac, on every port. A further device for the box is
  added to the destination list of that grant.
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

## Take the box off again

Tailscale admin console → Machines → the box → Remove. On the box: `sudo userdel -r <Almir's user>`.

## A new box

It gets the same parts: Tailscale as a tagged device, the grant in the access policy, the two users, the block in
`~/.ssh/config`, the note next to the key, and its row in the private file.
