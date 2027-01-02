# Code signing policy

**Status:** SteadyClick releases aren't signed yet. This is the policy that will apply
once the project is approved for free signing by the
[SignPath Foundation](https://signpath.org/).

## Who does what

| Role | Member |
| --- | --- |
| Author | [Hahnter](https://github.com/Hahnter) |
| Reviewer | [Hahnter](https://github.com/Hahnter) |
| Approver | [Hahnter](https://github.com/Hahnter) |

Every member must use multi-factor authentication on GitHub and SignPath.

## What gets signed

- Only `SteadyClick.exe`, built from this repository by GitHub Actions.
- Every release needs manual approval before it's signed.
- Changes from anyone else are reviewed before they're merged.

## Privacy

SteadyClick will not transfer any information to other networked systems. It never
connects to the internet. See [Settings and privacy](../README.md#settings-and-privacy).

## To do

1. Turn on two-factor authentication for GitHub.
2. Apply at [signpath.org](https://signpath.org/). Check the current terms first.
3. After approval, add the signing step to `.github/workflows/release.yml`. Sign the EXE
   before the ZIP and checksums are made.
4. Replace the status above with: "Free code signing provided by SignPath.io, certificate
   by SignPath Foundation". Add the same line to the README and release notes.

Signing shows who published the app. Windows may still warn about a new release until
enough people have downloaded it.
