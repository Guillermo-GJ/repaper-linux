# Contributing

## Conventions

- Code, comments, commits, documentation and the output of the commands are in **English**. The
  README is also kept in Spanish.
- Commit messages are in the imperative ("Add…", "Fix…") and explain why when it is not obvious.

## Branches

The project follows [Git flow](https://nvie.com/posts/a-successful-git-branching-model/):

1. Work happens in `feature/…`, `fix/…` or `docs/…`, branched from `develop`.
2. They are merged into `develop` with `--no-ff`, once these pass:

```bash
python3 -m unittest && ruff check . && ruff format --check .
```

3. For a release, branch `release/x.y.z` from `develop`, update `repaper/__init__.py` and the
   [changelog](CHANGELOG.md), merge it into `main` and back into `develop`, and publish the GitHub
   release `vx.y.z` with the notes of the changelog.

Versions follow [Semantic Versioning](https://semver.org/).

## Design

- Only the Python standard library.
- What is learnt about the protocol goes in [docs/PROTOCOL.md](docs/PROTOCOL.md), with the address in
  the binary where it was found.
- Say what has been tested with a real tablet and what has not.
