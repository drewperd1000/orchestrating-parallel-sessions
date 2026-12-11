# Setting up your own documents, ids and folders

<!-- subject: orchestration -->
<!-- route-tags: setup first run onboarding entry ids prefixes folders document types config reader documents review -->

Use this the first time someone sets up the orchestration tools, and again when they add a new kind
of work. The tools assume nothing about the person's business. They ship eight id letters, a
settings file and a Reader, and the person decides what each letter means for them, which folders hold
their documents, and which of those folders the Reader opens for review. Do the five steps below with the
person in order. Write each answer into the settings file as you go, so nobody is asked twice.

Run every command in this file from the person's WORKSPACE folder (the folder they open their assistant
in), never from the plugin's own folder: a plugin update replaces that folder. Name each tool by its full
path, which is the `scripts` folder beside `SKILL.md`; below, `<scripts>` stands for that path. The
settings file `.orchdoc-config.json` and the decision documents live in the workspace folder. If a command
cannot find the workspace, set `ORCHDOC_WORKSPACE` to its full path. Also set `ORCHDOC_ME` to this
orchestrator's id before the first command (`export ORCHDOC_ME=o91`, or the same in the assistant's
environment settings); it names the document this session writes to and is never kept in the settings
file. `python <scripts>/orchdoc_config.py show` names the settings file on its first line (or says there
is none yet; the first `set` creates `.orchdoc-config.json` in the folder you run it from) and lists every
setting with its current value; run it first and again after each step.

## Step 0 - Make the workspace a git repository

Decision documents are saved with `orchdoc.py commit`, which needs a git repository with a remote named
`origin` and a branch named `main`. In the workspace folder run `git init -b main`, then
`git remote add origin <url of the person's own repository>`, then make one first commit with
`git commit --allow-empty -m "first"` and send it with `git push -u origin main`. If git has never been
used on this computer, first give it a name and address: `git config --global user.name "<name>"` and
`git config --global user.email "<address>"`. A person with no online repository can use a local one
instead: `git init --bare ../workspace-origin.git`, then `git remote add origin ../workspace-origin.git`,
then the same commit and push. `orchdoc.py commit --commit` also moves the local branch forward. A note
saved in the Reader lands by itself and does not, so the pushed copy can be ahead of the local branch;
`orchdoc.py add` keeps working while the local file holds everything in the pushed one. If `add` or
`git push` refuses, bring the branch up to date: run `git add ORCHESTRATOR-DECISIONS-*.md`, then
`git pull --ff-only`. If `git pull` refuses too, you have edits that have not landed: save them with
`orchdoc.py commit --commit` first.

## Step 1 - List what they keep track of

Ask: "What do you decide, ask yourself or a client, hand to someone, and need to remember to do?" Write
the answers as plain nouns in the person's own words. Do not suggest another business's terms. Each noun
becomes one kind of entry in step 2. The same four needs in five kinds of work:

| need | accountant | freelance designer | wedding planner | game developer | gym owner |
|---|---|---|---|---|---|
| a choice that was made | filing method for a client | typeface for a brand | venue for a couple | engine for the project | pricing for a new class |
| a question only the person can answer | which expenses are personal | which logo the client picked | the guest count | what ships first | which trainer covers Saturday |
| a job being worked | a client's quarterly return | a brand kit | a rehearsal dinner | a combat system | a spring promotion |
| a thing they must do themselves | sign the extension | approve the proofs | pay the florist deposit | review the build | sign the lease renewal |

## Step 2 - Map each kind to an id letter

An entry id is a letter plus a number, such as `D9912`. The number is never reused. These letters are built in:

| letter | default meaning | use it for |
|---|---|---|
| `D` | Decision | a choice, with its reasons and who made it |
| `Q` | Question | something the person must answer |
| `W` | Work | a job an agent is doing or has done |
| `T` | To-do | something the person must do themselves |
| `F` | Finding | something an agent found that needs a decision |
| `A` | Agreement | something two parties settled |
| `G` | Guard | something an orchestrator will not do |
| `S` | Standing practice | a rule that always applies |

Most people start with `D`, `Q`, `W` and `T` and ignore the rest. `python <scripts>/orchdoc_ids.py` prints the letters
in force. Two different jobs need two different commands:

1. To change what a letter means for this person, give it a new meaning. A wedding planner who wants `Q`
   to read as a client question runs `python <scripts>/orchdoc_config.py set prefixes Q=Client-question`.
2. To add a letter the tools do not ship, list it as `LETTERS=Meaning` with one to three capitals. A
   wedding planner who tracks vendor quotes runs `python <scripts>/orchdoc_config.py set prefixes V=Vendor-quote,Q=Client-question`.
   The value replaces the previous one, so list every extra letter in the same command. Use no commas or
   equals signs inside a meaning.

A letter you add is recognized wherever an id is read: the entry checks, the links to entries in the Reader,
and the guard that asks for a link on every id. `orchdoc.py add` still files only the built-in kinds
(`--kind decision|question|work|todo|finding`); to record a vendor quote, file it as the nearest kind and
write the `V` id in its text. Say this to the person once, in these words, so they are not surprised.

A bare label such as `INV-4` is not an id. If the person names things with their own series
(for example `INV-4` for invoices) and does not want them written bare in entries, run
`python <scripts>/orchdoc_config.py set pre_label_prefixes INV` and the checker will ask for a link instead. Leave it
unset otherwise.

## Step 3 - Choose the folders

Ask where each of these should live, then record it and use it from then on. Folder names are relative to
the workspace folder (the folder the person opens their assistant in).

1. Decision documents are named `ORCHESTRATOR-DECISIONS-o<N>.md` and live in the workspace folder, so
   every orchestrator writes to the same place and can read the others'. There is no setting for this.
2. The folders of documents the person wants to review in the Reader (proposals, drafts, reports, notes). Pick
   one folder per kind of document, named for the kind, such as `proposals` or `client-reports`, then run
   `python <scripts>/orchdoc_config.py set doc_folders proposals,client-reports`. Files ending in `.md`, `.markdown` or
   `.txt` in those folders, including sub-folders, appear under "Review documents" in the Reader. Entries link to
   a document by its path, so choose names the person will keep.
3. The folder where each agent keeps its working notes, one sub-folder per job:
   `python <scripts>/orchdoc_config.py set work_notes_dir lane-notes`. The sweep tool searches this folder when it
   asks whether a job is finished.

Then record the other standing choices once:

```
python <scripts>/orchdoc_config.py set human_name "<what to call them>"
python <scripts>/orchdoc_config.py set launch_mode manual    # or hybrid
```

Each orchestrator's own id (`o91`, `o92`, and so on) is set per session, in the environment as `ORCHDOC_ME`,
never in the settings file, because every orchestrator shares one workspace. Leave `artifact_re` at its
default; `show` does not ask about it.

If another program already uses port 8787, give the Reader another one now, so every link the tools
print points at it: `python <scripts>/orchdoc_config.py set reader_port 8790`. Start the Reader in step 5
with the same number (`--port 8790`).

To have one orchestrator settle the asks that need sorting out (an unclear ask, or one made after a failed
attempt) before they reach the person, name it: `python <scripts>/orchdoc_config.py set triage_group o91`.
Such an ask then needs that orchestrator's written agreement before it lands. `set triage_group none`
turns this off, so each ask goes straight to the person; that is also what the published copy does when the
setting is left unset.

## Step 3a - Ask how permission prompts are going

Claude Code stops and asks the person before some actions. Those questions are called permission prompts. A
session that runs while nobody is watching, such as a scheduled task or a session left working in another
window, stops at a prompt nobody sees and waits there. This step lets the person choose how Claude Code
handles prompts, so they do not have to search the settings for it after a task has stalled. Ask once, in
plain words: "When Claude Code asks you to approve something, does that get in your way? For example, did
a scheduled task or a session you left running stop to wait for an approval you did not see?"

- **If they are unsure:** tell them Manual is the safest choice. Newer Claude Code starts terminal and VS Code
  sessions in Auto unless a setting names a mode (v2.1.283 or later does), so keeping Manual takes one
  setting. Show them the lines below with `"defaultMode": "default"` and let them make or approve the edit. If
  they decline, make no edit and go on to step 4. Do not describe Auto or Bypass permissions unless they ask.
- **If they say prompts give them no trouble:** make no edit and go on to step 4. They may pin Manual if they
  want Claude to ask first.
- **If they say prompts get in the way:** show them the three choices below and let them pick. Say that
  Manual is the safest, and that the other two trade some safety for fewer stops.

The three choices:

| choice | `defaultMode` value | what it does | good for | what can go wrong |
|---|---|---|---|---|
| Manual | `default` (the CLI also accepts `manual`) | Claude asks before each action that needs approval. Reads inside the working folders run without asking. | Sensitive work, unfamiliar code, and anyone who is unsure. | A session nobody is watching stops at the first prompt and waits. |
| Auto | `auto` | Actions run without a routine prompt. A separate classifier model reviews each action before it runs and blocks the ones it judges risky: actions that go beyond what was asked, that target infrastructure it does not recognize, or that follow hostile text Claude read. | Long tasks, and reducing prompt fatigue. | The classifier reduces risk and does not remove it; the docs say it "does not guarantee safety". It needs a supported model, and your organization can turn it off. An action it blocks does not run. Claude is told why and carries on, the action is listed under **Recently blocked** in `/permissions` where the person can approve it, and after 3 blocks in a row or 20 in total Auto pauses and Claude Code asks again. In a non-interactive `claude -p` run there is no prompt to fall back to, so the blocked action is skipped. Each review adds a round trip, and on some accounts its requests count toward token usage. |
| Bypass permissions | `bypassPermissions` | Every tool call runs with no prompt and no safety review, including deleting files and writing to the `.git` and `.claude` folders. | People who keep backups of everything that matters, keep secrets out of Claude's reach, and have hooks guarding what must never happen. The docs say to use it only in sandboxed containers or virtual machines. | Nothing stops a destructive command, and nothing stops a command that text from a web page, an email or a document talked Claude into. The docs say it offers no protection against prompt injection or unintended actions. A few calls still prompt in every mode (below), so an unattended session can still stop. |

How to set it. The person makes the choice and the edit, or approves it when you show them the exact lines.
Never change a permission setting on your own. Open (or create) `~/.claude/settings.json` in their home
folder, add the lines to what the file already holds without removing anything in it, and use one value
from the table:

```
{
  "permissions": {
    "defaultMode": "<default, auto or bypassPermissions>"
  }
}
```

The change applies to sessions started after it is saved. The status bar of a new terminal session shows
`⏸ manual mode on`, `⏵⏵ auto mode on` or `⏵⏵ bypass permissions on`, which is how the person checks it took
effect. The first time a person starts an interactive session with Bypass permissions on, Claude Code shows
a warning they must accept; accepting writes `skipDangerousModePermissionPrompt: true` to the same file.
Background sessions refuse to start in Bypass permissions until that has been accepted once in an
interactive session. To turn Bypass permissions off for themselves, they can set
`"permissions": { "disableBypassPermissionsMode": "disable" }` in the same file.

Tell the person which sessions the setting reaches:

- **New local sessions** in the terminal, and in the desktop app, which reads the same settings files. VS Code
  conversations use `~/.claude/settings.json` only after the VS Code setting `claudeCode.initialPermissionMode`
  and the mode last picked in the extension's mode indicator, and Bypass permissions there also needs the
  **Allow dangerously skip permissions** toggle in the extension's settings. In the desktop app, Bypass
  permissions needs the **Allow bypass permissions mode** toggle in the app's settings on Pro, Max and Ultra
  plans; on Team and Enterprise plans the organization's policy decides.
- **Desktop scheduled tasks** that have no mode of their own: the docs say that when the permission mode is left
  unchanged, runs use the person's Claude Code settings. A task that has its own mode keeps it, and a session
  started with `--permission-mode` keeps the mode from that flag. A mode picked in a local desktop session is
  remembered per folder and outranks a `defaultMode` in the project's `.claude/` settings.
- **Only the person's own settings, or managed settings, can turn on Bypass permissions or Auto.** A
  `bypassPermissions` or `auto` value in a project's `.claude/settings.json` or `.claude/settings.local.json` does not
  take effect, and the session starts in Manual (or, for `auto`, the built-in default). A value for another
  mode in a project file can outrank the one in the person's own file, because a project value outranks a
  user value.
- **Cloud sessions do not read `~/.claude/settings.json`.** Bypass permissions is not available in a cloud
  session. The person picks the mode in the mode dropdown on claude.ai/code, or from the **Permission**
  row in the mobile app, when they create the task and while it runs. The modes offered there are Accept
  edits, Plan and Auto.
- **Hooks still run.** A `PreToolUse` hook runs before every tool call, whether or not the call needs
  permission, and a hook that denies a call prevents it. A guard written as a `PreToolUse` hook, such as one
  that refuses a command, therefore still applies under Bypass permissions. Git commit hooks, such as the
  commit guards installed in step 4, are run by git and are not affected by the mode. A hook that times out does not
  block the call unless the hook sets `onFailure: "block"`, so a guard that must hold should be tested, not assumed.
- **A few actions prompt in every mode, Bypass permissions included.** They include calls that match an `ask`
  rule, recognized `rm` and `rmdir` commands on critical paths such as a home folder or the filesystem root, and
  tools that need the person to answer, such as a question to them. An unattended session can still wait on
  one of these. Deny rules block in every mode.

Settings and their rules change between Claude Code releases. If the person asks about a detail not stated
here, check the Claude Code documentation page "Choose a permission mode" before answering.

## Step 4 - Create the first decision document and an entry

`python <scripts>/orchdoc.py scaffold --doc o91 --dry-run` shows the document the tools would create for the
first orchestrator; run it without `--dry-run` once the person agrees. The new document opens with a
Purpose line that is a stub. Replace it with one sentence on what this orchestrator is for; until then
`orchdoc.py commit` refuses with `E-STUBLEFT`. Then add one test entry in each kind the person chose, for
example `python <scripts>/orchdoc.py add --doc o91 --kind question --why-owner "judgment - the guest list is
the person's call" --recommend "forty" --if-yes "we book the large room" "How many guests?"`. A question or
decision for the person needs all three fields: without `--why-owner` `commit` refuses with `E-NOTOWNERS`,
without `--recommend` with `E-NOAPPROVE`, and without `--if-yes` with `E-STUBASK`. Each `add` prints the
entry's link. Save with `python <scripts>/orchdoc.py commit --doc o91 -m "first"` (a dry run) and add
`--commit` to push.

Then install the commit guards: `python <scripts>/orchdoc_precommit.py --install-all` in the workspace, and
`python <scripts>/orchdoc_precommit.py --check-hook --all` to confirm. The plugin's Claude Code hooks (the
reminders that stop errors, and the stop check that holds a session until a Reader note is acknowledged)
are installed with the plugin; set `ORCHDOC_ME` to the orchestrator's id in each orchestrator session.

## Step 5 - Open the Reader and check it

Start the Reader with `python <scripts>/render_orchdoc_reader.py --workspace <workspace folder> --open`. Confirm four
things with the person: they can read each test entry, they can type a note in the box under it, the left
column lists the OrchDoc, and a "Review documents" link opens a list of the files in the folders from step 3.
Click one file and confirm it opens. The file itself is read-only. To comment on it, press "Leave a note
on this file": the Reader opens an entry in the first OrchDoc titled "Notes on the file <path>." that names the
file, puts the note in it, and adds later notes on the same file to the same entry. The orchestrator
must acknowledge each note; its stop hook holds the session until it does. While the Reader is open,
it saves each note to the remote in the background, within seconds. If `orchdoc.py commit` then says
another session landed changes to your file, that was the Reader: wait for the landing indicator at the
bottom of the page to clear and run the command again. If an entry's link does not open, fix the folder choice now, before real entries exist.

## What to leave out

Do not copy another business's id letters, folder names or terms into the person's setup. The tools that
every setup uses are the entry checks that keep documents written correctly, the links to entries in the
Reader, the hooks that stop errors and missed rules, the scripts that keep rule documents short, the notes
box in the Reader, and the document view in step 5. Offer a tool built for one kind of writing only when the
person asks for it.
