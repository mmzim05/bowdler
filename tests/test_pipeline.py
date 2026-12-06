from pathlib import Path

from bowdler.pipeline import default_output_path


def test_default_output_path_appends_clean_before_extension():
    assert default_output_path("/books/My Book.m4b") == Path("/books/My Book-clean.m4b")


def test_default_output_path_keeps_same_directory():
    assert default_output_path("relative/dir/book.mp3") == Path("relative/dir/book-clean.mp3")


def test_default_output_path_handles_no_extension():
    assert default_output_path("/books/book") == Path("/books/book-clean")
