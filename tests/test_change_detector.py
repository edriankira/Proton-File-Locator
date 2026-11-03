from core.change_detector import Snapshot, compare


def S(size=1, mtime=1.0, inode=None, is_dir=False):
    return Snapshot(is_dir, size, mtime, inode)


def test_new_modified_deleted():
    prev = {"a": S(), "b": S(), "d": S(is_dir=True)}
    cur = {"a": S(size=2), "c": S(), "d": S(is_dir=True), "d/e": S(is_dir=True), "d/e/f": S()}
    ch = compare(prev, cur)
    assert ch.modified == ["a"]
    assert ch.deleted_files == ["b"]
    assert ch.new_files == ["c", "d/e/f"]
    assert ch.new_dirs == ["d/e"]
    assert ch.top_level_new_dirs() == ["d/e"]


def test_mtime_only_change_is_modified():
    assert compare({"a": S(mtime=1)}, {"a": S(mtime=2)}).modified == ["a"]


def test_dirs_never_modified():
    assert compare({"d": S(is_dir=True, mtime=1)}, {"d": S(is_dir=True, mtime=5)}).is_empty


def test_rename_by_inode():
    ch = compare({"old.sav": S(size=10, inode=7)}, {"new.sav": S(size=10, inode=7)})
    assert ch.renamed == [("old.sav", "new.sav")]
    assert not ch.new_files and not ch.deleted_files


def test_inode_reuse_with_different_size_is_not_rename():
    ch = compare({"old": S(size=10, inode=7)}, {"new": S(size=99, inode=7)})
    assert not ch.renamed
    assert ch.new_files == ["new"] and ch.deleted_files == ["old"]


def test_type_change():
    ch = compare({"x": S()}, {"x": S(is_dir=True)})
    assert ch.deleted_files == ["x"] and ch.new_dirs == ["x"]


def test_top_level_new_dirs_collapses_tree():
    cur = {"a": S(is_dir=True), "a/b": S(is_dir=True), "a/b/c": S(is_dir=True), "z": S(is_dir=True)}
    assert compare({"z": S(is_dir=True)}, cur).top_level_new_dirs() == ["a"]
