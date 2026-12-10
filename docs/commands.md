# Every command

Run each from the root of the clone. Add `--help` to any command for its options. Only `extract` needs a key, an account or the network.

## Getting uv

Run `brew install uv`, or `curl -LsSf https://astral.sh/uv/install.sh | sh` and then open a new terminal (or run `source $HOME/.local/bin/env`). uv fetches Python if none is installed.

## Without uv

Python 3.9 or later:

```sh
python3 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt
python -m studymapper demo
python -m studymapper serve
```

In Git Bash on Windows the environment has no `bin` folder: activate it with `. .venv/Scripts/activate` instead.

## The commands

| Command | What it does |
|---|---|
| `uv run --locked python -m studymapper demo` | Prints the trace of Sam's last wrong answer, back to the gap. |
| `uv run --locked python -m studymapper serve` | Opens the page at http://127.0.0.1:8765, read-only, until Ctrl+C. `--no-open` leaves the browser closed. |
| `uv run --locked python -m studymapper find-gap` | Asks you the page's "Find your own gap" questions in the terminal. Your answers go into a temporary copy of the store, which is removed afterwards. |
| `uv run --locked python -m studymapper benchmark` | Makes the invented students again and checks that it gets exactly the committed figures ([what they are](benchmark.md)). It takes about two minutes. |
| `uv run --locked python -m studymapper context` | Prints a cited pack about one wrong answer for a tutor, and never sends it to a model ([the pack](context-pack.md)). |
| `check-course`, `build-course`, `trace` | Check, build and trace a course you write by hand ([how](your-own-course.md)). |
| `uv run --locked python -m studymapper build-example` | Rebuilds the store from `data/` into `work/example`, replaying the recorded model answers. No model is called. |
| `uv run --locked --group live python -m studymapper extract` | Asks the model again for the map. Needs Python 3.10 or later, and `ant auth login` or a key in `.env`; see `.env.example`. |
| `review-sample` | Prints a random sample of prerequisite links to check ([how the map was checked](checking-the-map.md)). |
| `uv run --locked python -m unittest` | Runs the tests, in two to four minutes. |

## Building the page

The static page that GitHub Pages publishes, and CI checks in WebKit (Safari's engine), is built like this (needs npm):

```sh
npm install --prefix work/browser-deps @relate/relate-wasm@1.5.0
uv run --locked python -m studymapper build-site --wasm work/browser-deps/node_modules/@relate/relate-wasm
python3 -m http.server -d work/site
```

`build-site` exports the store as 69 write statements that the tab replays, and the page checks its copy's counts against the store's own before it shows an answer. The page runs `@relate/relate-wasm` 1.5.0, Relate's WebAssembly build, in a Web Worker of the tab, with no server behind it. Add `?engine=page` to the page's address to run Relate on the page's own thread instead.
