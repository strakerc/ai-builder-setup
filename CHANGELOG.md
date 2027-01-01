# Changelog

Each release of this setup, newest first. Release notes are written by
release-please from the "Release note" section of each merged PR; run
`python machine_setup.py update` to see what changed since your version and
update.

## [1.9.0](https://github.com/strakerc/ai-builder-setup/compare/v1.8.0...v1.9.0) (2027-01-01)


### Features

* **os:** A new, separate command, `machine_setup.py os`, offers optional apps for your computer: TrafficMonitor and ShareX on Windows; iStat Menus, BetterTouchTool, Thaw and Shottr on a Mac. ([33d7e78](https://github.com/strakerc/ai-builder-setup/commit/33d7e788922fa30155a4d9d38b9e11e5da832253))
* **os:** The Mac guide now has a BetterTouchTool settings file you can import to get all its window, screenshot and lock shortcuts at once. ([33d7e78](https://github.com/strakerc/ai-builder-setup/commit/33d7e788922fa30155a4d9d38b9e11e5da832253))
* **os:** The TrafficMonitor settings file uses the Cascadia Mono font, and the Windows guide says where to get it. ([f425410](https://github.com/strakerc/ai-builder-setup/commit/f425410ccff1e79da9bec8b580879d7e42070204))
* **os:** The Windows guide now has a TrafficMonitor settings file that puts CPU, memory, GPU and disk in the taskbar. ([33d7e78](https://github.com/strakerc/ai-builder-setup/commit/33d7e788922fa30155a4d9d38b9e11e5da832253))

## [1.8.0](https://github.com/strakerc/ai-builder-setup/compare/v1.7.1...v1.8.0) (2027-01-01)


### Features

* **rules:** If you have models from both Anthropic and OpenAI, each PR now gets one review from each company's model; with only one company's, the review rule is unchanged. ([b49c72f](https://github.com/strakerc/ai-builder-setup/commit/b49c72fd8ee4477d2d639112e24b1b09f5faad08))

## [1.7.1](https://github.com/strakerc/ai-builder-setup/compare/v1.7.0...v1.7.1) (2026-12-28)


### Bug Fixes

* **rules:** Asking for a specific PR to be merged now counts as the go-ahead when every check passed, in both Claude Code and Codex. ([30efa14](https://github.com/strakerc/ai-builder-setup/commit/30efa14563a7ad10cf2f0f4f04800de761296aca))
* **update:** After an upgrade, `update` now tells you if an older copy of the tool is still the one that runs, and where it is. ([6df36b5](https://github.com/strakerc/ai-builder-setup/commit/6df36b5c0c9a475ffd5637e3e92808d277308de0))

## [1.7.0](https://github.com/strakerc/ai-builder-setup/compare/v1.6.0...v1.7.0) (2026-12-27)


### Features

* **hooks:** A new optional step, `names-hook`, reminds Claude Code and Codex with every message to call things by name instead of by number or code. ([054e9fd](https://github.com/strakerc/ai-builder-setup/commit/054e9fd1493f04a624276574dfdbee1246175219))
* **rules:** The working rules now tell your agent to build pages that work without color cues and at phone, tablet and desktop widths, to keep private data out of PRs, and to ask again when a change you approved has changed since. ([a422be3](https://github.com/strakerc/ai-builder-setup/commit/a422be3a68851214019197a26840eb388d41dda1))
* **setup:** There's now a Linux guide. The rules, permissions, hooks and `update` work there, though `check` and `fix` don't yet. ([054e9fd](https://github.com/strakerc/ai-builder-setup/commit/054e9fd1493f04a624276574dfdbee1246175219))
* **update:** `update` now describes each change in plain language, and still shows notes you missed if you updated with `git pull`. ([51cdc53](https://github.com/strakerc/ai-builder-setup/commit/51cdc5316a65997e14fa85b5bc111316f5042267))
* **update:** `update` now offers upgrades for your outdated tools, one question at a time, on Windows, Mac and Linux. ([054e9fd](https://github.com/strakerc/ai-builder-setup/commit/054e9fd1493f04a624276574dfdbee1246175219))


### Bug Fixes

* **rules:** Claude can now write only the rules change you were shown: if anything changed since the preview, it writes nothing and shows you the new one. ([fe28d39](https://github.com/strakerc/ai-builder-setup/commit/fe28d3980475c33d660787de51c5f3bd30bf0668))
* **rules:** The working rules, skills and hooks now go to the folders `CLAUDE_CONFIG_DIR` and `CODEX_HOME` name, when you set them. ([fe28d39](https://github.com/strakerc/ai-builder-setup/commit/fe28d3980475c33d660787de51c5f3bd30bf0668))
* **update:** On Linux, the commands `update` prints now start with `python3`, so you can copy them as they are. ([054e9fd](https://github.com/strakerc/ai-builder-setup/commit/054e9fd1493f04a624276574dfdbee1246175219))

## [1.6.0](https://github.com/strakerc/ai-builder-setup/compare/v1.5.1...v1.6.0) (2026-12-24)


### Features

* **rules:** The working rules now tell your agent to warn you when someone else just saved a shared document, to stop polishing once you say to merge, and to put screenshots on their own branch when `gh` can't upload them. ([#34](https://github.com/strakerc/ai-builder-setup/issues/34)) ([0066335](https://github.com/strakerc/ai-builder-setup/commit/00663357c33a41283a10c45a29adf218869f7f56))
* **setup:** `check` and `update` now list what an earlier setup left behind, such as a skill that loads twice, with how to fix each one, and `fix` offers tear, a free tool for finding timing bugs. ([#35](https://github.com/strakerc/ai-builder-setup/issues/35)) ([093d518](https://github.com/strakerc/ai-builder-setup/commit/093d5185dc9f6dc752aeb84ad2a7f5bebcee04d6))


### Bug Fixes

* **hooks:** The merge hook no longer blocks a PR that's behind a base with a merge queue, and asks you when a PR's checks haven't started yet. Both Claude Code hooks now start without a shell, so run `update --status` to see which to add again. ([#33](https://github.com/strakerc/ai-builder-setup/issues/33)) ([c3e2f07](https://github.com/strakerc/ai-builder-setup/commit/c3e2f070b45bc8ba51816239e953d42d15205434))

## [1.5.1](https://github.com/strakerc/ai-builder-setup/compare/v1.5.0...v1.5.1) (2026-12-24)


### Bug Fixes

* **setup:** The install lists no longer accept `all`: you type the number of each tool you want, so nothing is installed by accident. ([#30](https://github.com/strakerc/ai-builder-setup/issues/30)) ([48c3de6](https://github.com/strakerc/ai-builder-setup/commit/48c3de65fef5329cc5b7bb3bc761a3d627837eed))
* **setup:** Docker Desktop is installed only after its own question, which spells out what it costs you, and on Windows only once WSL 2 is there. ([#28](https://github.com/strakerc/ai-builder-setup/issues/28)) ([f60cca0](https://github.com/strakerc/ai-builder-setup/commit/f60cca0d86dabd4f7b5656c587df0a54be9adabc))
* **update:** The notice that a new release is out now shows at most once a week, not at every session start. ([#31](https://github.com/strakerc/ai-builder-setup/issues/31)) ([609ad71](https://github.com/strakerc/ai-builder-setup/commit/609ad7150edfaca3ca665753c315bdc95b97a5b5))

## [1.5.0](https://github.com/strakerc/ai-builder-setup/compare/v1.4.0...v1.5.0) (2026-12-14)


### Features

* **update:** `update` now ends with a list of everything on this machine that's older than the release, with the command for each and who runs it. ([#25](https://github.com/strakerc/ai-builder-setup/issues/25)) ([a2d3bd8](https://github.com/strakerc/ai-builder-setup/commit/a2d3bd82aacb0ded91552cfc8f3e3dedb65b9b04))
* **update:** `update` now offers new tools and remembers the ones you say no to, and tells you when your working rules are older, newer or edited by hand. ([#26](https://github.com/strakerc/ai-builder-setup/issues/26)) ([b513851](https://github.com/strakerc/ai-builder-setup/commit/b5138519b06cf61b10ab8a10cce10e476aa33ab6))

## [1.4.0](https://github.com/strakerc/ai-builder-setup/compare/v1.3.2...v1.4.0) (2026-12-14)


### Features

* **rules:** upload PR screenshots and video with gh --attach ([#23](https://github.com/strakerc/ai-builder-setup/issues/23)) ([9487e30](https://github.com/strakerc/ai-builder-setup/commit/9487e3074b59cf90d89da887983916039f23fa39))

## [1.3.2](https://github.com/strakerc/ai-builder-setup/compare/v1.3.1...v1.3.2) (2026-12-14)


### ci

* **release:** release docs and rules changes ([#21](https://github.com/strakerc/ai-builder-setup/issues/21)) ([4ca15d1](https://github.com/strakerc/ai-builder-setup/commit/4ca15d15f9d8ec35b48cec9510cf386d645877d7))


### Documentation

* add a PR template and rename its first two sections ([#20](https://github.com/strakerc/ai-builder-setup/issues/20)) ([7d86362](https://github.com/strakerc/ai-builder-setup/commit/7d863629e4b53d5aee2150568cc9817cd9a8063d))

## [1.3.1](https://github.com/strakerc/ai-builder-setup/compare/v1.3.0...v1.3.1) (2026-12-14)


### Bug Fixes

* **update:** run the rules step from the newly pulled code ([#18](https://github.com/strakerc/ai-builder-setup/issues/18)) ([bb79646](https://github.com/strakerc/ai-builder-setup/commit/bb796468956ae277d2d5e7aa49538ebb57707f2a))

## [1.3.0](https://github.com/strakerc/ai-builder-setup/compare/v1.2.1...v1.3.0) (2026-12-14)


### Features

* **hook:** add the update check to Codex too ([#16](https://github.com/strakerc/ai-builder-setup/issues/16)) ([89f5338](https://github.com/strakerc/ai-builder-setup/commit/89f533824222bdbae636840cc4452037ad9a7c1c))
* **rules:** slim the working rules and add a ship-pr skill ([#14](https://github.com/strakerc/ai-builder-setup/issues/14)) ([a46202c](https://github.com/strakerc/ai-builder-setup/commit/a46202cc25f236e934c7b2f9d58158a748158ea2))


### Bug Fixes

* **catalog:** detect Windows desktop apps and use current plugin and skill names ([#15](https://github.com/strakerc/ai-builder-setup/issues/15)) ([58372ca](https://github.com/strakerc/ai-builder-setup/commit/58372ca5d259adf3d76436b925892e995687e30f))

## [1.2.1](https://github.com/strakerc/ai-builder-setup/compare/v1.2.0...v1.2.1) (2026-12-13)


### Bug Fixes

* **shell:** guard tool init lines so a missing tool doesn't break new shells ([#12](https://github.com/strakerc/ai-builder-setup/issues/12)) ([67fbb1b](https://github.com/strakerc/ai-builder-setup/commit/67fbb1b5728efe26132185a4747ec32540c9e17e))

## [1.2.0](https://github.com/strakerc/ai-builder-setup/compare/v1.1.1...v1.2.0) (2026-12-13)


### Features

* add merge rules, GitHub lessons and an optional merge hook ([#10](https://github.com/strakerc/ai-builder-setup/issues/10)) ([f65fdcd](https://github.com/strakerc/ai-builder-setup/commit/f65fdcd9f0372655fc5941f7a6af19fc1609812b))

## [1.1.1](https://github.com/strakerc/ai-builder-setup/compare/v1.1.0...v1.1.1) (2026-12-13)


### Bug Fixes

* point the README at the repo's real name ([#8](https://github.com/strakerc/ai-builder-setup/issues/8)) ([997f441](https://github.com/strakerc/ai-builder-setup/commit/997f441ccc9c1f9aeef680e1a8f12de35424f249))

## [1.1.0](https://github.com/strakerc/ai-builder-setup/compare/v1.0.0...v1.1.0) (2026-12-13)


### Features

* CI and deploy rules, ported working rules, versioned releases ([#6](https://github.com/strakerc/ai-builder-setup/issues/6)) ([075046f](https://github.com/strakerc/ai-builder-setup/commit/075046f2ceeba1c43d25e418c938f29013dae4c5))

## 1.0.0 (2026-12-13)

The first versioned release: the cross-OS runner (`machine_setup.py`), the
Windows and Mac guides, the working rules and the lessons, as of commit
49e2f1c.
