# looplane-cli

Small helper for Looplane challenges. No dependencies beyond Python 3.8+ (and a
JDK if you solve in Java).

| Command              | Does                                        |
| -------------------- | ------------------------------------------- |
| `lll --chall f1-001` | downloads your personal input into `in.txt` |
| `llt`                | runs your solution with `test.txt` as stdin |
| `llr`                | runs your solution with `in.txt` as stdin   |

The same commands exist as `looplane load`, `looplane test` and `looplane run`.

## Install

```sh
pipx install git+https://github.com/tomasflopes/looplane-cli
```

(`pip install --user git+...` works too. Or skip installing and run
`python3 looplane_cli.py load f1-001`.)

## Sign in once

1. Sign in on the Looplane site.
2. Open the browser dev tools: Application (Chrome) or Storage (Firefox) >
   Cookies.
3. Copy the value of `challenge_session`.
4. Run `looplane login` and paste it (it is hidden as you paste).

It is saved in `~/.config/looplane/config.json`. Treat it like your password. It
lasts 14 days; when `lll` says you are not signed in, repeat these steps.

## Daily use

```sh
mkdir f1-001 && cd f1-001
lll              # the folder name is the challenge id, so no argument needed
                 # (or: lll --chall f1-001 from any folder; it remembers it in .looplane)

# write solution.py or Solution.java / Main.java
# paste the example from the problem into test.txt

llt              # check the example
llr              # get your real answer, then submit it on the site
```

- **Python**: runs `python3 solution.py`.
- **Java**: compiles every `.java` file in the folder into `.looplane-build/`
  and runs `Solution` (or `Main`).
- If both exist, pick one with `--lang py` or `--lang java`.
- Put the example's answer in `test.ans` (or pass `llt --expect 88412`) and
  `llt` prints PASS or FAIL.
- Use another input file with `llt other.txt` or `llr other.txt`.

## Settings via environment

`LOOPLANE_URL` and `LOOPLANE_SESSION` override the saved config.

## License

MIT, see [LICENSE](LICENSE).
