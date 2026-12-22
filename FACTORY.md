# FACTORY.md: Team Traian

Six coding-agent seats in one Band Desktop room build a multi-stage software project from a single human message. This file explains how the factory works, how to stand it up, what it cost, what it caught, and where it is weak.

**Result:** four of four stages accepted in one run, with one human message (the dispatch) and 10 h 59 min 18 s from the first to the last seat entry in `room.json`. All 32 shipped checks passed in isolated mode.

Times are UTC. Figures come from `room.json`, the Git history, `stages/stage-N/verdict.json` and `stage-N/bench/results.json`.

## 1. Seats

| Seat | Harness | Model | Effort | Owns |
|---|---|---|---|---|
| `lead` | Antigravity | `gemini-4-neon-high` | high | Stage order, module ownership, merges to `main`, tags. Writes no product code |
| `reviewer` | Antigravity | `gemini-4-neon-high` | high | Its own requirements list, branch reviews, integrated checks, verdicts. Never edits product code |
| `tester` | Antigravity | `gemini-4-hydrogen-high` | high | Its own requirements list and the black-box tests. Never reads the implementation |
| `builder-core` | Claude Code | `claude-opus-5-6` | high | Backend, storage, container, `RUN.md`, unit tests |
| `builder-ui` | Claude Code | `claude-sonnet-5-6` | high | Web interface and browser checks |
| `optimizer` | Claude Code | `claude-sonnet-5-6` | high | Decision algorithm and benchmarks |

Each seat's full instructions are in `mandates/<seat>.md`. They were frozen before the dispatch at tag `mandates-frozen` (`679c133`) and have not changed since.

## 2. How a stage runs

```text
one human dispatch
      |
      v
lead opens ONE spec and sends it in full to every seat
      |
      +--> tester and reviewer each list the requirements independently --> merged list
      |
      v
builder-core ships a runnable base --> reviewer --> main
      |
      +--> builder-ui, optimizer, tester work in parallel on their own branches
      |
      v
Phase 1: reviewer checks each branch      REJECT --> back to the owner
      |  BRANCH_ACCEPT --> lead merges with --no-ff
      v
Phase 2: reviewer checks the integrated commit in isolated mode
      |  ACCEPT
      v
lead tags stage-N-final. The folder never changes again. Next spec opens.
```

- **One owner per file.** Each seat commits only to `seat/<name>`; only `lead` merges.
- **One handoff format:** `<branch> @ <full hash> | files | checks | next action`.
- **State lives in Git.** Each seat keeps `stages/stage-N/status/<seat>.md` current, so it can resume after an interruption.

## 3. Results

| Stage | Tagged | Time | Planner score: mean (worst) | Slowest plan request at maximum volume | Shipped checks |
|---|---|---:|---:|---:|---:|
| 1 | 21 Dec 22:26:38 | 43 min from dispatch | 60.2 (46.9) | not measured over HTTP | 8/8 |
| 2 | 21 Dec 23:09:32 | 43 min | 65.0 (41.2) | not measured over HTTP | 12/12 |
| 3 | 22 Dec 04:41:59 | 5 h 32 min | 77.1 (59.4) | 541 ms | 6/6 |
| 4 | 22 Dec 08:42:48 | 4 h 01 min | 72.8 (53.7) | 473 ms | 6/6 |

- **Planner score** is the share of the loss removed compared with the specification's starting policy, which scores 0. It is our own measurement on seeds 5000-5019, kept apart from the tuning seeds. It is not the judges' score. No rule was broken in any of those quarters.
- **Plan times** are the reviewer's, against the container limited to 2 CPUs and 3 GiB. The limit is 1,000 ms.
- Stage 4 also passed 694 unit tests, 34 black-box tests, a kill-and-restart check, and browser checks at phone and desktop widths.

**How the work was shared**

| Seat | Commits | Room messages | Tool calls |
|---|---:|---:|---:|
| lead | 69 | 51 | 360 |
| optimizer | 53 | 11 | 454 |
| reviewer | 40 | 35 | 599 |
| builder-ui | 37 | 6 | 203 |
| tester | 26 | 15 | 443 |
| builder-core | 25 | 21 | 247 |

Commits are counted from `mandates-frozen` to `stage-4-final` and include merges. Every seat commits as `<seat> <<seat>@traian-factory.local>`, so the Git author is the seat. Commits under people's names are setup before the run or files added after it.

## 4. Bad work the factory caught

| Stage | What was wrong | Caught by | Outcome |
|---|---|---|---|
| 2 | A merged requirement had a version-ordering rule backwards | builder-core, by checking it against the specification | Requirement and test corrected before the service was judged against them |
| 2 | Two tests contradicted the specification: that ordering, and a transfer test that went back in time and used a retired token | reviewer, **REJECT** of `c1809434` and again of `c962c972`, which fixed only one | Fixed in `d3e12e45`, accepted 4 minutes after the first rejection |
| 2 | The planner failed on a rare input and used the starting policy for that day | reviewer's note, then optimizer | Fixed in `f14267a5`. It arrived as the stage was closing, so frozen `stage-2/` does not contain it |
| 3 | A requirement went beyond the specification | builder-core | Corrected before Stage 3 closed |
| 3 | The planner tried every subset of a dependency set, so time grew exponentially: 7.4 s for 22 linked packages, and 66 of 180 maximum-volume plans over 1 s | reviewer, **REJECT** of `b48c5674`, on 2 CPUs | Fixed in `1994409a`: 0.7 ms for a 30-package chain, slowest live plan 541 ms |

The Stage 3 case shows why the review is independent. The optimizer's rule checks and scores all passed, and its own timings looked safe. Only the reviewer's run on a slower, limited machine exposed the problem.

**Recovery rules:** a rejection must cite a failing command or a specification clause. It goes to the file's owner, who fixes it in a new commit. After three rejections the module moves to another seat; this run never needed that.

## 5. Design choices and what they cost

| Choice | Why | Cost |
|---|---|---|
| Six seats | Tests, UI and optimization proceed while the backend is built | Six seats to configure, and more merges: 105 of 250 commits |
| Two independent requirement lists | One reader's mistake is visible to the others | A few minutes per stage, and wrong entries still need correcting |
| Tester never sees the code | Tests come from the specification, not the implementation | Some wrong tests, found only when run |
| Runnable base first | Other seats build on something real | They wait for the first merge |
| Two-phase review | Cheap branch checks first, full container checks once | The reviewer can become a queue |
| Dedicated optimizer with separate held-out seeds | Changes are kept only when measured | **The largest cost of this run, see below** |
| Two model families | A Gemini reviewer checks Claude-written code | Two harnesses to set up, and usage is reported in two ways |

**Where the time went.** Stages 3 and 4 took 9 h 33 min of the run. In Stage 3 all other seats were merged by 23:43, and the planner was accepted at 04:32. In Stage 4 they were merged by 05:31, and the planner was accepted at 08:26. That is about 7 h 45 min in which the band mainly waited for the planner to be built, benchmarked, reviewed and, in Stage 3, repaired.

The return was small at the end. In Stage 4 a much simpler planner, which ranks by current weight only, scored 71.6 on the same seeds; the final one scored 72.8. The final benchmark covered 160 quarters.

## 6. What we changed after our first run

We ran the factory once before, audited the result, changed the mandates, and started again with a fresh room and repository.

| | Run 1 | Run 2 (this one) |
|---|---|---|
| Planner score by stage | 45 / 56 / 57 / 60 | 60 / 65 / 77 / 73 |
| Static UI source, Stage 4 | 303 lines, 2 files | 2,219 lines, 26 files |
| Reviewer's share of tool calls | 48% | 26% |
| Lead and reviewer share of commits | 62% | 44% |
| Delivery time | 7 h 40 min | 10 h 59 min |

The two runs used different seeds, and the Claude seats moved from the 5.5 models to the 5.6 models. Read the score change as a direction, not as a gain the mandates alone produced.

| Weakness in Run 1 | Change to the mandates |
|---|---|
| One read-only screen | builder-ui must ship a visible improvement in every stage without hiding anything the specification requires |
| Planner time not strictly bounded | Every phase needs a counted limit and a safe result when it is reached |
| Load tests used tiny data | Probes run on a populated service |
| Reviewer made nearly half of all tool calls | Review only changed files and batch commands |
| Later stages kept Stage 1's run instructions | `RUN.md` must match its stage, and the reviewer checks it |
| Git names did not show the seat | Each seat commits under its own name |

**Earlier failures that shaped the setup**

- Band Routines appear in the room log as human messages, so we do not use them.
- Antigravity's `/schedule` keeps a turn open and blocks handoffs, so it is forbidden.
- An `@handle` without a space before it is not delivered.
- Antigravity ignored `AGENTS.md` when the seat started inside the Git repository. It must start in the parent folder.
- A restart test that checked only health missed lost data. Ours compares state before and after.

## 7. Time, tokens and cost

- **Dispatch:** 21 Dec 21:43:39
- **First seat entry:** 21:44:08 (first chat message 21:48:23)
- **Last seat entry:** 22 Dec 08:43:26 (last chat message 08:43:17)
- **Delivery time:** 10 h 59 min 18 s counting every seat entry, tool calls included (10 h 54 min 54 s between chat messages)

| Seat | Model | Input | Cache write | Cache read | Output |
|---|---|---:|---:|---:|---:|
| builder-core | `claude-opus-5-6` | 420 | 1,411,555 | 35,337,004 | 356,364 |
| builder-ui | `claude-sonnet-5-6` | 378 | 943,733 | 31,489,511 | 176,155 |
| optimizer | `claude-sonnet-5-6` | 772 | 1,041,140 | 77,514,511 | 469,594 |

| Seat | Model | Quota before | Quota after | Used | Active time |
|---|---|---:|---:|---:|---:|
| lead | `gemini-4-neon-high` | 76.1% left | 61.1% left | 15.0 points | 2 h 36 min |
| reviewer | `gemini-4-neon-high` | 41.9% left | 16.8% left | 25.1 points | 3 h 48 min |
| tester | `gemini-4-hydrogen-high` | not recorded | not recorded | not recorded | 1 h 17 min |

Active time adds up the gaps shorter than 10 minutes between a seat's consecutive entries in `room.json`, so a command that ran longer is left out. By the same measure builder-core was active 1 h 39 min, builder-ui 1 h 25 min and the optimizer 7 h 48 min.

These are percentage points of each account's weekly Gemini limit, from `agy usage --json`. The snapshots were taken some time before the dispatch and several hours after the run, so they are upper limits for the run itself.

`usage.json` merges the output of `harness usage` from each Claude Code seat's computer. The two Sonnet seats are added together there; the table above shows them separately.

**Cost:** every seat ran on a subscription, Claude Pro for each of the three Claude Code seats and Google AI Pro for each of the three Antigravity seats. No seat was billed per token. At Anthropic's list prices the tokens would cost **$43.58**: $21.25 for builder-core, $15.05 for the optimizer and $7.27 for builder-ui, using the 5-minute cache-write rate as `harness usage` does. `harness usage` has no price for the 5.6 models and shows them as unpriced.

Antigravity does not write logs that `harness usage` can read, so those seats are reported as quota used.

## 8. Stand it up yourself

**You need:** Band Desktop, Claude Code, Antigravity, Git, Python 3.12+, and Docker for the reviewer and the three code-writing seats. Our seats ran on separate computers: the Claude Code seats on macOS, `lead` and `tester` on Windows, and `reviewer` on Windows with its repository in WSL Ubuntu. The commands below are for macOS, Linux or WSL. The mandates assume each seat has its own clone.

1. **Create an empty result repository** containing only `mandates/`. Change the `Model:` lines to what you will run, then freeze them:
   ```sh
   git tag mandates-frozen && git push origin main mandates-frozen
   ```
2. **Prepare each seat** under a separate OS user with no saved agent memory:
   ```sh
   mkdir -p ~/seats/<seat> && cd ~/seats/<seat>
   git clone <result-repository-url> repo
   git -C repo config user.name  "<seat>"
   git -C repo config user.email "<seat>@your-factory.local"
   docker run --rm hello-world
   ```
   Also clone the project's specifications and check harness to the path your dispatch will name.
3. **Claude Code seats:** set the working directory to `~/seats/<seat>/repo` and paste `mandates/<seat>.md` into the seat's **Instructions** in Band. Keep personal settings out with `~/.claude/settings.json`; this is builder-core's:
   ```json
   {
     "model": "claude-opus-5-6",
     "effortLevel": "high",
     "autoMemoryEnabled": false,
     "syncClaudeAiPlugins": false,
     "syncClaudeAiSkills": false,
     "disableClaudeAiConnectors": true,
     "env": { "ENABLE_CLAUDEAI_MCP_SERVERS": "false" },
     "enabledPlugins": { "band-peer@jam": false }
   }
   ```
4. **Antigravity seats:** sign in with a Google AI Pro account. In Band Desktop, open the seat's **Runtime** tab and set:
   - **Runtime:** Antigravity (ACP)
   - **Custom command:** `agy_acp_server.par`
   - **Working directory:** `~/seats/<seat>`, not `repo` (for a seat in WSL, the `\\wsl.localhost\Ubuntu\home\...` path)
   - **Session name:** the seat's name

   Add no skill sources. Then copy the mandate into the working directory as a plain file:
   ```sh
   cp repo/mandates/<seat>.md AGENTS.md
   ```
   Inside a run, the seat reads and sends room messages with the `band` command line (`band --profile default --session <seat> ...`).
5. **Allow unattended work.** Set each seat to run without permission prompts and turn off "Room owners can approve permission asks". Do this only on an isolated user or machine.
6. **Test each seat in a throwaway room.** Ask it to quote its `Model:` line and handoff rule, then remove it from that room.
7. **Open a new room, add the six seats, and send one dispatch.** This was ours, with the lead's internal id shown as `@lead`:
   ```text
   @lead Start a single autonomous four-stage run for track exposure.
   - Result repository (frozen mandates/ at commit 679c133e9f11f1b742a29c542dd175cc379190f2): DobbertMans/traian-dark-factory-v2 (each seat works in its own local clone of this repo).
   - Kickoff repository (specs, harness, and simulators): ~/starfield-buildathon-2026 (pinned to eaa253c6), track exposure.
   - Active seats in this room: @lead, @reviewer, @tester, @builder-core, @builder-ui, @optimizer.
   Run Stages 1 through 4 autonomously in strict stage order following every rule in mandates/*.md:
   - Open Stage 1 specification first; never open Stage N+1 materials until Stage N is verified, accepted by @reviewer in stages/stage-N/verdict.json, and tagged stage-N-final on main.
   - Never modify any finalized stage-K/ folder after tagging it, never rewrite git history, and never ask or address a human after this message.
   - Conclude with the final summary addressed to the seats once stage-4-final is tagged and pushed.
   ```
8. **Send nothing else.** When the lead posts its final summary, download the full session as `room.json`, collect usage, and run the checks on a fresh clone.

**For a different project,** change the dispatch and the specifications. The mandates name no product details. They do assume staged specifications and a check command, which `mandates/tools/check_stage.py` wraps so that a later stage's test details stay hidden.

## 9. Known limitations

- **Planning can exceed 1 s on extreme inputs.** In synthetic Stage 4 tests with ten tight requirements on every release, planning took 1.08-1.46 s on the reviewer's machine. The specification's maximum-volume workload stayed at or below 473 ms.
- **Large imports have little margin.** A 57.7 MB import took 8.6 s on the reviewer's machine against a 10 s limit, and 2.7 s on builder-core's.
- **Stage 2 keeps the rare planner fallback** described in section 4. Those days still follow the rules but use the weaker starting policy.
- **The optimizer is a bottleneck.** Nothing in the mandates limits how long its final benchmark may take.
- **Setup is heavy:** six seats and two harnesses.
- **Our planner scores are estimates** from the supplied simulator, not the judges' quarters.

**Next time we would** give the optimizer a time limit per stage, test on 2 CPUs before the long benchmark, accept a simpler planner when the gain is about one point, and try the same mandates with four seats.
