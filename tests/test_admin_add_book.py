"""Verify a manager can add a book and find it immediately in Browse."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

from core import config, models
from core.store import Store

APP = Path(__file__).resolve().parents[1] / "app.py"
BROWSE = "pages/1_Browse.py"


def test_manager_adds_book_to_catalogue(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(config, "DEV_MODE", False)
    store = Store()
    store.create_user("su1", "Manager", role=models.SU)
    store.save_book(
        {"title": "Alpha", "author": "Other Author", "category": "Fiction", "price": 10}
    )

    manager = AppTest.from_file(str(APP), default_timeout=30)
    manager.session_state["user_id"] = "su1"
    manager.switch_page(BROWSE).run()
    manager.selectbox(key="browse_category").select("Fiction").run()
    manager.switch_page("pages/10_Admin_Add_Book.py").run()
    manager.text_input[0].set_value("Zebra")
    manager.text_input[1].set_value("New Author")
    manager.selectbox[0].select("Other")
    manager.text_input[2].set_value("Nature")
    next(
        button for button in manager.button if button.label == "Add Book"
    ).click().run()

    assert not manager.exception
    assert manager.title[0].value == "Browse Books"
    assert manager.success[0].value == "'Zebra' was successfully added!"
    assert manager.selectbox(key="browse_category").value == "All"
    assert [heading.value for heading in manager.subheader] == ["Zebra", "Alpha"]

    visitor = AppTest.from_file(str(APP), default_timeout=30).switch_page(BROWSE).run()
    assert not visitor.exception
    assert [heading.value for heading in visitor.subheader] == ["Alpha", "Zebra"]
    assert not visitor.success
