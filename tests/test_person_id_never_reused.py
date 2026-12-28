"""A person id is a uri, so it is never handed to a second person (#114).

`hm://hmtree/person/<id>` (hmkit contract spec §11) names one person for good.
With a plain INTEGER PRIMARY KEY, SQLite gives the next row max(id)+1, so
deleting the newest person and adding another reused the id and the uri named
two people over time. The test is the live symptom. The rebuild that gave
existing databases AUTOINCREMENT was a one-time migration, verified when it
ran and kept without a test (hmtree#164).
"""
from conftest import add_person, new_tree


def test_a_deleted_newest_persons_id_is_never_reused(editor):
    tid = new_tree(editor)
    newest = add_person(editor, "Арам", tree_id=tid)
    r = editor.delete(f"/api/person/{newest}")
    assert r.status_code == 200, r.text
    again = add_person(editor, "Седа", tree_id=tid)
    assert again != newest
    assert again > newest
