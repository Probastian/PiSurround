# Contributing

Bug reports are the most useful thing right now, above all from real hardware. Please include your Raspberry Pi model, sound card, TV or console, and what you heard or saw.

## Changes

1. Try the interface without hardware: `Software/demo/run.sh`
2. Run the tests: `cd Software && make -C engine && python3 -m pytest tests`
3. Open a pull request. Small ones are easier to review.

Please write commit messages as [Conventional Commits](https://www.conventionalcommits.org): `feat: ...` for something new, `fix: ...` for a correction, `docs: ...` for documentation, and `feat!: ...` if existing setups have to change something.

- **New language:** copy `Software/control/lang/en.json`, see [Adding a language](Software/README.md#adding-a-language). A test tells you if a text is missing.
- **Sound processing:** changes that can make the output louder need a test that shows the limit still holds.
- **Cases:** say which printer and filament you used, and whether you printed it or only modelled it.

Changes to the web interface follow the style guide in [AGENTS.md](AGENTS.md#web-interface-show-dont-tell).
