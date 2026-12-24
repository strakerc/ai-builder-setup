# Changelog

Each release of this setup, newest first. Release notes are written by
release-please from the Conventional Commit messages on main; run
`python machine_setup.py update` to see what changed since your version and
update.

## [1.6.0](https://github.com/strakerc/ai-builder-setup/compare/v1.5.1...v1.6.0) (2026-12-24)


### Features

* **rules:** new document and review rules, screenshot fallback ([#34](https://github.com/strakerc/ai-builder-setup/issues/34)) ([0066335](https://github.com/strakerc/ai-builder-setup/commit/00663357c33a41283a10c45a29adf218869f7f56))
* **setup:** report leftovers, offer tear, test docs and ship-pr ([#35](https://github.com/strakerc/ai-builder-setup/issues/35)) ([093d518](https://github.com/strakerc/ai-builder-setup/commit/093d5185dc9f6dc752aeb84ad2a7f5bebcee04d6))


### Bug Fixes

* **hooks:** start without a shell, know queues and missing checks ([#33](https://github.com/strakerc/ai-builder-setup/issues/33)) ([c3e2f07](https://github.com/strakerc/ai-builder-setup/commit/c3e2f070b45bc8ba51816239e953d42d15205434))

## [1.5.1](https://github.com/strakerc/ai-builder-setup/compare/v1.5.0...v1.5.1) (2026-12-24)


### Bug Fixes

* **setup:** drop 'all' from the install pick-lists ([#30](https://github.com/strakerc/ai-builder-setup/issues/30)) ([48c3de6](https://github.com/strakerc/ai-builder-setup/commit/48c3de65fef5329cc5b7bb3bc761a3d627837eed))
* **setup:** never install Docker Desktop without an explicit yes ([#28](https://github.com/strakerc/ai-builder-setup/issues/28)) ([f60cca0](https://github.com/strakerc/ai-builder-setup/commit/f60cca0d86dabd4f7b5656c587df0a54be9adabc))
* **update:** show the update notice weekly, not every session ([#31](https://github.com/strakerc/ai-builder-setup/issues/31)) ([609ad71](https://github.com/strakerc/ai-builder-setup/commit/609ad7150edfaca3ca665753c315bdc95b97a5b5))

## [1.5.0](https://github.com/strakerc/ai-builder-setup/compare/v1.4.0...v1.5.0) (2026-12-14)


### Features

* **update:** guide returning users through the whole upgrade ([#25](https://github.com/strakerc/ai-builder-setup/issues/25)) ([a2d3bd8](https://github.com/strakerc/ai-builder-setup/commit/a2d3bd82aacb0ded91552cfc8f3e3dedb65b9b04))
* **update:** remember a no, offer new tools, version the rules block ([#26](https://github.com/strakerc/ai-builder-setup/issues/26)) ([b513851](https://github.com/strakerc/ai-builder-setup/commit/b5138519b06cf61b10ab8a10cce10e476aa33ab6))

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
