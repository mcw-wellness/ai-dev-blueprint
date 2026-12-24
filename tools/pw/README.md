# pw: Almir's passwords, on every machine

```mermaid
flowchart LR
  A[Almir pastes a password] --> C[Claude: pw set account]
  C --> B[(Bitwarden vault<br/>vault.bitwarden.eu)]
  B --> M[Mac: pw / bw]
  B --> W[Windows: pw / bw]
  B --> L[Linux: pw / bw]
  B --> X[Chrome extension<br/>9 profiles]
  B --> P[Bitwarden app<br/>iPhone / Android]
  K[(OS keystore<br/>bitwarden-master)] -. unlocks .-> M & W & L
```

## Where things live

| What | Where | Who reads it |
|---|---|---|
| All passwords | Bitwarden Free, EU cloud, the account named in the private file (created 2026-12-10) | Claude via `pw`, Almir via app/extension/web |
| Bitwarden master password | Each machine's own keystore, entry `bitwarden-master`: macOS login Keychain (service `pw:bitwarden-master`), Windows Credential Manager / Linux Secret Service via Python `keyring` | `pw` only, to unlock the vault |
| A paper copy of the master password | Almir's drawer | Almir. Bitwarden cannot reset a lost master password: lose it and the vault is gone |

Chrome's own password manager also holds the master password (it saved it at sign-up). That is a fine second copy.

## Commands

```bash
printf '%s\n' '<password>' | pw set <account> "<note>"   # store or replace (Bitwarden login item: name = username = account)
pw get <account>            # clipboard, cleared after 45 s;  --print prints it
pw list                     # names and notes, never passwords
pw set bitwarden-master     # (re)store the master password in this machine's keystore
```

`pw` unlocks the vault and syncs on every call (≈2 s), so an entry saved on one machine is visible on the next at once.
Tests: `python3 -m unittest tools/pw/test_pw.py` (run from `tools/pw/`).

## Setting up a device

### Mac (done on Almir's MacBook, 2026-12-10)

```bash
brew install bitwarden-cli
bw config server https://vault.bitwarden.eu
ln -sf ~/Documents/GitHub/mcw-wellness/ai-dev-blueprint/tools/pw/pw ~/bin/pw
pw set bitwarden-master          # Almir pastes or copies the master password once
BW_PASSWORD="$(pw get bitwarden-master --print)" bw login <account e-mail> --passwordenv BW_PASSWORD
pw list                          # proves it works
```

A new device may make Bitwarden e-mail a verification code to that address; Claude can read it (IMAP, see
the private file, „Mail and Google Workspace").

### Linux / WSL

```bash
npm install -g @bitwarden/cli     # or: sudo snap install bw
pip install --user keyring        # + a Secret Service (gnome-keyring); headless: keyrings.alt
sudo apt install xclip            # or wl-clipboard on Wayland
# then the same 4 lines as on the Mac (config server, symlink, pw set bitwarden-master, bw login)
```

### Windows (native)

```powershell
winget install Bitwarden.CLI
py -m pip install keyring          # stores bitwarden-master in Windows Credential Manager
bw config server https://vault.bitwarden.eu
# pw has no .exe: call it as  py %USERPROFILE%\Documents\GitHub\ai-dev-blueprint\tools\pw\pw get <account>
# or put a pw.cmd on PATH containing:  @py "%USERPROFILE%\Documents\GitHub\ai-dev-blueprint\tools\pw\pw" %*
```

### Chrome (each of the 9 profiles)

Install the Bitwarden extension from the Chrome Web Store, choose server **bitwarden.eu** on its login screen, log in
with the same account. Optional: turn off Chrome's own "Offer to save passwords" in that profile so the two don't compete.

### Phone (iPhone / Android)

Install the Bitwarden app, choose region **EU** at login, log in, enable Face ID / fingerprint unlock, and set
Bitwarden as the system AutoFill provider.

## Rules

- Claude stores and fetches; Almir only does sign-in forms, passkeys and Touch ID (`AGENTS.md` §Passwords).
- Never echo a password back in chat. Clipboard or `pw` only.
