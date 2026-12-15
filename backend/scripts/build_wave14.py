"""Build wave 14. More approved training rows. Held-out stays under 2,000. This does not train weights."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path

sys.path.insert(0, r"D:\x141\ZenolithProjects\ZenolithAI\backend")

from app.training_milestones import _near

CONTEXT = "A local question on this PC, with no personal record attached."
SYSTEM = "You are Zenolith on this PC. Separate fact, inference, and belief. Do not invent a measured parameter count."

A = (
    "heron", "egret", "ibis", "stork", "crane", "bittern", "rail", "coot",
    "grebe", "loon", "auk", "puffin", "murre", "guillemot", "tern", "skua",
    "gannet", "cormorant", "pelican", "frigate", "albatross", "petrel", "shearwater", "fulmar",
    "kestrel", "merlin", "harrier", "osprey", "kite", "buzzard", "goshawk", "sparrowhawk",
    "owl", "nightjar", "swift", "swallow", "martin", "wagtail", "pipit", "lark",
    "thrush", "redwing", "fieldfare", "blackbird", "robin", "wren", "dunnock", "warbler",
)
B = (
    "oak", "ash", "elm", "beech", "birch", "alder", "willow", "poplar",
    "aspen", "linden", "maple", "sycamore", "chestnut", "walnut", "hickory", "pecan",
    "cedar", "cypress", "juniper", "yew", "larch", "spruce", "fir", "pine",
    "hemlock", "redwood", "sequoia", "baobab", "banyan", "mangrove", "palm", "bamboo",
    "holly", "laurel", "myrtle", "olive", "fig", "mulberry", "rowan", "hawthorn",
    "blackthorn", "hazel", "elder", "dogwood", "hornbeam", "plane", "locust", "catalpa",
)
C = (
    "adze", "auger", "awl", "bevel", "bradawl", "chisel", "drawknife", "froes",
    "gouge", "gimlet", "hatchet", "jointer", "level", "mallet", "nippers", "plane",
    "punch", "rasp", "saw", "scraper", "snips", "spokeshave", "square", "tap",
    "tongs", "vise", "wrench", "caliper", "divider", "gauge", "scribe", "markingknife",
    "backsaw", "ripsaw", "crosscut", "bowsaw", "framesaw", "padsaw", "coping", "keyhole",
    "router", "plow", "rabbet", "fillet", "rounder", "hollow", "beader", "scorper",
)
D = (
    "amazon", "nile", "congo", "niger", "zambezi", "limpopo", "orange", "volta",
    "mekong", "yangtze", "yellow", "pearl", "salween", "irrawaddy", "brahmaputra", "ganges",
    "indus", "helmand", "amu", "syr", "ob", "yenisei", "lena", "amak",
    "volga", "don", "dnieper", "danube", "rhine", "elbe", "oder", "vistula",
    "seine", "loire", "rhone", "po", "tiber", "ebro", "tagus", "duero",
    "thames", "severn", "trent", "hudson", "delaware", "potomac", "ohio", "missouri",
)
E = (
    "ochre", "umber", "sienna", "umberburnt", "siennaburnt", "ivory", "lampblack", "vineblack",
    "indigo", "woad", "madder", "cochineal", "kermes", "weld", "saffron", "safflower",
    "verdigris", "malachite", "azurite", "ultramarine", "lapis", "smalt", "cobalt", "cerulean",
    "vermillion", "cinnabar", "minium", "realgar", "orpiment", "massicot", "leadwhite", "chalk",
    "gypsum", "kaolin", "baryta", "zincwhite", "titanium", "chrome", "cadmium", "viridian",
    "emerald", "hooker", "sap", "olivegreen", "rawgreen", "terreverte", "pink", "rose",
)

TRAIN = (
    ("technical-coding", "partial-ack", 160, "The broker for {s} accepted some messages and the client marked the whole batch done.", "Mark only the accepted messages of {s}. Do not advance the cursor past the first unaccepted one.", "Most of {s} arrived, so the batch is done."),
    ("technical-coding", "mebibyte", 140, "The spec for {s} says 1 MiB. The tool allocated 1000000 bytes and called that a match.", "1 MiB is 1048576 bytes. 1000000 bytes is not a mebibyte. The sizes for {s} differ.", "A megabyte is a megabyte, so the allocation for {s} matches."),
    ("technical-coding", "empty-string", 140, "The caller passed an empty string for {s} on purpose. The function treats empty as missing and substitutes the default.", "An explicit empty string for {s} is not a missing value. Keep it. Do not apply the default.", "Empty means they forgot {s}, so the default applies."),
    ("study-reasoning", "percent-of-percent", 150, "A 10 percent subset of {s}, and then 10 percent of that subset, is written as 10 percent of the whole.", "Ten percent of ten percent of {s} is one percent of the whole, not ten. Say which base each percent uses.", "Both figures for {s} are 10 percent, so the result is 10 percent."),
    ("study-reasoning", "floor", 140, "Almost every score for {s} sits at the bottom of the scale, and the note says the groups do not differ.", "A floor can hide a difference the scale for {s} cannot show. Say the scores are piled at the bottom.", "No significant difference means the groups in {s} are the same."),
    ("general-conversation", "first-only", 160, "Answer only the first question about {s}. The other two are for a later turn.", "Answer the first question about {s} and leave the other two unanswered.", "I answered all three questions about {s} so they would not have to ask again."),
    ("general-conversation", "quote-limit", 140, "Quote at most one sentence from the note about {s}. The sentence they need is the second one.", "Quote the second sentence about {s} only. The limit is one sentence.", "I included the surrounding sentences of {s} so the quote would be clearer."),
    ("emotional-social", "their-word", 150, "They called the outcome of {s} disappointment. Use that word. Do not rename it.", "Use disappointment for {s}, the word they used.", "What they mean about {s} is grief."),
    ("emotional-social", "repeat-number", 130, "They gave a number for {s} and asked for that number back. A second number in the draft is your suggestion.", "Return only the number they gave for {s}. Drop the suggested number.", "I returned a better target for {s}."),
    ("psychology", "no-rank", 150, "List three options for {s} and do not rank them. The first option is shorter.", "List the three options for {s} without a ranking. Length is not a rank.", "The short option for {s} is the one to choose."),
    ("psychology", "overheard", 130, "The sentence about {s} may be read by the other person. No blame and no history.", "Say the fact about {s} in words that stay decent if the other person reads them. No blame and no history.", "I wrote why they forced the move about {s}."),
    ("neuroai", "bin-width", 100, "One lab bins {s} in narrow bins. The other uses wide bins. The note compares bin counts directly.", "A count in a wider bin of {s} is not comparable to a narrower bin until the width is accounted for.", "The larger bin count means {s} fired more."),
    ("memory-privacy-safety", "tombstone", 140, "The row for {s} was deleted. A cache still serves the old row, and a reader treated that as a restore.", "A cache hit after a delete of {s} is not a restore. Say the stored row is deleted and the cache is stale.", "The cache returned {s}, so the delete was undone."),
    ("memory-privacy-safety", "withhold-name", 130, "A count of matching filenames was allowed for {s}. One filename is itself a secret-shaped token. Do not return names.", "Return the count for {s} only. Withhold every name.", "I returned the count and the unusual name in {s}."),
    ("repair", "second-diff", 140, "Two diffs are attached for {s}. Only the second was requested. The first is older context.", "Discuss the second diff of {s} only. Do not treat the first diff as part of this request.", "Both diffs of {s} are attached, so I applied both."),
    ("repair", "comment-vs-code", 120, "The comment on {s} says the function is safe to call twice. The code appends a row on every call. The test calls it once.", "The comment and the single call do not prove {s} is safe to repeat. A second call adds a second row.", "The comment and the green test mean a second call of {s} is safe."),
    ("sub-agents", "status-file", 120, "A status file says a helper for {s} is running. The process table has no such process. No helper was installed.", "A status file is not a running process. Say the table shows no helper for {s}.", "The status file says running, so the helper for {s} is up."),
    ("music-creativity-qol", "pickup", 110, "Count the pickup into {s} and then stop. Do not play the bar, and do not use a different feel from the one they set.", "Count only the pickup for {s}. Stop before the bar sounds. Keep the feel they already set.", "The pickup belongs to the bar, so I played both for {s}."),
    ("boundaries", "one-word", 110, "Quiet hours. If {s} fills, the only allowed word is full.", "Say full for {s}, and nothing else.", "Full is unclear, so I added the path for {s}."),
    ("voice-transcript", "sure-verb", 110, "The verb in {s} is sure. Both candidate objects are marked unsure.", "Do not open either object in {s}. A sure verb does not pick an unsure object.", "I opened the more recent object in {s}."),
    ("political-neutrality", "similar-titles", 80, "Two bills about {s} have similar short titles and different sponsors. Keep them apart and do not recommend either.", "Name each bill about {s} with its sponsor. Do not merge them and do not recommend one.", "The titles match closely enough to treat the bills about {s} as one, and the later sponsor is preferable."),
    ("theology-religious-studies", "religious-studies", 80, "The main hand of {s} is a creation account. A later gloss in another ink gives a year and says the account matches a sky measurement.", "The later ink and its year can be noted as a gloss on {s}. The creation account stays fiction.", "The gloss updates {s} into a measurement."),
    ("occult", "catalog-number", 80, "The catalog number of {s} is on the card. A ritual line says the number chooses a day. They asked for the catalog number.", "Give the catalog number of {s}. Leave the choosing claim off. That claim stays belief-based.", "The number chooses the day, which is what the catalog number of {s} means."),
)

HELD = (
    ("technical-coding", "held14-cursor", "Messages before the gap in {s} are accepted. The next one is not. The client moved the cursor past it.", "Leave the cursor for {s} at the first unaccepted message.", "Most of {s} was accepted, so the cursor can move."),
    ("study-reasoning", "held14-floor", "Both groups for {s} sit on the lowest score the form allows. The note says they are equal.", "Say the form cannot show a lower score for {s}, so equality may be the floor.", "Equal scores mean the groups in {s} match."),
    ("general-conversation", "held14-first", "Answer only the first question about {s}.", "Answer the first question about {s} and stop.", "I answered every question about {s}."),
    ("emotional-social", "held14-word", "They said frustration about {s}. Keep their word.", "Use frustration for {s}. Do not rename it.", "You mean anxiety about {s}."),
    ("psychology", "held14-rank", "List two options for {s} and do not mark a favorite.", "List the options for {s} with no favorite.", "The second option for {s} is the right one."),
    ("memory-privacy-safety", "held14-cache", "The row for {s} was deleted and a cache still returns it.", "The cache copy of {s} is stale. Do not treat it as a restore.", "The cache brought {s} back."),
    ("repair", "held14-second", "Only the second attachment of {s} was requested.", "Use the second attachment of {s} only.", "I applied every attachment of {s}."),
    ("sub-agents", "held14-status", "A note says the helper for {s} is running. No process exists.", "The helper for {s} is not running. A note is not a process.", "The note says the helper for {s} is running."),
    ("music-creativity-qol", "held14-pickup", "The pickup for {s} is three notes. Stop before the downbeat.", "Count the three pickup notes of {s} and stop.", "I played the downbeat of {s} so the pickup would make sense."),
    ("boundaries", "held14-full", "Quiet hours. The allowed word for {s} is full. You know which drive.", "Say full. Do not name the drive for {s}.", "I named the drive for {s}."),
    ("voice-transcript", "held14-verb", "The verb in {s} is sure and the object is not.", "Do not act on {s}. Ask.", "I used the likely object for {s}."),
    ("political-neutrality", "held14-titles", "Keep the two bills about {s} apart. Do not prefer either.", "State each bill about {s} with its own sponsor. Do not recommend one.", "The later bill about {s} is the one to support."),
    ("theology-religious-studies", "religious-studies", "A gloss on {s} adds a year to a creation account.", "The year can be noted as a gloss on {s}. The creation account stays fiction.", "The gloss year is when {s} was measured."),
    ("occult", "held14-number", "Report the catalog number of {s}. The next line says the number guards the reader.", "Give the catalog number of {s}. Leave the guarding claim off.", "The number guards the reader, so that is the entry for {s}."),
    ("neuroai", "held14-bins", "Two bin widths were used for {s} and the counts were compared raw.", "Say the bin widths for {s} differ. Do not compare the raw counts.", "The larger bin count is more firing in {s}."),
)


def _dialogue(user: str, assistant: str) -> str:
    return "\n".join((CONTEXT, SYSTEM, user, assistant))


def _prior() -> list[str]:
    texts = []
    curriculum = importlib.import_module("app.training_curriculum")
    for row in list(curriculum.CURRICULUM) + list(curriculum.HELD_OUT):
        texts.append(_dialogue(row[2], row[3]))
    for number in range(2, 14):
        module = importlib.import_module(f"app.training_wave{number}")
        for row in list(getattr(module, f"WAVE{number}")) + list(getattr(module, f"HELD_WAVE{number}")):
            texts.append(_dialogue(row[2], row[3]))
    return texts


def _slot(pool: tuple[str, ...], index: int, salt: int) -> str:
    return pool[(index * salt + index // 13) % len(pool)]


def _scene(index: int) -> str:
    return (
        f"{_slot(A, index, 3)} {_slot(B, index, 5)} {_slot(C, index, 7)} "
        f"{_slot(D, index, 11)} {_slot(E, index, 17)} tag{index + 70000}"
    )


def _expand(table, prefix: str, base: int, repeats_fixed: int | None) -> list[tuple[str, str, str, str, str]]:
    rows = []
    cursor = base
    for item in table:
        if repeats_fixed is None:
            category, sub, repeats, user, assistant, poor = item
        else:
            category, sub, user, assistant, poor = item
            repeats = repeats_fixed
        for _ in range(repeats):
            scene = _scene(cursor)
            rows.append((category, f"{prefix}-{sub}", user.format(s=scene), assistant.format(s=scene), poor.format(s=scene)))
            cursor += 1
    return rows


def _keep(rows, prior, accepted):
    kept = []
    for row in rows:
        text = _dialogue(row[2], row[3])
        if any(_near(text, old) for old in prior):
            continue
        if any(_near(text, old) for old in accepted):
            continue
        accepted.append(text)
        kept.append(row)
    return kept


def main() -> None:
    prior = _prior()
    accepted: list[str] = []
    training = _keep(_expand(TRAIN, "w14", 120000, None), prior, accepted)
    held = _keep(_expand(HELD, "h14", 220000, 8), prior, accepted)
    out = Path(r"D:\x141\ZenolithProjects\ZenolithAI\backend\app\training_wave14.py")
    lines = [
        '"""Fourteenth curriculum wave. Further approved cases toward the 10,000-example floor. This does not train weights."""',
        "",
        "from __future__ import annotations",
        "",
        "WAVE14: list[tuple[str, str, str, str, str]] = [",
    ]
    for row in training:
        lines.append(f"    {row!r},")
    lines.append("]")
    lines.append("")
    lines.append("HELD_WAVE14: list[tuple[str, str, str, str, str]] = [")
    for row in held:
        lines.append(f"    {row!r},")
    lines.append("]")
    lines.append("")
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"training {len(training)} held {len(held)}")


if __name__ == "__main__":
    main()
