# Dobby

A self-hosted agent harness that works with any model. Start with [README.md](README.md),
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and the rules in [CONTRIBUTING.md](CONTRIBUTING.md).
What it has to do is in [docs/SPEC.md](docs/SPEC.md), and how it looks in [docs/DESIGN.md](docs/DESIGN.md).

Work goes through three agents in `.claude/agents/`: a **worker** builds one part, a **reviewer** with
fresh eyes attacks and fixes it, and a **keeper** looks after the repository as a whole after each larger
round. Whoever gives out the work commits it, after the review.

The interface shows what somebody has to decide or can act on now. It is not a chat, and having a fact
is no reason to show it.
