# Working on PiSurround

For coding agents and people alike. The basics (licences, pull requests) are in [CONTRIBUTING.md](CONTRIBUTING.md), the software is described in [Software/README.md](Software/README.md).

## Always
- Code, comments, docs and commits are in English. German belongs only into the translation files.
- [Conventional Commits](https://www.conventionalcommits.org). Every push to `main` publishes a release, so the commit type decides the version: `feat` minor, `feat!` major, everything else patch. See [releases.md](Software/docs/releases.md).
- Never rewrite the history of `main`. Never commit passwords, tokens or private keys, and never handle the private update key.
- The web interface has no password. Whatever weakens the protection (allowing updates, older versions) must be confirmed at the device. Don't weaken this.
- Test with fast unit tests. Start an emulator only for changes to booting, the partitions or the update process, once and with a script that prints pass or fail.

## Web interface: show, don't tell
The interface explains itself through layout, drawings and direct manipulation. Every change follows this style.

**Rules**
1. A page consists of graphics and controls, not of paragraphs. No introduction under the title, no sentence next to a control.
2. Labels are one or two words. What really needs explaining goes behind the question mark: `head(title, help)`, at most two short sentences.
3. Operate the thing itself: drag the speaker, tap the distance, pull the point on the curve. Forms and lists only where nothing can be drawn.
4. Show state through position, fill, colour, icon or motion. Never through colour alone.
5. Universal actions are icon buttons (`ib`): back, delete, undo, play, stop, add. If an icon alone is ambiguous, add one word.
6. One clear main action per page. Rare and expert options are collapsed under "More".
7. Warnings that protect people or equipment stay, as one short line with the `warn` icon: loud, turn the subwoofer down, open Wi-Fi, irreversible, restart. Error messages say what to do.
8. Calm look: the colours from `ui.css` (`--act` petrol, `--lamp` amber, `--sheet`, `--floor`), line icons, no gradients, no emoji, no brand logos.

**Accessibility:** every icon button has an `aria-label` and a `title`, targets are at least 44 px, the keyboard works everywhere, focus is visible. Dark mode, `prefers-reduced-motion`, 320 px width without horizontal scrolling and the wide layout from 900 px all work.

**Building blocks** (`Software/control/static`, plain JavaScript, no framework, nothing loaded from other servers)

| File | Contents |
|---|---|
| `icons.js` | `icon(name)`, `box(channel)` for a drawn loudspeaker, `svgEl`. New icons: one stroke path in a 24 x 24 box |
| `core.js` | `h`, `tr`, `ib`, `head`, `slider`, `check` (switch), `pick` (choice), `mark`, `ask`, `toast`, `set`, `post` |
| `ui.css` | `.top` `.ib` `.seg` `.tiles` `.sl.si` `.sw` `.card` `.hero`, then one section per area with its own prefix |
| `home.js` `sound.js` `device.js` `room.js` `setup.js` `measure.*` | the pages: `V.name = {t, build() { return {el, update(), live()} }}`. `el` starts with exactly one title element |

Use what is there before building something new. New static files must also be added to the routes in `pisurround_control.py`.

**Texts** are in `control/lang/en.json` and `de.json`, always both, with the same keys and placeholders. German uses the informal "du". Delete keys that are no longer used.

**Before committing**
```bash
cd Software
make -C engine && python3 -m pytest -q tests
python3 tests_ui/serve.py                    # look at it: http://localhost:8090
python3 tests_ui/flow.py flow --lang en      # all pages as a flow board, must end with 0 errors
```
Add new pages and states to `tests_ui/flow.py`, and look at the board: does the page still make sense if you ignore every word?

## Case
Parts and dimensions are in `CAD/`. Nothing has been printed and measured yet unless the README there says so; don't claim otherwise.
