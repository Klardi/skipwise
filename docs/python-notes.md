# Python notes for a JavaScript / PHP developer

One line per idiom that differs from JS or PHP, added in the commit that first uses it.

## Project and tooling

- `uv` is npm + nvm + composer in one: `pyproject.toml` is `package.json`/`composer.json`, `uv.lock` is the lockfile, and uv also installs the Python version itself.
- `uv run <cmd>` runs inside the project's virtual environment (`.venv/`), like `npx` runs from `node_modules/.bin`; nothing is installed globally.
- The "src layout" (`src/skipwise/`) makes tests import the installed package rather than loose files, much like a PSR-4 namespace mapped to `src/`.
- A folder is a package when it has `__init__.py`; its docstring (the first string in a file) documents the module, with no separate PHPDoc syntax.
