"""Tests for the wording that a correction of errors gives an article of Spain's gazette."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "mirror"))

import boe_item
import correction
import importer_fixtures
from importer_fixtures import ITEM, RECORDS

TEXT = (
    "Artículo uno.\n\nUno. El juez y el juez.\n\na) Un plazo de dos días.\n\nb) Un plazo.\n\n"
    "Dos. Son vocales:\n\nPrimero.—El juez.\n\nSegundo.—El fiscal.\n"
)


def corrects(*paragraphs: str, day: str = "19770420", norm: str = RECORDS[0]) -> bytes:
    """Return a made-up item of a correction of errors, with an opening paragraph."""
    body = "".join(f"<p>{words}</p>" for words in ("Advertidos errores:", *paragraphs))
    return (
        f"<documento><metadatos><identificador>{norm}</identificador>"
        f"<fecha_publicacion>{day}</fecha_publicacion></metadatos>"
        f"<texto>{body}</texto></documento>"
    ).encode()


def changed(*paragraphs: str) -> tuple[str | None, tuple[str, ...]]:
    """Put the changes of a made-up correction of article 1 into TEXT."""
    _, _, found = correction.read(corrects(*paragraphs))
    return correction.apply(TEXT, found["articulo-1"])


class Reading(unittest.TestCase):
    def test_a_change_is_found_in_the_place_the_correction_names(self) -> None:
        for place, old, new, expected in (
            ("Uno. a) primera línea", "Un plazo", "El plazo", "a) El plazo de dos días."),
            ("Uno. b)", "Un plazo", "El plazo", "b) El plazo."),
            ("Dos. Primero. Segunda y tercera líneas", "El juez", "La jueza", "o.—La jueza."),
            ("Dos. Tercer párrafo", "fiscal", "notario", "Segundo.—El notario."),
        ):
            with self.subTest(place=place):
                words = f"En el artículo uno.-{place}, donde dice: «... {old}...»; debe decir: "
                text, problems = changed(f"{words}«...{new}...».")
                self.assertEqual(problems, ())
                self.assertIn(expected, text or "")
                self.assertEqual((text or "").replace(new, old, 1), TEXT)

    def test_a_place_that_names_only_a_line_is_in_the_place_before_it(self) -> None:
        text, problems = changed(
            "En el artículo uno.-Uno. a) Primera línea, donde dice: «Un»; debe decir: «El».",
            "Segunda línea, donde dice: «dos»; debe decir: «tres».",
        )
        self.assertEqual(problems, ())
        self.assertIn("a) El plazo de tres días.", text or "")

    def test_words_that_do_not_settle_the_text_give_no_wording(self) -> None:
        start = "En el artículo uno.-"
        for words, why in (
            ("Uno. Donde dice: «el juez»; debe decir: «la jueza».", "not «donde dice"),
            ("Uno. línea, donde dice: «juez»; debe decir: «fiscal».", "names is not found"),
            ("Uno, donde dice: «juez»; debe decir: «fiscal».", "found 2 times"),
            ("Uno, donde dice: «notario»; debe decir: «fiscal».", "found 0 times"),
            ("Uno, donde dice: «fiscal»; debe decir: «juez».", "found 0 times"),
            ("Dos, donde dice: «El fiscal.»; debe decir: «El juez».", "full stop"),
            ("Tres, donde dice: «juez»; debe decir: «fiscal».", "names is not found"),
            ("Uno. c) donde dice: «juez»; debe decir: «fiscal».", "names is not found"),
            ("Uno. Se suprime «el juez».", "not «donde dice"),
        ):
            with self.subTest(words=words):
                text, problems = changed(start + words)
                self.assertIsNone(text)
                self.assertEqual(len(problems), 1)
                self.assertIn(why, problems[0])

    def test_two_changes_of_the_same_words_give_no_wording(self) -> None:
        text, problems = changed(
            "En el artículo uno.-Uno. b) donde dice: «Un plazo»; debe decir: «El plazo».",
            "En el artículo uno.-Uno. b) donde dice: «plazo»; debe decir: «día».",
        )
        self.assertIsNone(text)
        self.assertEqual(problems, ("two changes of the correction reach the same words",))

    def test_a_correction_that_cannot_be_read_is_refused(self) -> None:
        good = "En el artículo uno.-Uno, donde dice: «a»; debe decir: «b»."
        with self.assertRaisesRegex(boe_item.CutError, "no day of publication"):
            correction.read(corrects(good, day=""))
        with self.assertRaisesRegex(boe_item.CutError, "no article can be read"):
            correction.read(corrects("En el artículo tal.-Uno, donde dice: «a»."))
        item = importer_fixtures.item(ITEM)
        with self.assertRaisesRegex(boe_item.CutError, "lists no correction"):
            correction.correct(item, corrects(good, norm="BOE-A-1977-1"), "2026-12-11")
        with self.assertRaisesRegex(boe_item.CutError, "gives no wording"):
            other = good.replace("uno", "noventa y nueve", 1)
            correction.correct(item, corrects(other), "2026-12-11")


class DecreeLaw(unittest.TestCase):
    """The correction of the Real Decreto-ley 20/1977, from the two raw copies."""

    def setUp(self) -> None:
        items = {norm: importer_fixtures.item(norm) for norm in RECORDS}
        self.reading = correction.correct(
            importer_fixtures.item(ITEM), items[RECORDS[0]], "2026-12-11", items
        )
        self.articles = {
            int(each.provision.rsplit("-", 1)[1]): each for each in self.reading.articles
        }

    def test_seven_of_the_ten_articles_are_settled(self) -> None:
        self.assertEqual((self.reading.norm, self.reading.day), (RECORDS[0], "1977-04-20"))
        self.assertEqual(list(self.articles), [4, 7, 8, 18, 20, 27, 39, 41, 57, 66])
        settled = [number for number, each in self.articles.items() if each.text is not None]
        self.assertEqual(settled, [4, 7, 20, 27, 39, 41, 57])

    def test_nothing_but_the_corrected_words_changes(self) -> None:
        for number, expected in {
            4: ["e) Los miembros de las carreras Judicial y Fiscal que se hallen"],
            7: ["del contencioso electoral designe la de Gobierno del Tribunal Supremo."],
            20: ["establecido en el apartado séptimo de este artículo, los Diputados"],
            27: ["correspondientes Jueces municipales, comarcales y de paz los datos de"],
            39: [
                "publicarán, antes del día quinto anterior a aquél en que tenga lugar",
                "hasta cuarenta y ocho horas antes del día de proclamación. Las Juntas",
            ],
            41: ["asumidas por las Juntas Electorales Provinciales, manteniéndose"],
            57: ["sesenta y seis, apartados uno, tres y cuatro, de la Ley de"],
        }.items():
            with self.subTest(article=number):
                article = self.articles[number]
                text = article.text or ""
                for words in expected:
                    self.assertEqual(text.count(words), 1)
                for change in article.changes:
                    self.assertEqual(text.count(change.new or ""), 1)
                    text = text.replace(change.new or "", change.old or "")
                self.assertEqual(text, article.first)

    def test_the_other_three_say_why_their_words_do_not_settle_the_text(self) -> None:
        for number, whys in {
            8: ["se suprime desde"],
            18: ["«Municipios habrán de» is found 0 times", "Después del primer punto"],
            66: ["pertenezca aquella. El Juez Municipal o Comarcal procederá» is found 0", "stop"],
        }.items():
            with self.subTest(article=number):
                problems = self.articles[number].problems
                self.assertEqual(len(problems), len(whys))
                for why, problem in zip(whys, problems, strict=True):
                    self.assertIn(why, problem)

    def test_each_article_s_first_later_change_ends_its_wording(self) -> None:
        days = {
            number: self.reading.ends[each.provision].version
            for number, each in self.articles.items()
        }
        self.assertEqual(days.pop(66), "1979-01-05")
        self.assertEqual(set(days.values()), {"1985-06-21"})


if __name__ == "__main__":
    unittest.main()
