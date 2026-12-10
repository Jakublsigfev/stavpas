"""Převod vývojového diagramu na Python: vygenerovaný kód se spustí a ověří výstup."""

import builtins
import contextlib
import io
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from stavpas_core import codegen  # noqa: E402


def D(nodes, edges, input_type="int"):
    """nodes: {id: (typ, text)}, edges: [(src, dst[, label])]."""
    return {"nodes": [{"id": i, "type": t, "text": x} for i, (t, x) in nodes.items()],
            "edges": [{"src": e[0], "dst": e[1], "label": e[2] if len(e) > 2 else ""} for e in edges],
            "input_type": input_type}


def run(code, inputs):
    feed = iter(inputs)
    out = io.StringIO()
    old = builtins.input
    builtins.input = lambda prompt="": next(feed)
    try:
        with contextlib.redirect_stdout(out):
            try:
                exec(compile(code, "<diagram>", "exec"), {"__name__": "__main__"})
            except SystemExit:
                pass
    finally:
        builtins.input = old
    return out.getvalue().split()


def gen(d):
    code, problems = codegen.generate(d)
    assert problems == [], code
    return code


def test_linear():
    d = D({1: ("start", ""), 2: ("input", "Načti a, b"), 3: ("process", "s ← a + b"),
           4: ("output", "Vypiš s"), 5: ("end", "")}, [(1, 2), (2, 3), (3, 4), (4, 5)])
    assert run(gen(d), ["2", "3"]) == ["5"]


def test_if_else_max():
    d = D({1: ("start", ""), 2: ("input", "a, b"), 3: ("decision", "a > b?"),
           4: ("output", "a"), 5: ("output", "b"), 6: ("end", "")},
          [(1, 2), (2, 3), (3, 4, "ano"), (3, 5, "ne"), (4, 6), (5, 6)])
    code = gen(d)
    assert "else:" in code
    assert run(code, ["7", "3"]) == ["7"] and run(code, ["1", "9"]) == ["9"]


def test_elif_chain_and_labels_swapped():
    d = D({1: ("start", ""), 2: ("input", "x"), 3: ("decision", "x < 0"), 4: ("output", '"záporné"'),
           5: ("decision", "x = 0"), 6: ("output", '"nula"'), 7: ("output", '"kladné"'), 8: ("end", "")},
          [(1, 2), (2, 3), (3, 5, "ne"), (3, 4, "ano"), (5, 6, "ano"), (5, 7, "ne"),
           (4, 8), (6, 8), (7, 8)])
    code = gen(d)
    assert "elif x == 0:" in code
    assert run(code, ["-4"]) == ["záporné"] and run(code, ["0"]) == ["nula"] and run(code, ["5"]) == ["kladné"]


def test_if_without_else_and_negation():
    # ano-větev je prázdná -> if not
    d = D({1: ("start", ""), 2: ("input", "x"), 3: ("decision", "x ≥ 0"), 4: ("process", "x = -x"),
           5: ("output", "x"), 6: ("end", "")},
          [(1, 2), (2, 3), (3, 5, "ano"), (3, 4, "ne"), (4, 5), (5, 6)])
    code = gen(d)
    assert "if x < 0:" in code
    assert run(code, ["-3"]) == ["3"] and run(code, ["4"]) == ["4"]


def test_while_loop_count():
    d = D({1: ("start", ""), 2: ("input", "n"), 3: ("process", "i = 1"), 4: ("decision", "i <= n"),
           5: ("output", "i"), 6: ("process", "i = i + 1"), 7: ("end", "")},
          [(1, 2), (2, 3), (3, 4), (4, 5, "ano"), (5, 6), (6, 4), (4, 7, "ne")])
    code = gen(d)
    assert "while i <= n:" in code
    assert run(code, ["3"]) == ["1", "2", "3"]


def test_while_with_exit_on_yes():
    # dokud NEPLATÍ podmínka, opakuj  ->  while not
    d = D({1: ("start", ""), 2: ("process", "i = 10"), 3: ("decision", "i < 3"), 4: ("process", "i = i - 3"),
           5: ("output", "i"), 6: ("end", "")},
          [(1, 2), (2, 3), (3, 5, "ano"), (3, 4, "ne"), (4, 3), (5, 6)])
    code = gen(d)
    assert "while i >= 3:" in code
    assert run(code, []) == ["1"]


def test_repeat_until_input_validation():
    d = D({1: ("start", ""), 2: ("input", "x"), 3: ("decision", "x < 0"), 4: ("output", "x"), 5: ("end", "")},
          [(1, 2), (2, 3), (3, 2, "ano"), (3, 4, "ne"), (4, 5)])
    code = gen(d)
    assert "while True:" in code and "break" in code
    assert run(code, ["-1", "-5", "8"]) == ["8"]


def test_nested_loops_and_if_inside():
    # součet sudých čísel v každém řádku tabulky
    d = D({1: ("start", ""), 2: ("input", "n"), 3: ("process", "r = 1"), 4: ("decision", "r <= n"),
           5: ("process", "s = 0\nk = 1"), 6: ("decision", "k <= r"), 7: ("decision", "k mod 2 = 0"),
           8: ("process", "s = s + k"), 9: ("process", "k++"), 10: ("output", "s"),
           11: ("process", "r = r + 1"), 12: ("end", "")},
          [(1, 2), (2, 3), (3, 4), (4, 5, "ano"), (4, 12, "ne"), (5, 6), (6, 7, "ano"), (6, 10, "ne"),
           (7, 8, "ano"), (7, 9, "ne"), (8, 9), (9, 6), (10, 11), (11, 4)])
    code = gen(d)
    assert run(code, ["4"]) == ["0", "2", "2", "6"]


def test_digit_sum_float_and_text_inputs():
    d = D({1: ("start", ""), 2: ("input", "n"), 3: ("process", "s := 0"), 4: ("decision", "n > 0"),
           5: ("process", "s = s + n mod 10; n = n div 10"), 6: ("output", '"Součet:", s'), 7: ("end", "")},
          [(1, 2), (2, 3), (3, 4), (4, 5, "ano"), (5, 4), (4, 6, "ne"), (6, 7)])
    assert run(gen(d), ["1234"]) == ["Součet:", "10"]
    d2 = D({1: ("start", ""), 2: ("input", "r"), 3: ("process", "o = 2 * 3.14 * r"), 4: ("output", "o"),
            5: ("end", "")}, [(1, 2), (2, 3), (3, 4), (4, 5)], input_type="float")
    assert run(gen(d2), ["0.5"]) == ["3.14"]


def test_program_end_inside_loop():
    d = D({1: ("start", ""), 2: ("input", "x"), 3: ("decision", "x == 0"), 4: ("output", '"konec"'),
           5: ("output", "x * 2"), 6: ("end", "")},
          [(1, 2), (2, 3), (3, 4, "ano"), (3, 5, "ne"), (5, 2), (4, 6)])
    code = gen(d)
    assert run(code, ["3", "5", "0"]) == ["6", "10", "konec"]


def test_free_text_is_reported_for_ai():
    d = D({1: ("start", ""), 2: ("input", "Načti poloměr kruhu"), 3: ("process", "spočítej obsah kruhu"),
           4: ("output", "obsah"), 5: ("end", "")}, [(1, 2), (2, 3), (3, 4), (4, 5)])
    code, problems = codegen.generate(d)
    assert set(problems) == {2, 3}
    assert "# TODO" in code
    compile(code, "<x>", "exec")  # i s TODO je to platný Python


def test_errors_are_explained():
    with pytest.raises(codegen.DiagramError, match="Začátek"):
        codegen.generate(D({1: ("end", "")}, []))
    with pytest.raises(codegen.DiagramError, match="dvě šipky"):
        codegen.generate(D({1: ("start", ""), 2: ("decision", "a > 1"), 3: ("end", "")},
                           [(1, 2), (2, 3)]))


def test_describe_for_ai():
    d = D({1: ("start", ""), 2: ("decision", "a > b"), 3: ("end", "")}, [(1, 2), (2, 3, "ano"), (2, 3, "ne")])
    text = codegen.describe(d)
    assert "Rozhodnutí: a > b" in text and "ANO -> [3]" in text
