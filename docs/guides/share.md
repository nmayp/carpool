# Share Carpool with everyone on a project

`carpool share` puts Carpool's start-up trim in a project's own Claude Code settings. Everyone who starts
Claude Code in the project's top folder then sends smaller requests. They install nothing.

```sh
carpool share            # shows the change and measures it on your machine; writes nothing
carpool share --apply    # writes .claude/settings.json and .claude/carpool/
```

Tell your team, then commit both. They see the change in the diff like any other.

## What it adds

- Four rarely used Claude Code tools are left out: Workflow, ScheduleWakeup, ReportFindings and ListAgents. If your own
  chats in this project used one in the last 30 days, it stays in. Carpool can't see your teammates' chats, so ask them.
- Each skill description is cut to 150 characters in the list Claude reads.
- `.claude/carpool/README.md` says what changed, what was measured and how to turn it off.
- `.claude/carpool/note.sh` shows each person one line, once per clone. It goes to the person and not to the model.
  Cloud sessions skip it. `--no-note` leaves it out.

Nothing is sent anywhere, and settings your project already had stay as they were.

## What it saves

With an empty Claude Code 2.1.355 setup, the first request went from 50,679 to 30,843 characters, 39% smaller. No model
was called: Claude Code talked to a stand-in on the same machine. Your figure depends on your plugins and skills.

Smaller requests are not the same as a smaller bill. In [R62](session-measurement.md#the-smaller-start-up-block), the
same trim cost 19.8% less per resolved issue on short tasks (90% range 9.4% to 32.5%). On long chats it projects about
1.8%.

## Turn it off

| Who | How |
| --- | --- |
| The team | `carpool share --undo`, then commit. It takes back only what it added |
| One person, one session | `claude --setting-sources user,local`, which skips all of the project's shared settings |

A personal allow rule does not bring a left-out tool back, because deny rules always win in Claude Code. If someone on
the team uses one of the four, share with `--keep-tools`. That only shortens skill descriptions and saves much less.

## When Carpool mentions it

`carpool savings --latest` says one line about `carpool share`, once per project, when at least two people committed in
the last 90 days. It counts authors in your local git history and stores only that it was said.

## Where it works

- **Terminal:** yes, tested on Linux. The deny rules apply at once; the note waits until the person trusts the folder.
- **A subfolder of the project:** no. Claude Code reads the file only when it starts in the folder that holds it.
- **Desktop app and editors:** they read the same file, according to the settings guide. Not tested here.
- **Windows:** the settings apply. The note needs Git Bash; use `--no-note` if someone doesn't have it.
- **Claude Code cloud sessions:** only when the session started with this one repository, according to
  [Claude Code's settings guide](https://code.claude.com/docs/en/settings#settings-in-cloud-sessions). Not tested here.
- **Codex and other agents:** no. They do not read this file.
