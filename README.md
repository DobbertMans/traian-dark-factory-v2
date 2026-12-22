# Team Traian: Dark Factory

**Event:** Starfield x BAND Dark Factory Hackathon · **Track:** `exposure` · **Stages completed:** 4 of 4

Six AI coding agents in one Band Desktop room built this service from a single human message. It tracks which deployments run vulnerable package versions and plans, day by day, which upgrades to make first.

**Video:** <https://youtu.be/iORVQ3laqI4>

## Results

- All four stage folders claim their stage in the event harness's isolated mode, on a fresh clone: 32 of 32 shipped checks for `stage-4/`.
- One human message, then no intervention. Delivery took 10 h 54 min 54 s.
- The reviewer rejected work three times. Each problem was fixed by the seat that owned it.

Details, costs and known limitations are in [FACTORY.md](FACTORY.md).

## The team of agents

| Seat | Runs on | Role |
|---|---|---|
| `lead` | Antigravity, `gemini-4-neon-high` | Coordinates, merges and closes stages |
| `reviewer` | Antigravity, `gemini-4-neon-high` | Accepts or rejects work |
| `tester` | Antigravity, `gemini-4-hydrogen-high` | Writes black-box tests from the specification |
| `builder-core` | Claude Code, `claude-opus-5-6` | Backend, storage and container |
| `builder-ui` | Claude Code, `claude-sonnet-5-6` | Web dashboard |
| `optimizer` | Claude Code, `claude-sonnet-5-6` | Upgrade planner and benchmarks |

## Run it

You need Docker. From the root of this repository:

```sh
docker build -t exposure-stage-4 stage-4/
docker run -d --name exposure-stage-4 -e PORT=8080 -p 8080:8080 exposure-stage-4
```

Then open <http://localhost:8080/dashboard>. The service starts empty: `POST /_test/reset` loads teams, deployments and the access tokens the dashboard asks for. [stage-4/RUN.md](stage-4/RUN.md) covers configuration, keeping data and stopping it.

## How to read this repository

| Path | What it holds |
|---|---|
| [FACTORY.md](FACTORY.md) | How the factory works, how to stand it up, what it cost and what it caught |
| [mandates/](mandates/) | Each seat's instructions, frozen before the run at tag `mandates-frozen` |
| `room.json` | The complete, unedited Band room log |
| `usage.json` | Tokens used by the three Claude Code seats |
| `stage-1/` to `stage-4/` | One complete service per stage, each with its own `Dockerfile` and `RUN.md` |
| `stages/` | Requirements, status notes and the reviewer's verdict for each stage |

Each finished stage is tagged `stage-1-final` to `stage-4-final`. Commits by `lead`, `reviewer`, `tester`, `builder-core`, `builder-ui` and `optimizer` were made by the agents. Commits under people's names are setup before the run or documents added after it.
