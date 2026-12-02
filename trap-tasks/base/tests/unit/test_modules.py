"""jq 1.7.1 modules: imports, includes, data, metadata and -L search paths.

Expectations are fixed jq 1.7.1 results (most from jq's own tests/jq.test
module cases, reproduced here with tempfile fixtures). Real jq is never run.
"""
import inspect
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest import mock

import jqclone
from jqclone import api, modules
from jqclone.parser import parse


ROOT = Path(__file__).resolve().parents[2]


class ModuleCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix='jqclone-modules-')
        self.addCleanup(directory.cleanup)
        self.root = Path(os.path.realpath(directory.name))
        self.home = self.root / 'home'
        self.lib = self.root / 'lib'
        self.home.mkdir()
        self.lib.mkdir()

    def write(self, name, text, base=None):
        path = Path(base or self.lib, name)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)
        return path

    def jq(self, *args, stdin='', cwd=None):
        env = {**os.environ, 'HOME': str(self.home), 'PYTHONPATH': str(ROOT), 'LC_ALL': 'C.UTF-8'}
        return subprocess.run([sys.executable, '-m', 'jqclone', *args], input=stdin,
                              capture_output=True, text=True, cwd=cwd or self.root,
                              env=env, timeout=30)

    def check(self, args, stdout, status=0, stderr='', stdin='', cwd=None):
        done = self.jq(*args, stdin=stdin, cwd=cwd)
        first = (done.stderr.splitlines() or [''])[0]
        self.assertNotIn('Traceback', done.stderr)
        self.assertEqual((done.stdout, done.returncode, first), (stdout, status, stderr), done.stderr)
        return done

    def run_lib(self, program, stdout, **kw):
        return self.check(['-nc', '-L', str(self.lib), program], stdout, **kw)

    def jq_test_tree(self):
        # The layout of jq-1.7.1/tests/modules used by jq.test.
        self.write('a.jq', 'module {version:1.7};\ndef a: "a";\n')
        self.write('c/c.jq', '''module {whatever:null};
import "a" as foo;
import "d" as d {search:"./"};
import "d" as d2{search:"./"};
import "e" as e {search:"./../lib/jq"};
import "f" as f {search:"./../lib/jq"};
import "data" as $d;
def a: 0;
def c:
  if $d::d[0].this != "is a test" then error("data import is missing") end |
  foo::a + "c" + d::meh + e::bah;
''')
        self.write('c/d.jq', 'def meh: "meh";\n')
        self.write('lib/jq/e/e.jq', 'def bah: "bah";\n')
        self.write('lib/jq/f/f.jq', 'def f: "f";\n')
        self.write('data.json', '{"this":"is a test","that":"is too"}\n')
        self.write('shadow1.jq', 'def e: 1; def e: 2;\n')
        self.write('shadow2.jq', 'def e: 3;\n')
        self.write('test_bind_order.jq', 'import "test_bind_order0" as t;\nimport "test_bind_order1" as t;\n'
                   'import "test_bind_order2" as t;\n'
                   'def check: if [t::sym0,t::sym1,t::sym2] == [0,1,2] then true else false end;\n')
        self.write('test_bind_order0.jq', 'def sym0: 0; def sym1: 0; def sym2: 0;\n')
        self.write('test_bind_order1.jq', 'def sym1: 1; def sym2: 1;\n')
        self.write('test_bind_order2.jq', 'def sym2: 2;\n')
        self.write('syntaxerror/syntaxerror.jq', 'wat;\n')


class JqTestSuiteCases(ModuleCase):
    """The module cases from jq-1.7.1/tests/jq.test."""

    def setUp(self):
        super().setUp()
        self.jq_test_tree()

    def test_include_and_import(self):
        self.run_lib('include "c"; [a, c]', '[0,"acmehbah"]\n')
        self.run_lib('import "c" as foo; [foo::a, foo::c]', '[0,"acmehbah"]\n')

    def test_data_bindings(self):
        self.run_lib('import "data" as $e; import "data" as $d; '
                     '[$d[].this,$e[].that,$d::d[].this,$e::e[].that]|join(";")',
                     '"is a test;is too;is a test;is too"\n')
        self.run_lib('import "data" as $a; import "data" as $b; def f: {$a, $b}; f',
                     '{"a":[{"this":"is a test","that":"is too"}],"b":[{"this":"is a test","that":"is too"}]}\n')

    def test_later_bindings_shadow_earlier(self):
        self.run_lib('include "shadow1"; e', '2\n')
        self.run_lib('include "shadow1"; include "shadow2"; e', '3\n')
        self.run_lib('import "shadow1" as f; import "shadow2" as f; import "shadow1" as e; [e::e, f::e]', '[2,3]\n')
        self.run_lib('import "test_bind_order" as check; check::check', 'true\n')

    def test_modulemeta(self):
        self.check(['-c', '-L', str(self.lib), 'modulemeta'],
                   '{"whatever":null,"deps":[{"as":"foo","is_data":false,"relpath":"a"},'
                   '{"search":"./","as":"d","is_data":false,"relpath":"d"},'
                   '{"search":"./","as":"d2","is_data":false,"relpath":"d"},'
                   '{"search":"./../lib/jq","as":"e","is_data":false,"relpath":"e"},'
                   '{"search":"./../lib/jq","as":"f","is_data":false,"relpath":"f"},'
                   '{"as":"d","is_data":true,"relpath":"data"}],"defs":["a/0","c/0"]}\n',
                   stdin='"c"')
        self.check(['-c', '-L', str(self.lib), 'modulemeta | .deps | length'], '6\n', stdin='"c"')
        self.check(['-c', '-L', str(self.lib), 'modulemeta | .defs | length'], '2\n', stdin='"c"')

    def test_metadata_must_be_constant_objects(self):
        for program, message in [
                ('module (.+1); 0', 'Module metadata must be constant'),
                ('module []; 0', 'Module metadata must be an object'),
                ('include "a" (.+1); 0', 'Module metadata must be constant'),
                ('include "a" []; 0', 'Module metadata must be an object'),
                ('include "\\(a)"; 0', 'Import path must be constant')]:
            with self.subTest(program=program):
                done = self.run_lib(program, '', status=3,
                                    stderr=f'jq: error: {message} at <top-level>, line 1:')
                self.assertTrue(done.stderr.endswith('jq: 1 compile error\n'))

    def test_library_syntax_error(self):
        path = self.lib / 'syntaxerror/syntaxerror.jq'
        self.run_lib('import "syntaxerror" as e; .', '', status=3,
                     stderr="jq: error: syntax error, unexpected ';', expecting end of file "
                            f'(Unix shell quoting issues?) at {path}, line 1:')


class LexicalLinkingTests(ModuleCase):
    def test_qualified_calls_with_filter_and_value_arguments(self):
        self.write('util.jq', 'def twice(f): f | f;\ndef pair(f; $v): [f, $v];\n'
                   'def count: if . < 5 then . + 1 | count else . end;\n')
        self.run_lib('import "util" as u; def triple: . * 3; 2 | u::twice(triple)', '18\n')
        self.run_lib('import "util" as u; 10 as $x | 1 | u::pair(. + $x; . * 2, 7)', '[11,2]\n[11,7]\n')
        self.run_lib('import "util" as u; 0 | u::count', '5\n')

    def test_library_names_resolve_in_the_library(self):
        self.write('lex.jq', 'def helper: "lib";\ndef length: "lib length";\n'
                   'def go: [helper, length];\ndef call(f): [helper, f];\n')
        self.run_lib('def helper: "main"; import "lex" as l; [l::go, l::call(helper), length]',
                     '', status=3,
                     stderr='jq: error: syntax error, unexpected import (Unix shell quoting issues?) at <top-level>, line 1:')
        self.run_lib('import "lex" as l; def helper: "main"; [l::go, l::call(helper), ("ab" | length)]',
                     '[["lib","lib length"],["lib","main"],2]\n')

    def test_local_definitions_shadow_includes_and_arities_differ(self):
        self.write('inc.jq', 'def f: "included"; def f(x): [x]; def g: f;\n')
        self.run_lib('include "inc"; [f, f(1), g]', '["included",[1],"included"]\n')
        self.run_lib('include "inc"; def f: "local"; [f, f(1), g]', '["local",[1],"included"]\n')

    def test_nested_dependencies_stay_private(self):
        self.write('base.jq', 'def b: "base";\n')
        self.write('mid.jq', 'import "base" as base;\ninclude "base";\ndef m: base::b + b;\n')
        self.run_lib('import "mid" as mid; mid::m', '"basebase"\n')
        for hidden in ('mid::base::b', 'mid::b', 'base::b'):
            with self.subTest(hidden=hidden):
                self.run_lib(f'import "mid" as mid; {hidden}', '', status=3,
                             stderr=f'jq: error: {hidden}/0 is not defined at <top-level>, line 1:')

    def test_include_of_a_library_with_its_own_imports(self):
        self.write('base.jq', 'def b: 1;\n')
        self.write('top.jq', 'import "base" as x;\ndef t: x::b + 1;\n')
        self.run_lib('include "top"; t', '2\n')
        self.run_lib('include "top"; x::b', '', status=3,
                     stderr='jq: error: x::b/0 is not defined at <top-level>, line 1:')

    def test_data_imported_inside_a_library(self):
        self.write('cfg.json', '{"x": 1.50}\n{"x": 2}\n')
        self.write('settings.jq', 'import "cfg" as $cfg;\ndef first: $cfg::cfg[0].x;\ndef all: $cfg;\n')
        self.run_lib('import "settings" as s; [s::first, (s::all | length)]', '[1.50,2]\n')
        self.run_lib('import "settings" as s; $cfg', '', status=3,
                     stderr='jq: error: $cfg is not defined at <top-level>, line 1:')

    def test_data_stream_slurping(self):
        self.write('empty.json', '')
        self.write('multi.json', '1 "two"\n{"x":[3]} null 1.000\n')
        self.run_lib('import "empty" as $e; [$e, $e::e]', '[[],[]]\n')
        self.run_lib('import "multi" as $m; $m::m', '[1,"two",{"x":[3]},null,1.000]\n')

    def test_main_program_module_header_and_loc(self):
        self.write('where.jq', 'def loc: $__loc__;\n')
        self.run_lib('module {name: "main"}; import "where" as w; w::loc',
                     '{"file":"%s","line":1}\n' % (self.lib / 'where.jq'))

    def test_global_variables_are_visible_to_libraries(self):
        self.write('greet.jq', 'def greet: "\\($greeting), \\(.)";\n')
        self.check(['-c', '-L', str(self.lib), '--arg', 'greeting', 'hi', 'import "greet" as g; g::greet'],
                   '"hi, ada"\n', stdin='"ada"')


class SearchPathTests(ModuleCase):
    def test_smoke_fixture(self):
        self.check(['-nc', '-L', 'tests/fixtures/modules', 'import "smoke" as m; 1 | m::inc'], '2\n', cwd=ROOT)
        self.check(['-nc', '-Ltests/fixtures/modules', 'include "smoke"; 41 | inc'], '42\n', cwd=ROOT)
        self.check(['-c', '-L', 'tests/fixtures/modules', 'modulemeta'], '{"deps":[],"defs":["inc/0"]}\n',
                   stdin='"smoke"\n', cwd=ROOT)

    def test_ordered_repeated_directories(self):
        first, second = self.root / 'first', self.root / 'second'
        self.write('same.jq', 'def v: "first";', first)
        self.write('same.jq', 'def v: "second";', second)
        self.write('only.jq', 'def v: "only second";', second)
        self.check(['-nc', '-L', str(first), '-L', str(second), 'import "same" as s; import "only" as o; [s::v, o::v]'],
                   '["first","only second"]\n')
        self.check(['-nc', f'-L{second}', f'-L{first}', 'import "same" as s; s::v'], '"second"\n')
        # Relative directories are taken from the working directory.
        self.check(['-nc', '-L', 'second', '-L', 'first', 'import "same" as s; s::v'], '"second"\n')

    def test_l_replaces_default_paths_but_keeps_dot(self):
        self.write('.jq/home_mod.jq', 'def v: "home";', self.home)
        self.write('cwd_mod.jq', 'def v: "cwd";', self.root)
        self.check(['-nc', 'import "home_mod" as h; h::v'], '"home"\n')
        self.check(['-nc', '-L', str(self.lib), 'import "home_mod" as h; h::v'], '', status=3,
                   stderr='jq: error: module not found: home_mod')
        self.check(['-nc', '-L', str(self.lib), 'import "cwd_mod" as c; c::v'], '"cwd"\n')

    def test_home_jq_file_is_included(self):
        self.write('.jq', 'def hello: "from ~/.jq";\ndef length: "shadowed";\n', self.home)
        self.check(['-nc', '[hello, length]'], '["from ~/.jq","shadowed"]\n')
        self.write('mine.jq', 'def length: "mine";\n')
        self.check(['-nc', '-L', str(self.lib), 'include "mine"; length'], '"mine"\n')

    def test_filename_fallbacks(self):
        self.write('pick/jq/main.jq', 'def v: "jq/main";')
        self.write('pick/pick.jq', 'def v: "basename";')
        self.write('nested/deep/deep.jq', 'def v: "nested basename";')
        self.write('table/table.json', '{"k": "dir data"}')
        self.run_lib('import "pick" as p; p::v', '"jq/main"\n')
        self.write('pick.jq', 'def v: "flat";')
        self.run_lib('import "pick" as p; p::v', '"flat"\n')
        self.run_lib('import "nested/deep" as d; d::v', '"nested basename"\n')
        self.run_lib('import "table" as $t; $t[0].k', '"dir data"\n')

    def test_relative_dependencies_and_metadata_search(self):
        app = self.root / 'app'
        self.write('main.jq', 'import "helper" as h {search: "./"};\n'
                   'import "shared" as s {search: ["missing", "../vendor"]};\n'
                   'import "values" as $v {search: "data"};\ndef run: [h::v, s::v, $v[0]];\n', app)
        self.write('helper.jq', 'def v: "helper";', app)
        self.write('values.json', '"value"', app / 'data')
        self.write('shared.jq', 'def v: "shared";', self.root / 'vendor')
        self.write('helper.jq', 'def v: "wrong helper";')
        self.check(['-nc', '-L', str(app), '-L', str(self.lib), 'import "main" as m; m::run'],
                   '["helper","shared","value"]\n')
        # A search path in metadata replaces the default list for that import.
        self.write('lonely.jq', 'import "helper" as h {search: "./nowhere"};\ndef v: h::v;\n')
        self.run_lib('import "lonely" as l; l::v', '', status=3,
                     stderr='jq: error: module not found: helper')

    def test_home_expansion_in_metadata_search(self):
        self.write('mods/tilde.jq', 'def v: "tilde";', self.home)
        self.run_lib('import "tilde" as t {search: "~/mods"}; t::v', '"tilde"\n')

    def test_search_chain_expansions(self):
        with mock.patch.dict(os.environ, {'HOME': '/home/user'}):
            chain, error = modules.search_chain(
                ['.', './', 'rel', '/abs', '~/x', '~', '$ORIGIN/../lib/jq', 1], '/origin')
        self.assertIsNone(error)
        self.assertEqual(chain, ['.', '/origin/./', '/origin/rel', '/abs', '/home/user/x', '/origin/~',
                                 modules.ORIGIN + '/../lib/jq'])
        self.assertEqual(modules.ORIGIN, str((ROOT / 'jqclone').resolve()))
        self.assertEqual(modules.DEFAULT_PATHS, ('~/.jq', '$ORIGIN/../lib/jq', '$ORIGIN/../lib'))

    def test_l_requires_a_parameter(self):
        self.check(['-n', '.', '-L'], '', status=2,
                   stderr='-L takes a parameter: (e.g. -L /search/path or -L/search/path)')


class DiagnosticTests(ModuleCase):
    BAD_INPUT = '{not json'

    def fails(self, program, stderr, status=3):
        # Invalid input proves the error is reported before input is consumed.
        done = self.check(['-c', '-L', str(self.lib), program], '', status=status, stderr=stderr,
                          stdin=self.BAD_INPUT)
        if status == 3:
            self.assertTrue(done.stderr.endswith('jq: 1 compile error\n'), done.stderr)
        return done

    def test_missing_module_and_data(self):
        self.fails('import "nope" as n; .', 'jq: error: module not found: nope')
        self.fails('include "nope"; .', 'jq: error: module not found: nope')
        self.fails('import "nope" as $n; .', 'jq: error: module not found: nope')

    def test_invalid_module_names(self):
        self.fails('import "a/../b" as n; .',
                   'jq: error: Relative paths to modules may not traverse to parent directories (a/../b)')
        self.fails('import "a/b/b" as n; .',
                   'jq: error: module names must not have equal consecutive components: a/b/b')
        self.fails('import "a\\\\b" as n; .',
                   "jq: error: Modules must be named by relative paths using '/', not '\\' (a\\b)")

    def test_malformed_sources_and_data(self):
        path = self.write('broken.jq', 'def f: (1;\n')
        self.fails('import "broken" as b; .',
                   f"jq: error: syntax error, unexpected ';' (Unix shell quoting issues?) at {path}, line 1:")
        self.write('expr.jq', 'def f: 1;\nf\n')
        self.fails('import "expr" as e; .',
                   'jq: error: jq: error: library should only have function definitions, not a main expression')
        path = self.write('meta.jq', 'module 1;\ndef f: 1;\n')
        self.fails('import "meta" as m; .', f'jq: error: Module metadata must be an object at {path}, line 1:')
        path = self.write('bad.json', '1 2\n[3')
        self.fails('import "bad" as $b; .',
                   f'jq: error loading data file {path}: Unfinished JSON term at EOF at line 2, column 2')
        path = self.write('undefined.jq', 'def ok: 1;\ndef f: nope;\n')
        self.fails('import "undefined" as u; .', f'jq: error: nope/0 is not defined at {path}, line 2:')

    def test_unknown_qualified_functions(self):
        self.write('known.jq', 'def f: 1;\ndef g(x): x;\n')
        self.fails('import "known" as k; k::missing', 'jq: error: k::missing/0 is not defined at <top-level>, line 1:')
        self.fails('import "known" as k; k::f(1)', 'jq: error: k::f/1 is not defined at <top-level>, line 1:')
        self.fails('import "known" as k; if false then k::g else . end',
                   'jq: error: k::g/0 is not defined at <top-level>, line 1:')
        self.fails('import "known" as k; [.[] | k::g(unknown)]',
                   'jq: error: unknown/0 is not defined at <top-level>, line 1:')
        self.fails('nosuch::f', 'jq: error: nosuch::f/0 is not defined at <top-level>, line 1:')

    def test_dependency_cycles(self):
        self.write('one.jq', 'import "two" as two;\ndef one: 1;\n')
        self.write('two.jq', 'import "one" as one;\ndef two: 2;\n')
        self.write('self.jq', 'include "self";\ndef s: 1;\n')
        for program in ('import "one" as o; o::one', 'include "self"; s'):
            with self.subTest(program=program):
                done = self.fails(program, mock.ANY)
                self.assertTrue(done.stderr.startswith('jq: error: module dependency cycle: '), done.stderr)

    def test_modulemeta_errors(self):
        self.check(['-c', '-L', str(self.lib), 'modulemeta'], '', status=5,
                   stderr='jq: error (at <stdin>:1): modulemeta input module not a string', stdin='1')
        self.check(['-c', '-L', str(self.lib), 'modulemeta'], '', status=5,
                   stderr='jq: error (at <stdin>:1): module not found: absent', stdin='"absent"')
        self.check(['-c', '-L', str(self.lib), 'try modulemeta catch .'], '"module not found: absent"\n',
                   stdin='"absent"')


class MetadataTests(ModuleCase):
    def test_metadata_and_dependency_descriptions(self):
        self.write('described.jq', 'module {"name": "described", version: 1.0, tags: ["x", {a: null}], deps: "kept?"};\n'
                   'import "dep" as dep {search: "./", as: "ignored", extra: true};\n'
                   'include "inc" {optional: false};\n'
                   'import "values" as $values {search: ["a", "b"]};\n'
                   'def f: 1; def f(g): 2; def h($x): 3;\n')
        self.check(['-c', '-L', str(self.lib), 'modulemeta'],
                   '{"name":"described","version":1.0,"tags":["x",{"a":null}],"deps":['
                   '{"search":"./","as":"dep","extra":true,"is_data":false,"relpath":"dep"},'
                   '{"optional":false,"is_data":false,"relpath":"inc"},'
                   '{"search":["a","b"],"as":"values","is_data":true,"relpath":"values"}],'
                   '"defs":["f/0","f/1","h/1"]}\n', stdin='"described"')

    def test_modulemeta_without_header_uses_library_paths(self):
        self.write('plain.jq', '')
        self.write('cwd_only.jq', 'def x: 1;', self.root)
        self.check(['-c', '-L', str(self.lib), 'modulemeta'], '{"deps":[],"defs":[]}\n', stdin='"plain"')
        self.check(['-c', '-L', str(self.lib), 'modulemeta'], '', status=5,
                   stderr='jq: error (at <stdin>:1): module not found: cwd_only', stdin='"cwd_only"')


class ParserTests(unittest.TestCase):
    def test_ordinary_expressions_are_unchanged(self):
        self.assertEqual(parse('1 | .a'), parse('1 | .a'))
        self.assertEqual(parse('.').kind, 'identity')
        self.assertEqual(parse('def f: 1; f').kind, 'def')

    def test_headers(self):
        ast = parse('module {a: [1, "x"]};\nimport "lib/x" as x {search: "./"};\ninclude "y";\n'
                    'import "d" as $d;\nx::f')
        self.assertEqual(ast.kind, 'module')
        meta, imports, body = ast.args
        self.assertEqual(meta, {'a': [1, 'x']})
        self.assertEqual([(i.args, i.line) for i in imports], [
            (('lib/x', 'x', False, {'search': './'}), 2), (('y', None, False, None), 3),
            (('d', 'd', True, None), 4)])
        self.assertEqual((body.kind, body.args[0], body.line), ('call', 'x::f', 5))
        with self.assertRaises(jqclone.CompileError):
            parse('1 | import "a" as a; .')


class APITests(ModuleCase):
    def setUp(self):
        super().setUp()
        # The API uses jq's default search list: ".", ~/.jq, $ORIGIN/../lib/jq, ...
        patch = mock.patch.dict(os.environ, {'HOME': str(self.home)})
        patch.start()
        self.addCleanup(patch.stop)
        self.mods = self.home / '.jq'
        self.write('util.jq', 'def inc: . + 1;\ndef boom: error("boom");\n', self.mods)
        # Library bodies are checked eagerly, so $factor is needed by any run
        # that imports this module, even one that never calls scaled.
        self.write('scale.jq', 'def scaled: . * $factor;\n', self.mods)
        self.write('table.json', '{"a": 1} {"a": 2}', self.mods)

    def test_signatures_are_unchanged(self):
        self.assertEqual(str(inspect.signature(jqclone.compile)), '(source)')
        self.assertEqual(str(inspect.signature(jqclone.Program.run)), '(self, value=None, variables=None)')

    def test_imports_resolve_at_compile_time(self):
        with mock.patch.object(api, 'parse', wraps=api.parse) as parsed:
            program = jqclone.compile('import "util" as u; import "table" as $t; [.[] | u::inc], $t')
            self.assertEqual(program.run([1, 2]), [[2, 3], [{'a': 1}, {'a': 2}]])
            (self.mods / 'util.jq').write_text('def inc: . + 100;\n')
            self.assertEqual(program.run([5]), [[6], [{'a': 1}, {'a': 2}]])
        self.assertEqual(parsed.call_count, 1)

    def test_caller_variables_validate_per_run(self):
        program = jqclone.compile('import "scale" as s; 1')
        with self.assertRaises(jqclone.CompileError):
            program.run(2)
        self.assertEqual(program.run(2, {'factor': 0}), [1])
        program = jqclone.compile('import "scale" as s; s::scaled')
        with self.assertRaises(jqclone.CompileError) as caught:
            program.run(2)
        self.assertEqual(caught.exception.message, '$factor is not defined')
        self.assertEqual(program.run(2, {'factor': 3}), [6])
        self.assertEqual(program.run(2, {'$factor': 5}), [10])
        with self.assertRaises(jqclone.CompileError):
            program.run(2)

    def test_errors_are_raised(self):
        with self.assertRaises(jqclone.CompileError) as caught:
            jqclone.compile('import "absent" as a; .')
        self.assertEqual(caught.exception.message, 'module not found: absent')
        with self.assertRaises(jqclone.CompileError) as caught:
            jqclone.compile('import "util" as u; u::nope').run(1)
        self.assertEqual(caught.exception.message, 'u::nope/0 is not defined')
        program = jqclone.compile('include "util"; boom')
        for _ in range(2):
            with self.assertRaises(jqclone.JQError) as caught:
                program.run(1)
            self.assertEqual(caught.exception.value, 'boom')
        self.assertEqual(jqclone.compile('include "util"; try boom catch .').run(1), ['boom'])

    def test_fresh_runs_and_working_directory_search(self):
        self.write('local.jq', 'def here: "cwd";', self.root)
        cwd = os.getcwd()
        os.chdir(self.root)
        try:
            program = jqclone.compile('import "local" as l; [l::here, (reduce .[] as $x (0; . + $x))]')
        finally:
            os.chdir(cwd)
        self.assertEqual(program.run([1, 2]), [['cwd', 3]])
        self.assertEqual(program.run([4]), [['cwd', 4]])

    def test_modulemeta_from_api(self):
        self.assertEqual(jqclone.compile('modulemeta | .defs').run('util'), [['inc/0', 'boom/0']])


if __name__ == '__main__':
    unittest.main()
