# Python notes for a JavaScript / PHP developer

One line per idiom that differs from JS or PHP, added in the commit that first uses it.

## Project and tooling

- `uv` is npm + nvm + composer in one: `pyproject.toml` is `package.json`/`composer.json`, `uv.lock` is the lockfile, and uv also installs the Python version itself.
- `uv run <cmd>` runs inside the project's virtual environment (`.venv/`), like `npx` runs from `node_modules/.bin`; nothing is installed globally.
- The "src layout" (`src/skipwise/`) makes tests import the installed package rather than loose files, much like a PSR-4 namespace mapped to `src/`.
- A folder is a package when it has `__init__.py`; its docstring (the first string in a file) documents the module, with no separate PHPDoc syntax.
- `[dependency-groups] dev` in `pyproject.toml` is `devDependencies` / `require-dev`: installed by `uv sync`, never shipped.
- `ruff` is ESLint + Prettier (or PHP-CS-Fixer + PHPStan rules) in one binary: `ruff format` formats, `ruff check` lints.
- `mypy --strict` is `tsc --strict` / PHPStan max level: every function needs typed parameters and a return type.

## Testing

- pytest finds `test_*.py` files and `test_*` functions by name; no test classes, no `describe()` blocks needed.
- Plain `assert` is how pytest asserts; it rewrites the statement to show both sides on failure, no `expect()` / `assertEquals()`.

## Git hooks

- Hooks live in `.githooks/` and `make install` runs `git config core.hooksPath .githooks`, the dependency-free stand-in for husky (JS) or captainhook (PHP).

## Language and libraries

- Type hints (`def f(x: int) -> str`) are like TypeScript annotations: ignored at runtime, checked by mypy. Pydantic is the exception: it reads them at runtime to validate data.
- `X | None` is the Python spelling of TypeScript's `X | null` and PHP's `?X`.
- `type SkillId = int` (3.12+) is a type alias, like TypeScript's `type SkillId = number`.
- `IntEnum` members are real ints (`SkillLevel.WORKING == 3`), like a PHP backed enum you can also compare with `<`.
- `Annotated[int, Field(ge=1, le=5)]` attaches validation to a type, so every field using the alias gets the range check.
- `ConfigDict(frozen=True)` makes a Pydantic model immutable and hashable, like a PHP `readonly class`.
- `TypeAdapter(list[Skill]).validate_json(...)` validates a whole JSON array in one go, instead of `JSON.parse` plus manual checks.
- Dunder methods (`__len__`, `__contains__`, `__iter__`) make `len(g)`, `x in g` and `for s in g` work, like PHP's `Countable`/`IteratorAggregate`.
- `raise X from None` hides the original exception in the traceback; `from err` keeps it chained, like PHP's `$previous`.
- `MappingProxyType` is a read-only view of a dict, like `Object.freeze` on a map.
- pytest fixtures are injected by parameter name: a test that takes `graph` gets the `graph` fixture from `conftest.py`, no imports or `beforeEach`.
- `@pytest.mark.parametrize` runs one test per input, like Jest's `test.each` or PHPUnit data providers.
- `StrEnum` members are real strings (`GoalKind.ROLE == "role"`), so they serialise to JSON as-is, like a PHP string-backed enum.
- `importlib.resources.files("skipwise") / "data"` finds files shipped inside the package, wherever it is installed, instead of `__dir__` or `__DIR__` path joins.
- `(req,) = some_tuple` unpacks and asserts there is exactly one item, a stricter version of JS's `const [req] = arr`.
- `next((x for x in xs if cond), None)` is the idiom for "first match or None", like JS's `arr.find()` returning `undefined`.
- A `@property` is a computed attribute read without parentheses (`preset.goal`), like a JS getter.
- `@field_validator("skills")` plus `@classmethod` is a custom validation hook on one field, like a Laravel rule closure.
- `model_copy(update={...})` returns a changed copy of a frozen model, like `{...obj, key: value}` in JS or PHP 8.4's `clone` with properties.
- `typing.Self` annotates "returns an instance of this class", like PHP's `static` return type.
- `defaultdict(set)` creates a missing key's value on first access, replacing `$map[$k] ??= []` / `map[k] ??= new Set()`.
- Sorting by a tuple key (`key=lambda s: (-s.level, s.name)`) sorts by several fields at once, replacing a hand-written comparator.
- Sets support operators: `removed | {id}` is union and `removed - {id}` is difference, with no `array_merge`/`array_diff` or spread-into-`new Set()`.
- `for req, _ in pairs:` unpacks tuples in the loop header; `_` is the convention for "unused", like `[, b]` destructuring in JS.
- `graphlib.TopologicalSorter` is in the standard library: dependency ordering with no package, unlike npm's `toposort`.
- Parameters after `*` are keyword-only (`estimate_hours(0, 3, has_transfer=True, ...)`), like PHP named arguments but enforced by the signature.
- `round()` rounds halves to even (`round(2.5) == 2`), unlike JS `Math.round` and PHP `round`.

## Storage and settings

- `pydantic-settings` reads env vars into a typed class, replacing `process.env.X` / `getenv('X')` lookups scattered through the code.
- `@lru_cache` on a zero-argument function is the idiomatic lazy singleton, instead of a static `$instance` property.
- A SQLModel class with `table=True` is both a Pydantic model and a SQLAlchemy table, like an Eloquent model with typed, validated attributes.
- `with Session(engine) as session:` is a context manager: the session is closed on exit even if an error is raised, like `try/finally` built into the object.
- `yield` in a pytest fixture splits setup from teardown: code after `yield` runs when the test ends, like `afterEach`.
- `session.flush()` sends pending SQL without committing, so an auto-increment id is known before the transaction ends.
- `@dataclass(frozen=True, slots=True)` is a light immutable record from the standard library, used here for a plain container (`Knowledge`) where Pydantic validation adds nothing.
- `from skipwise.db import repository as repo` imports a module under a short name and calls `repo.get_profile(...)`, like a PHP `use ... as` alias for a namespace of functions.

## Web

- `create_app()` is an app factory: tests build a fresh app with their own settings, like Laravel's test application bootstrap.
- `Annotated[Session, Depends(get_session)]` is FastAPI dependency injection by type, like Laravel's container resolving a controller argument.
- A dependency that `yield`s (`get_session`) runs its cleanup after the response is sent, like middleware wrapped around one handler.
- `@asynccontextmanager` turns a generator into startup/shutdown code (`lifespan`): everything before `yield` runs at startup, everything after at shutdown.
- `Annotated[DetailsForm, Form()]` reads a whole HTML form into a Pydantic model, like a Laravel FormRequest.
- Plain `def` handlers run in a thread pool, so blocking database calls are fine; `async def` is only needed when awaiting something.
- Jinja2 is close to Twig: `{% extends %}`, `{% block %}`, `{% macro %}` and `|filters` work the same way.
- `math.ceil(a / b)` rounds a division up; `//` is floor division (`7 // 2 == 3`), unlike JS where `/` is always a float and you reach for `Math.floor`.
- `datetime.date` plus `timedelta(days=n)` is date arithmetic with no library, like Carbon's `addDays()` built in.
- `typing.NamedTuple` is a typed, immutable tuple with field names (`_Tick(before=..., name=..., done=...)`), lighter than a Pydantic model for an internal argument bundle.
- `Literal["skills", "gaps"]` restricts a parameter to exact values; FastAPI rejects anything else with a 422, like a TypeScript string-literal union checked at runtime.
- `dict |= {...}` merges into a dict in place, like `Object.assign(ctx, {...})` or `$ctx = [...$ctx, ...]`.
- `Path(__file__).resolve().parents[2]` is the folder two levels above this file, like PHP's `dirname(__DIR__, 2)`; anchoring paths to it makes them independent of the working directory.
- `logging.getLogger(__name__)` gives each module its own named logger, configured once with `logging.config.dictConfig`; there is no global `console.log` or `error_log` to call.
- `typing.Protocol` is structural typing, like a TypeScript interface: any class with matching methods fits, no `implements` needed. Subclassing it explicitly lets mypy check the class.
- `def ask[M: BaseModel](..., output: type[M]) -> Answer[M]` is a generic function (Python 3.12 syntax), like `function ask<M extends BaseModel>(...)` in TypeScript.
- `match mode: case FailureMode.TIMEOUT: ...` is structural pattern matching, closer to PHP 8's `match` than to `switch`: no fall-through.
- `@typing.override` marks a method that overrides a parent's, like PHP 8.3's `#[\Override]`; mypy errors if the parent has no such method.
- `string.Template("$skill").safe_substitute(values)` fills `$name` placeholders and leaves unknown ones alone, safer than `str.format` for text with braces.
- `ThreadPoolExecutor().submit(fn, **kwargs)` returns a `Future`; `.result()` waits for it, like `await` on a `Promise`. Blocking I/O (an HTTP call) releases the GIL, so two LLM calls in threads really overlap, roughly `Promise.all`.
- `rf"(?<![\w.]){re.escape(name)}(?!\w)"` is a raw f-string: no backslash escaping, plus interpolation. `re.escape` is PHP's `preg_quote`.
- A subclass of a Pydantic model adds fields (`class TransferRun(AgentRun): finding: TransferView`), and validation covers the inherited ones too, unlike a plain PHP DTO subclass.
- `case anthropic.APIStatusError(status_code=status):` matches a class *and* pulls out an attribute in one step; PHP's `match` can only compare values, so you'd need `instanceof` plus a read.
- `os.open(path, flags, 0o600)` then `os.replace(temp, path)` writes a file with owner-only permissions and swaps it in atomically, like PHP's `rename()` over a temp file, but with the mode set at creation instead of a later `chmod()`.
- `SecretStr` hides a value in `repr`, logs and errors (`**********`) until you call `.get_secret_value()`; PHP 8.2's `#[\SensitiveParameter]` does the same for stack traces only.
- `with threading.Lock():` serialises a critical section across the server's worker threads; PHP-FPM runs one request per process, so it has no equivalent, and Node's single thread rarely needs one.
- `tempfile.mkstemp(dir=...)` creates a uniquely named file with mode 0600 and `O_EXCL`, so nothing that already sits at that path (a leftover or a symlink) is ever written through; PHP's `tempnam()` is the closest match.
- `if (r := rank(s)) is not None` binds and tests in one expression (the "walrus" operator), like `if ((r = rank(s)) !== null)` in JavaScript.
- `class BridgeForm(_Form, BridgeInput)` inherits from two classes at once (PHP and Java allow one); Python merges their fields and settings in method resolution order.
