# Simply simplify language

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](pyproject.toml)
[![Version 1.7.1](https://img.shields.io/badge/version-1.7.1-green.svg)](pyproject.toml)

Rewrite German administrative texts in Einfache Sprache or Leichte Sprache,
get sentence-by-sentence writing feedback, and compare drafts from multiple
models. The Canton of Zurich developed this Streamlit prototype.

<details>

<summary>Contents</summary>

- [Usage](#usage)
- [Project information](#project-information)
  - [What does the app do?](#what-does-the-app-do)
  - [What does it cost?](#what-does-it-cost)
  - [Our language guidelines](#our-language-guidelines)
  - [How does the understandability score work?](#how-does-the-understandability-score-work)
  - [What does the score mean?](#what-does-the-score-mean)
- [Project team](#project-team)
- [Feedback and contributing](#feedback-and-contributing)
- [License](#license)
- [Miscellaneous](#miscellaneous)
- [Disclaimer](#disclaimer)

</details>

![Streamlit app with source text, a generated draft and a readability score](_imgs/app_ui.png)

> [!IMPORTANT]
> The app sends submitted text to OpenRouter and the chosen model provider. Use
> only public, non-sensitive data. Always review drafts for errors and missing
> details, ideally with people from your target audience—especially for Leichte
> Sprache.

## Usage

### Running locally

From the repository root, use [uv](https://docs.astral.sh/uv/) 0.13.6 or newer
and Make (`uv` selects Python 3.12 by default).

```bash
make sync
cp -n _streamlit_app/.env_example _streamlit_app/.env
```

Set `OPENROUTER_API_KEY` in `_streamlit_app/.env` or as an environment variable
([API keys](https://openrouter.ai/keys) · [Credits](https://openrouter.ai/credits)),
then start the app:

```bash
make run
```

Open <http://localhost:8501>.

### Running with Docker

Set `OPENROUTER_API_KEY` in `_streamlit_app/.env`, then build and start the
container:

```bash
make docker-build
make docker-run
```

Open <http://localhost:8080>. Docker loads `_streamlit_app/.env` at startup and
excludes it from image builds.

### Remote deployment

Use the local or Docker setup on a remote server behind HTTPS and access
controls. In a Codespace, use the local setup and forward port 8501.

### Configuring models

Edit `config.yaml` to change the available models:

- `name`: Display name in the app.
- `id`: OpenRouter model ID (e.g., `anthropic/claude-opus-5.5`,
  `openai/gpt-6.2-sol`).
- `reasoning_effort`: Optional reasoning level (`default`, `none`, `minimal`,
  `low`, `medium`, `high`, `xhigh`, `max`). `default` leaves it to the model.
- `subprovider`: Optional provider name or list (e.g., `"openai"` or
  `["openai/flex", "openai"]`); `default` allows any provider. OpenRouter picks
  the lowest-priced provider and falls back only within your list. Setting
  `subprovider` or `reasoning_effort` limits routing to providers that support
  those options. Repository tests do not verify live provider support.

Model names and IDs must be unique, and changes apply to all modes after
restarting the app. See OpenRouter's [models](https://openrouter.ai/models),
[provider selection](https://openrouter.ai/docs/guides/routing/provider-selection),
and [reasoning](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens)
docs.

Other defaults in `config.yaml`: 10,000-character input limit, 120-second
timeout, up to two retries, 8,192-token response limit, and
`api.temperature: "default"` (set a decimal such as `0.3` to override).

### Data handling

Input text and the latest result stay only in the current browser session, and
Word downloads are created in memory.

Optional event logging records text lengths, selected model, runtime, mode, and
success status. Set `logging.enabled: true` in `config.yaml` to write JSON lines
to `_streamlit_app/app.log` (or set `logging.filename`). One-Click logs the
model selected in the UI.

Failed model calls still write full error traces to standard logs even when
event logging is off; provider errors can include submitted text. See
[PLAN.md](PLAN.md) for the planned fix.

## Project information

### What does the app do?

- **Vereinfachen**: rewrites text using the chosen language level and model.
- **Analysieren**: gives sentence-by-sentence feedback on the source text.
- **One-Klick**: runs every configured model at once, shows each draft with its
  score when available, lists failed models, and shows an error if all fail.

The app defaults to Einfache Sprache. Turning on Leichte Sprache adds a condense
option (on by default). You can download source text and results as a Word
document. Prompts use Swiss Standard German, and `ß` is replaced with `ss` in
results.

### What does it cost?

Model calls use your OpenRouter account and depend on the model, text length,
reasoning level, and retries; One-Click calls every configured model. Check
[OpenRouter pricing](https://openrouter.ai/models) before use (this repository
has no pricing benchmarks) and account separately for hosting costs.

### Our language guidelines

Prompts live in [`_streamlit_app/utils_prompts.py`](_streamlit_app/utils_prompts.py)
and can be adapted to your organization's guidelines. They are based mainly on
these Canton of Zurich guidelines:

- [General language guidelines zh.ch](https://www.zh.ch/de/webangebote-entwickeln-und-gestalten/inhalt/inhalte-gestalten/informationen-bereitstellen/umgang-mit-sprache.html)
- [Language guidelines Leichte Sprache](https://www.zh.ch/de/webangebote-entwickeln-und-gestalten/inhalt/barrierefreiheit/regeln-fuer-leichte-sprache.html)
- [Guidelines Strassenverkehrsamt](https://www.zh.ch/content/dam/zhweb/bilder-dokumente/themen/politik-staat/teilhabe/erfolgsbeispiele-teilhabe/Sprachleitfaden_Strassenverkehrsamt_Maerz_2022.pdf)

### How does the understandability score work?

The [`zix`](https://github.com/machinelearningZH/zix_understandability-index)
package (pinned in `pyproject.toml` and `uv.lock`) scores understandability from
-10 to +10 and estimates the CEFR language level (A1 to C2). It loads in the
background after the page opens so startup stays fast.

ZIX combines sentence length, the RIX readability index, common words, and
A1/A2/B1 vocabulary overlap. Use scores and CEFR estimates as review aids only;
check facts and language rules separately.

### What does the score mean?

Using configurable thresholds in `config.yaml`, the app classifies the exact
(unrounded) score as:

- Below -2: hard to understand (`schwer verständlich`)
- From -2 to below 0: moderately understandable (`nur mässig verständlich`)
- 0 and above: understandable (`gut verständlich`)

Displayed numbers are rounded, while categories and CEFR estimates use the exact
score. Single simplification shows the output score and change from the source;
analysis shows the source score; One-Click shows each draft's score inline and
the source score in the score panel.

Unscorable source text is rejected before calling a model. An unscorable draft
remains visible and downloadable, with its score marked unavailable.

![Illustration of the ZIX score and estimated CEFR levels](_imgs/zix_scores.jpg)

## Project team

Contributors from the cantonal administration of Zurich (roles as recorded by
the project):

- **Simone Luchetta, Roger Zedi** - [Team Informationszugang & Dialog, Staatskanzlei](https://www.zh.ch/de/staatskanzlei/digitale-verwaltung/team.html)
- **Emek Sahin, Peter Hotz** - [Team Kommunikation & Entwicklung, Strassenverkehrsamt](https://www.zh.ch/de/sicherheitsdirektion/strassenverkehrsamt.html)
- **Roger Meier** - [Generalsekretariat, Direktion der Justiz und des Inneren](https://www.zh.ch/de/direktion-der-justiz-und-des-innern/generalsekretariat.html#2092000119)
- **Matthias Mazenauer** - [Co-Leiter, Amt für Statistik und Daten](https://www.zh.ch/de/direktion-der-justiz-und-des-innern/amt-fuer-statistik-und-daten/amtsleitung.html)
- **Marisol Keller, Céline Colombo** - [Koordinationsstelle Teilhabe, Amt für Statistik und Daten](https://www.zh.ch/de/politik-staat/teilhabe.html)
- **Patrick Arnecke, Chantal Amrhein, Dominik Frefel** - [Team Data, Amt für Statistik und Daten](https://www.zh.ch/de/direktion-der-justiz-und-des-innern/amt-fuer-statistik-und-daten/data.html)

Special thanks to [**Government Councillor Jacqueline Fehr**](https://www.zh.ch/en/direktion-der-justiz-und-des-innern/regierungsraetin-jacqueline-fehr.html) for initiating and supporting the project.

## Feedback and contributing

We welcome feedback and contributions! [Email us](mailto:datashop@statistik.zh.ch)
or open an issue or pull request.

Run `make install` to install dependencies and Git hooks, and run the full local
quality check before submitting changes:

```bash
make check
```

`make check` checks [`ruff`](https://docs.astral.sh/ruff/) formatting, lint, and
tests without changing files. `make pre-commit` runs commit hooks on all files
and may edit them. Pre-push hooks also run tests and container validation
(skipping the Docker build locally if Docker is unavailable; CI requires it).
Run `make help` for all commands.

Run mutation tests with `uv run mutmut run` and check survivors with
`uv run mutmut results` (see [NOTES.md](NOTES.md#offline-and-mutation-tests)).

CI runs pre-commit checks and offline tests on Python 3.13 for pull requests,
pushes to `main`, and manual runs, and scans new commits for secrets on pull
requests and pushes to `main`. Pushes to `main` and manual runs also test Python
3.12 and build, health-check (without an API key), and vulnerability-scan the
Docker image. A separate workflow scans the full Git history weekly and on
demand.

## License

This project is licensed under the MIT License. See the [LICENSE](LICENSE) file for details.

## Miscellaneous

- Thanks to [LIIP](https://www.liip.ch/en) for refactoring the understandability index as an [API](https://github.com/chregu/simply-understandability-score) and [webservice](https://u15y.gpt.liip.ch/).
- Special shoutout to [Christian Stocker](https://www.linkedin.com/in/chregu/).

## Disclaimer

This software (the Software) incorporates open-source models from [Spacy](https://spacy.io/models) and uses LLMs from various providers (Model(s)). This software has been developed according to and with the intent to be used under Swiss law. Please be aware that the EU Artificial Intelligence Act (EU AI Act) may, under certain circumstances, be applicable to your use of the Software. You are solely responsible for ensuring that your use of the Software as well as of the underlying Models complies with all applicable local, national and international laws and regulations. By using this Software, you acknowledge and agree (a) that it is your responsibility to assess which laws and regulations, in particular regarding the use of AI technologies, are applicable to your intended use and to comply therewith, and (b) that you will hold us harmless from any action, claims, liability or loss in respect of your use of the Software.
