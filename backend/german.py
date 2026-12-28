"""The labels a phone shows, in German (hmtree#186): by their English word, so a new one is one line."""

DE = {
    "Add a child": "Kind hinzufügen",
    "Add a parent": "Elternteil hinzufügen",
    "Add a person": "Person hinzufügen",
    "Add a spouse": "Partner hinzufügen",
    "Add photos or media": "Fotos oder Medien hinzufügen",
    "Address (in words)": "Adresse (in Worten)",
    "Archive": "Archivieren",
    "Archived": "Archiviert",
    "Attach an existing child": "Vorhandenes Kind verknüpfen",
    "Attach an existing parent": "Vorhandenen Elternteil verknüpfen",
    "Attach an existing spouse": "Vorhandenen Partner verknüpfen",
    "Birth (as written)": "Geburt (wie notiert)",
    "Born": "Geboren",
    "Children": "Kinder",
    "Country": "Land",
    "Create a tree": "Stammbaum anlegen",
    "Date (as written)": "Datum (wie notiert)",
    "Death (as written)": "Tod (wie notiert)",
    "Delete this person": "Diese Person löschen",
    "Died": "Gestorben",
    "Divorced": "Geschieden",
    "Edit": "Bearbeiten",
    "Families": "Familien",
    "Family": "Familie",
    "GEDCOM 5.5.1": "GEDCOM 5.5.1",
    "GEDCOM 7": "GEDCOM 7",
    "Given name": "Vorname",
    "Kind": "Art",
    "Life": "Lebensdaten",
    "Media": "Medien",
    "Name": "Name",
    "Note": "Notiz",
    "Open to linking": "Offen für Verknüpfungen",
    "Parents": "Eltern",
    "Partners": "Partner",
    "People": "Personen",
    "Photo": "Foto",
    "Place": "Ort",
    "Places": "Orte",
    "Remove a relation": "Verbindung entfernen",
    "Rename": "Umbenennen",
    "Set the place": "Ort festlegen",
    "Sex": "Geschlecht",
    "Social links": "Soziale Netzwerke",
    "Surname": "Nachname",
    "Trees": "Stammbäume",
    "Unarchive": "Aus dem Archiv holen",
    "Year": "Jahr",
    "Your role": "Deine Rolle",
}


def german(node):
    """Every label also in German (hmtree#186). A label the table does not know stays as it is, and
    tests/test_german.py names it."""
    if isinstance(node, dict):
        out = {k: german(v) for k, v in node.items()}
        if isinstance(node.get("en"), str) and "de" not in node and node["en"] in DE:
            out["de"] = DE[node["en"]]
        return out
    if isinstance(node, (list, tuple)):
        return [german(v) for v in node]
    return node
