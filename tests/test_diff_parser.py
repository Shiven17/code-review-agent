from review_agent.diff_parser import parse_diff, render_for_review

SAMPLE = """\
diff --git a/app/math_utils.py b/app/math_utils.py
index 1111111..2222222 100644
--- a/app/math_utils.py
+++ b/app/math_utils.py
@@ -1,4 +1,6 @@
 def mean(values):
-    return sum(values) / len(values)
+    if not values:
+        return 0
+    return sum(values) / len(values)


@@ -10,3 +12,4 @@ def median(values):
     ordered = sorted(values)
     mid = len(ordered) // 2
+    return ordered[mid]
     # trailing context
diff --git a/app/new_file.py b/app/new_file.py
new file mode 100644
--- /dev/null
+++ b/app/new_file.py
@@ -0,0 +1,2 @@
+print("hello")
+print("world")
\\ No newline at end of file
diff --git a/old.py b/old.py
deleted file mode 100644
--- a/old.py
+++ /dev/null
@@ -1 +0,0 @@
-gone = True
"""


def test_parses_files_and_skips_deleted():
    files = parse_diff(SAMPLE)
    assert [f.path for f in files] == ["app/math_utils.py", "app/new_file.py"]


def test_new_side_line_numbers_track_hunks():
    math = parse_diff(SAMPLE)[0]
    assert math.added_lines == {2, 3, 4, 14}
    # context lines are commentable too, removed lines are not
    assert {1, 5, 6, 12, 13, 15} <= math.commentable_lines
    assert all(l.new_line is None for l in math.lines if l.kind == "remove")


def test_new_file_and_no_newline_marker():
    new = parse_diff(SAMPLE)[1]
    assert new.added_lines == {1, 2}
    assert len(new.lines) == 2


def test_render_includes_line_numbers_and_truncates():
    text = render_for_review(parse_diff(SAMPLE))
    assert "### app/math_utils.py" in text
    assert "    2 +     if not values:" in text
    short = render_for_review(parse_diff(SAMPLE), max_chars=40)
    assert short.endswith("[diff truncated]")
