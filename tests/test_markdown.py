from docs_to_skill.markdown import clean, link_targets, plain, scan


def headings(text):
    return [(line.level, line.heading) for line in scan(text) if line.level]


def test_heading_inside_code_is_not_a_heading():
    text = "# Real\n```bash\n# comment\n~~~\n## still code\n```\n- item\n\n    ```sh\n# dedented\n    ```\n<pre>\n# pre\n</pre>\n## Also real ##"
    assert headings(text) == [(1, "Real"), (2, "Also real")]


def test_a_fence_that_starts_in_a_list_item_is_closed():
    assert headings("- ```sh\n  # no\n  ```\n\n1. ```\n   # no\n   ```\n\n# yes") == [(1, "yes")]


def test_a_longer_fence_is_only_closed_by_a_long_enough_one():
    assert headings("````md\n```\n# no\n```\n# no\n````\n# yes") == [(1, "yes")]


def test_setext_headings_but_not_rules_lists_or_front_matter():
    assert headings("Title\n===\n\nPart\n---\n\ntext\n\n---\n\n- item\n---\n") == [(1, "Title"), (2, "Part")]
    text, title = clean("---\ntitle: 'From meta'\n---\nbody")
    assert (text, title) == ("body", "From meta")


def test_comments_are_dropped_but_not_in_code():
    text = "a <!-- x --> b\n<!--\n# hidden\n-->\n`<!--` stays\n```html\n<!-- kept -->\n```"
    result = "\n".join(line.text for line in scan(text))
    assert "hidden" not in result and "a  b" in result
    assert "`<!--` stays" in result and "<!-- kept -->" in result


def test_mdx_syntax_is_removed_and_text_and_code_are_kept():
    text = 'import X from "x"\nexport const a = {\n  b: 1\n}\n\n<Tab title="npm" on={{a: ">"}}>\nkeep `<Tab>`\n</Tab>\n```js\nimport Y from "y"\n```'
    result, _ = clean(text, mdx=True)
    assert 'from "x"' not in result and "b: 1" not in result and "</Tab>" not in result
    assert "**npm**" in result and "keep `<Tab>`" in result and 'import Y from "y"' in result


def test_reference_links_become_inline_links():
    text, _ = clean("See [the guide][g], [g] and `[g]`.\n\n[g]: guide.md\n")
    assert text.strip() == "See [the guide](guide.md), [g](guide.md) and `[g]`."


def test_links_are_found_outside_code_only():
    assert link_targets("[`a`](a.md) `[b](b.md)`\n```\n[c](c.md)\n```\n[d](<d.md> 'title')") == [
        "a.md",
        "d.md",
    ]


def test_plain_heading():
    assert plain("Use [`retry`](x.md) *now* {#my-id}") == "Use retry now"
