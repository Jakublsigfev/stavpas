"""Spouštění vygenerovaných programů s testy."""

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from stavpas_core import portable, verify  # noqa: E402

portable.setup()


def test_parse_tests_variants():
    text = 'kód\n```json\n[{"vstup": ["5", "3"], "vystup": "8"}, {"vstup": "2", "vystup": 4}]\n```'
    assert verify.parse_tests(text) == [{"vstup": ["5", "3"], "vystup": "8"}, {"vstup": ["2"], "vystup": "4"}]
    assert verify.parse_tests("```json\nnení json\n```") == []
    assert "json" not in verify.strip_tests(text)


def test_output_matching():
    assert verify.output_matches("8", "Zadej a: Zadej b: Součet je 8")
    assert verify.output_matches("3.33", "Průměr: 3.3333333")
    assert verify.output_matches("1 2 3", "1\n2\n3\n")
    assert not verify.output_matches("3 2 1", "1\n2\n3\n")
    assert verify.output_matches("Rovnají se", "Čísla se ROVNAJÍ SE")
    assert not verify.output_matches("9", "Výsledek: 8")


def test_run_tests_ok_wrong_error_timeout():
    code = "a = int(input('a: '))\nif a < 0:\n    while True: pass\nprint(10 // a)\n"
    tests = [{"vstup": ["5"], "vystup": "2"}, {"vstup": ["2"], "vystup": "6"},
             {"vstup": ["0"], "vystup": "0"}, {"vstup": ["-1"], "vystup": "0"}, {"vstup": [], "vystup": "1"}]
    res = verify.run_tests(code, tests, timeout=2)
    assert [r["stav"] for r in res] == ["ok", "spatne", "chyba", "cas", "chyba"]
    assert "ZeroDivisionError" in res[2]["chyba"]
    assert "další vstup" in res[4]["chyba"]
    report = verify.failure_report(res)
    assert "očekáváno „6“" in report and "neskončil" in report
    assert not [f for f in os.listdir(portable.DIRS["tmp"]) if f.startswith("test_")]
