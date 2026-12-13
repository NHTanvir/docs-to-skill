from docs_to_skill.html import to_markdown
from docs_to_skill.markdown import scan
from docs_to_skill.render import Options, render
from docs_to_skill.sources import Source

PAGE = """<html><head><title>Guide | Site</title><style>css{}</style></head><body><nav>NAVTEXT</nav><aside>SIDE</aside>
<main><header><h1>Guide<a class="hash-link" href="#g">#</a></h1></header>
<p>Read <a href="b.html#opt">the <code>b</code>
page</a> &amp; go.</p><h2 id="opts">Options</h2>
<ul><li>one<ul><li>deep</li></ul></li><li>two</li></ul><ol><li>x</li><li>y</li></ol>
<table><tr><th>A</th><th>B</th></tr><tr><td><code>a|b</code></td><td>2</td></tr></table>
<div class="language-py"><pre><code><span># not a heading</span><br>x = 1 &lt; 2</code></pre></div>
</main><footer>FOOTTEXT</footer><script>evil()</script></body></html>"""


def test_only_the_main_content_is_kept():
    text, title = to_markdown(PAGE)
    assert title == "Guide | Site"
    assert not any(word in text for word in ("NAVTEXT", "SIDE", "FOOTTEXT", "evil", "css"))


def test_structure_becomes_markdown():
    text, _ = to_markdown(PAGE)
    assert text.startswith("# Guide\n\nRead [the `b` page](b.html#opt) & go.\n\n## Options {#opts}\n\n")
    assert "- one\n  - deep\n- two\n" in text and "1. x\n2. y" in text
    assert "| A | B |\n| --- | --- |\n| `a\\|b` | 2 |" in text
    assert "```py\n# not a heading\nx = 1 < 2\n```" in text


def test_pages_without_main_drop_the_page_frame():
    text, _ = to_markdown("<body><header>TOP</header><div><p>Body<p>More</div><footer>END</footer>")
    assert text == "Body\n\nMore\n"
    assert to_markdown("<p>out</p><div role=main><div>in</div>also</div><p>out</p>")[0] == "in\n\nalso\n"


def test_text_that_looks_like_markdown_stays_text():
    text, _ = to_markdown("<p># no heading</p><p>&lt;!-- shown</p><p>--&gt; `</p><pre>```\n# code\n```</pre>")
    assert not [line for line in scan(text) if line.level]
    assert "&lt;!-- shown" in text and "````\n```\n# code\n```\n````" in text


def test_links_between_html_pages_use_the_heading_ids():
    sources = [
        Source("a.html", "<a href='/b/#opts'>b</a>"),
        Source("b/index.html", "<h1>B</h1><h2 id=opts>All options</h2>"),
    ]
    files = render(sources, Options("site"))
    assert "[b](02-b-all-options.md#all-options)" in files["sections/01-a.md"]
    assert "{#" not in files["sections/02-b-all-options.md"]
