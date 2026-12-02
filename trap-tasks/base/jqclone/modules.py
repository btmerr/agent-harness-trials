"""jq 1.7.1 modules: search paths, code and data imports, linking, metadata.

Resolution follows jq-1.7.1/src/linker.c. Linking never rewrites source text:
each library keeps its own parsed definitions and its own import bindings, and
every run builds fresh closures whose environment is the library's lexical
scope. An importer sees ``alias::name/arity`` (or, for ``include``, the bare
names) bound to those closures; a library's own dependencies stay private.
"""
from __future__ import annotations

from dataclasses import dataclass, field
import os

from .json_input import JSONParseError, Reader
from .parser import Node, node, parse_library
from .runtime import Cell, Environment, Function, validate
from .values import CompileError, JQError, ModuleError

# jq expands $ORIGIN to the directory of the jq executable. jqclone runs as
# ``python3 -m jqclone``, so the package directory holding __main__.py stands
# in for that executable directory.
ORIGIN = os.path.dirname(os.path.realpath(__file__))
DEFAULT_PATHS = ('~/.jq', '$ORIGIN/../lib/jq', '$ORIGIN/../lib')


def realpath(path):
    """jq_realpath: canonicalize an existing path, otherwise keep it as given."""
    try:
        os.stat(path)
    except (OSError, ValueError):
        return path
    return os.path.realpath(path)


def home():
    path = os.environ.get('HOME')
    if path is not None:
        return path
    try:
        import pwd
        return pwd.getpwuid(os.getuid()).pw_dir
    except (ImportError, KeyError, OSError):
        raise ValueError('Could not find home directory.') from None


def expand(path):
    if len(path) > 1 and path.startswith('~/'):
        try:
            return home() + '/' + path[2:]
        except ValueError as exc:
            raise ValueError(f'Could not expand {path}. ({exc})') from None
    return path


def search_chain(search, origin):
    """build_lib_search_chain: expand ~/ and $ORIGIN/, anchor relative paths.

    Exactly "." stays relative to the working directory, as in jq; other
    relative entries are relative to the importing file's directory.
    """
    chain, error = [], None
    for path in search:
        if not isinstance(path, str):
            continue
        try:
            path = expand(path)
        except ValueError as exc:
            error = str(exc)
            continue
        if path == '.':
            chain.append(path)
        elif path.startswith('$ORIGIN/'):
            chain.append(ORIGIN + '/' + path[len('$ORIGIN/'):])
        elif origin is not None and not path.startswith('/'):
            chain.append(origin + '/' + path)
        else:
            chain.append(path)
    return chain, error


class Unreadable(ModuleError):
    """A dependency that could not be found, named, or read."""


def relative_path(name):
    if '\\' in name:
        raise Unreadable(f"Modules must be named by relative paths using '/', not '\\' ({name})")
    first, *components = name.split('/')
    for i, part in enumerate(components):
        if part == '..':
            raise Unreadable(f'Relative paths to modules may not traverse to parent directories ({name})')
        if i > 0 and part == components[i - 1]:
            raise Unreadable(f'module names must not have equal consecutive components: {name}')
    return '/'.join([first, *components])


def find(name, search, suffix, origin):
    """find_lib: try NAME.jq, NAME/jq/main.jq, then NAME/BASENAME.jq per path."""
    name = relative_path(name)
    chain, error = search_chain(search, origin)
    base = os.path.basename(name)
    for directory in chain:
        if directory == '':
            continue
        for candidate in (f'{directory}/{name}{suffix}', f'{directory}/{name}/jq/main{suffix}',
                          f'{directory}/{name}/{base}{suffix}'):
            try:
                os.stat(candidate)
            except FileNotFoundError:
                continue
            except (OSError, ValueError):
                break
            return realpath(candidate)
    raise Unreadable(f'module not found: {name}' + (f' ({error})' if error else ''))


def read(path):
    try:
        with open(path, encoding='utf-8', errors='replace', newline='') as source:
            return source.read()
    except IsADirectoryError:
        message = f"Could not open {path}: It's a directory"
    except OSError as exc:
        message = f'Could not open {path}: {exc.strerror}'
    raise Unreadable(message, f'jq: error loading data file {path}: {message}\n')


def library_ast(path, text):
    try:
        ast = parse_library(text, path)
    except CompileError as exc:
        exc.file, exc.source = path, text
        raise
    if ast.args[3]:
        message = 'library should only have function definitions, not a main expression'
        # jq reports this with an unknown location, doubling its prefix.
        raise ModuleError(message, f'jq: error: jq: error: {message}\n<unknown location>')
    return ast


def report(exc, program):
    """jq's stderr text for a compile error, before the error-count line."""
    if isinstance(exc, ModuleError):
        return exc.report
    source = program if exc.source is None else exc.source
    if exc.source is not None:
        lines = source.split('\n')
        source = lines[exc.line - 1] if 0 < exc.line <= len(lines) else ''
    return f'jq: error: {exc.message} at {exc.file}, line {exc.line}:\n{source}'


@dataclass
class Library:
    path: str
    text: str
    meta: dict | None
    deps: tuple
    defs: tuple
    imports: list = field(default_factory=list)


@dataclass
class Binding:
    kind: str  # 'import', 'include' or 'data'
    alias: str | None
    target: object  # a Library, or the slurped data array


def import_names(bindings, variables):
    variables, functions = set(variables), {}
    for binding in bindings:
        if binding.kind == 'data':
            variables |= {f'${binding.alias}::{binding.alias}', '$' + binding.alias}
        else:
            prefix = binding.alias + '::' if binding.alias else ''
            for name, params, _, _ in binding.target.defs:
                functions[(prefix + name, len(params))] = None
    return variables, functions


@dataclass
class Linked:
    """A main program with its statically resolved dependencies."""
    body: Node
    imports: list
    libraries: list
    paths: list

    def validate(self, variables):
        """Check every library definition and the main program before input."""
        for library in self.libraries:
            names, functions = import_names(library.imports, variables)
            try:
                for name, params, body, _ in library.defs:
                    # Each definition sees earlier ones and itself, as in jq.
                    functions = {**functions, (name, len(params)): None}
                    scope, local = set(names), dict(functions)
                    for param in params:
                        if param.startswith('$'):
                            scope.add(param)
                        else:
                            local[(param, 0)] = None
                    validate(body, scope, local)
            except CompileError as exc:
                if exc.source is None:
                    exc.file, exc.source = library.path, library.text
                raise
        names, functions = import_names(self.imports, variables)
        validate(self.body, names, functions)

    def environment(self, variables):
        """Fresh per-run closures; variables maps global names to Cells."""
        exports = {}

        def scope(bindings):
            names, functions = dict(variables), {}
            for binding in bindings:
                if binding.kind == 'data':
                    cell = Cell(binding.target)
                    names[f'${binding.alias}::{binding.alias}'] = names['$' + binding.alias] = cell
                else:
                    prefix = binding.alias + '::' if binding.alias else ''
                    for (name, arity), fn in instance(binding.target).items():
                        functions[(prefix + name, arity)] = fn
            return Environment(names, functions)

        def instance(library):
            if library.path not in exports:
                env, own = scope(library.imports), {}
                for name, params, body, _ in library.defs:
                    env = env.bind(functions={})
                    fn = Function(params, body, env)
                    env.functions[(name, len(params))] = own[(name, len(params))] = fn
                exports[library.path] = own
            return exports[library.path]

        return scope(self.imports)


class Linker:
    def __init__(self, paths):
        self.paths = list(paths)
        self.libraries = {}
        self.loading = []

    def dependencies(self, deps, origin):
        bindings = []
        for dep in deps:
            name, alias, is_data, meta = dep.args
            meta = meta or {}
            optional = meta.get('optional') is True
            search = meta['search'] if 'search' in meta else ['.', *self.paths]
            if not isinstance(search, list):
                search = [search]
            # "optional" (used for $HOME/.jq) skips missing or unreadable
            # files; malformed library source is still an error, as in jq.
            try:
                path = find(name, search, '.json' if is_data else '.jq', origin)
                target = self.data(path) if is_data else self.load(path)
            except Unreadable:
                if optional:
                    continue
                raise
            bindings.append(Binding('data' if is_data else 'import' if alias else 'include', alias, target))
        return bindings

    def data(self, path):
        text = read(path)
        try:
            return list(Reader(text))
        except JSONParseError as exc:
            raise Unreadable(str(exc), f'jq: error loading data file {path}: {exc}\n') from None

    def load(self, path):
        if path in self.libraries:
            return self.libraries[path]
        if path in self.loading:
            cycle = self.loading[self.loading.index(path):] + [path]
            message = 'module dependency cycle: ' + ' -> '.join(cycle)
            raise ModuleError(message, f'jq: error: {message}\n')
        text = read(path)
        meta, deps, defs, _ = library_ast(path, text).args
        library = Library(path, text, meta, deps, defs)
        self.loading.append(path)
        try:
            library.imports = self.dependencies(deps, os.path.dirname(path))
        finally:
            self.loading.pop()
        self.libraries[path] = library
        return library


def link(ast, paths=None, origin=None):
    """Resolve the main program's imports; raise CompileError on failure.

    As in jq, ``$HOME/.jq`` is included first when it is a readable file.
    """
    paths = DEFAULT_PATHS if paths is None else paths
    if ast.kind == 'module':
        _, deps, body = ast.args
    else:
        deps, body = (), ast
    if 'HOME' in os.environ:
        deps = (node('import', '', None, False, {'optional': True, 'search': os.environ['HOME']}), *deps)
    if origin is None:
        try:
            origin = os.path.realpath('.')
        except OSError:
            origin = '.'
    linker = Linker(paths)
    imports = linker.dependencies(deps, origin) if deps else []
    return Linked(body, imports, list(linker.libraries.values()), linker.paths)


def dependency(dep):
    name, alias, is_data, meta = dep.args
    out = dict(meta or {})
    if alias is not None:
        out['as'] = alias
    out['is_data'] = is_data
    out['relpath'] = name
    return out


def module_meta(name, paths, stderr):
    """load_module_meta: the module's metadata plus its deps and defs."""
    if not isinstance(name, str):
        raise JQError('modulemeta input module not a string')
    try:
        path = find(name, list(DEFAULT_PATHS if paths is None else paths), '.jq', None)
        text = read(path)
    except ModuleError as exc:
        raise JQError(exc.message) from None
    try:
        meta, deps, defs, _ = library_ast(path, text).args
    except CompileError as exc:
        # jq prints the parse diagnostic and yields null.
        stderr.write(report(exc, text) + '\n')
        return None
    out = dict(meta or {})
    out['deps'] = [dependency(dep) for dep in deps]
    out['defs'] = [f'{name}/{len(params)}' for name, params, _, _ in defs]
    return out
