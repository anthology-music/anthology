# Review and conflicts

Anthology decides on its own only when it is certain. Everything else waits for an editor or admin in the **Review list** or among the **Conflicts**. Only the decision changes the library.

## Review list

<Screenshot name="review" alt="The review list with an open entry" />

The review list collects uncertain results:

| Kind | Question | Answers |
|---|---|---|
| Same recording? | are two recordings the same? | merge, or keep separate |
| MusicBrainz suggestion | does a MusicBrainz recording match? | assign the ID, or reject |
| Different title | does an imported file belong to a recording despite its title? | same recording, or own recording |
| Inconclusive quality comparison | should a new file replace the original? | use as original, or keep the original |
| Quality finding | is a file genuine or upscaled? (with a spectrogram) | genuine, or upscaled |
| Publisher edition | is this product in a publisher's catalogue this work? | accept, or reject |

Each entry shows the evidence: titles, durations, formats, fingerprints. **Defer** puts an entry aside. Filter the list by status, kind, origin and confidence, and decide many entries at once with **Accept all** or **Reject all**. Rejected suggestions do not come back.

### Publisher editions

<Screenshot name="review-edition" alt="A suggestion from a publisher with what accepting changes" />

The entry of a publisher shows what **Accept** changes, next to what the work has now: the edition, empty fields, missing persons and the original named on the page. It says whether each person and the original exist already or would be created, and why a new person is created when several have the same name. Below are the texts read from the page or the row of a catalogue file, and the link to the page if there is one. Accepting takes everything or nothing; correct single values on the work page afterwards.

An entry tagged **Read by a language model** comes from a publisher whose pages a [language model](/administration/publishers#websites-read-by-a-language-model) reads. Compare each value with the passage shown with it, because the model can mix fields up. Filter by the origin **Language model** to see these entries.

**Reject** holds for this product and this work: it does not come back, and other products are still suggested. If the product was confirmed by its ISWC or ISMN and is an edition already, rejecting keeps the edition and only leaves out the additions.

**All of** followed by the publisher's name shows only that publisher's suggestions, so that you can decide them together.

## Conflicts

<Screenshot name="conflicts" alt="The conflict list" />

A conflict arises when an automatic source – for example a MusicBrainz update – proposes a new value for a field that a person or an import set. Group the conflicts by album, artist, field or source, and **Accept** the proposal or **Keep** the current value, one at a time or for a whole group.
