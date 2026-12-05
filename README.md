# Simply simplify language

[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
[![Python 3.12+](https://img.shields.io/badge/python-3.12%2B-blue.svg)](pyproject.toml)
[![Version 1.8.0](https://img.shields.io/badge/version-1.8.0-green.svg)](pyproject.toml)

Rewrite German administrative texts in Einfache Sprache or Leichte Sprache,
get sentence-by-sentence writing feedback, and compare drafts from multiple
models. The Canton of Zurich developed this Streamlit prototype.

![Streamlit app with source text, a generated draft and a readability score](_imgs/app_ui.png)

> [!IMPORTANT]
> The app sends submitted text to OpenRouter and the chosen model provider. Use
> only public, non-sensitive data. Always review drafts for errors and missing
> details, ideally with people from your target audience—especially for Leichte
> Sprache.

## Usage

### Running locally

From the repository root, using [uv](https://docs.astral.sh/uv/) and Make:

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

Open <http://localhost:8080>.

### Remote deployment

Use the local or Docker setup on a remote server behind HTTPS and access
controls. In a Codespace, use the local setup and forward port 8501.

### Configuration and data handling

Models, routing (`reasoning_effort`, `subprovider`), API limits, UI thresholds,
and optional logging are configured in [`config.yaml`](config.yaml) (restart the
app after changes). See OpenRouter's [models](https://openrouter.ai/models),
[provider selection](https://openrouter.ai/docs/guides/routing/provider-selection),
and [reasoning](https://openrouter.ai/docs/guides/best-practices/reasoning-tokens)
docs. Repository tests do not verify live provider support.

Input text and the latest result stay only in the current browser session, and
Word downloads are created in memory. Optional metadata-only event logging can
be enabled in [`config.yaml`](config.yaml); provider error logs record only
error type, model ID, and HTTP status.

## Project information

### What does the app do?

- **Vereinfachen**: rewrites text in Einfache Sprache or Leichte Sprache.
- **Analysieren**: gives sentence-by-sentence feedback on the source text.
- **One-Klick**: runs every configured model in parallel and scores each draft.

You can download the source text and result as a Word document. Prompts target
Swiss Standard German.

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

### Understandability score

The [`zix`](https://github.com/machinelearningZH/zix_understandability-index)
package scores understandability from -10 to +10 (combining sentence length,
RIX readability, common words, and A1/A2/B1 vocabulary overlap) and estimates
the CEFR level (A1 to C2). Classification thresholds live in
[`config.yaml`](config.yaml). Use scores and CEFR estimates as review aids
only; check facts and language rules separately.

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

```bash
make install   # Install dependencies and Git hooks
make check     # Run formatting, lint, type, dependency, and test checks
make mutate    # Run mutation tests (set MUTATE_PATTERN to scope)
make help      # List all targets
```

## License

This project is licensed under the MIT License. See the [LICENSE](LICENSE) file for details.

## Miscellaneous

- Thanks to [LIIP](https://www.liip.ch/en) for refactoring the understandability index as an [API](https://github.com/chregu/simply-understandability-score) and [webservice](https://u15y.gpt.liip.ch/).
- Special shoutout to [Christian Stocker](https://www.linkedin.com/in/chregu/).

## Disclaimer

This software (the Software) incorporates open-source models from [Spacy](https://spacy.io/models) and uses LLMs from various providers (Model(s)). This software has been developed according to and with the intent to be used under Swiss law. Please be aware that the EU Artificial Intelligence Act (EU AI Act) may, under certain circumstances, be applicable to your use of the Software. You are solely responsible for ensuring that your use of the Software as well as of the underlying Models complies with all applicable local, national and international laws and regulations. By using this Software, you acknowledge and agree (a) that it is your responsibility to assess which laws and regulations, in particular regarding the use of AI technologies, are applicable to your intended use and to comply therewith, and (b) that you will hold us harmless from any action, claims, liability or loss in respect of your use of the Software.
