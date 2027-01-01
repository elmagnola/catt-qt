import unittest
from unittest import mock

from cattqt import app


class FileBrowserTests(unittest.TestCase):
    @mock.patch("cattqt.app.QFileDialog.getOpenFileName")
    @mock.patch(
        "cattqt.app.QStandardPaths.writableLocation", return_value="/home/user"
    )
    def test_native_picker_returns_exact_path(self, home, picker):
        manager = mock.Mock(sourceText="")
        filename = "/home/user/Videos/Movie #1, 100% — Anna's film.mkv"
        picker.return_value = (filename, "Media files")

        app.browse_media_file(manager)

        self.assertEqual(manager.sourceText, filename)
        home.assert_called_once()
        self.assertEqual(picker.call_args.args[1], "Choose a file to cast")
        self.assertEqual(picker.call_args.args[2], "/home/user")
        self.assertIn("*.mkv", picker.call_args.args[3])
        self.assertIn("All files (*)", picker.call_args.args[3])
        # The default is the platform-native picker; do not force the generic
        # Qt Quick or Qt Widgets fallback dialog.
        self.assertNotIn("options", picker.call_args.kwargs)

    @mock.patch("cattqt.app.QFileDialog.getOpenFileName")
    @mock.patch("cattqt.app.os.path.isfile", return_value=True)
    def test_picker_starts_in_selected_file_directory(self, is_file, picker):
        manager = mock.Mock(sourceText="/home/user/My Media/current film.mkv")
        picker.return_value = ("/home/user/Videos/next.mkv", "Media files")

        app.browse_media_file(manager)

        self.assertEqual(picker.call_args.args[2], "/home/user/My Media")
        self.assertEqual(manager.sourceText, "/home/user/Videos/next.mkv")

    @mock.patch("cattqt.app.QFileDialog.getOpenFileName", return_value=("", ""))
    @mock.patch(
        "cattqt.app.QStandardPaths.writableLocation", return_value="/home/user"
    )
    def test_cancel_preserves_existing_input(self, home, picker):
        manager = mock.Mock(sourceText="unfinished path.mkv")

        app.browse_media_file(manager)

        self.assertEqual(manager.sourceText, "unfinished path.mkv")
        picker.assert_called_once()


if __name__ == "__main__":
    unittest.main()
