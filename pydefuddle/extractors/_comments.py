"""Port of upstream ``src/utils/comments.ts``: the shared markup for posts and comments."""

from dataclasses import dataclass

from pydefuddle._js import trim
from pydefuddle.utils.dom import escape_html, is_dangerous_url


@dataclass
class CommentData:
    author: str
    date: str
    # HTML
    content: str
    # 0 is the top level.
    depth: int = 0
    score: str = ""
    url: str = ""


def build_content_html(site: str, post_content: str, comments: str) -> str:
    """``site`` must be in ``_EXTRACTOR_CLASS`` in standardize.py, or the cleanup removes the class."""
    comments_html = (
        f"""
				<hr>
				<div class="{site} comments">
					<h2>Comments</h2>
					{comments}
				</div>
			"""
        if comments
        else ""
    )
    return trim(f"""
		<article data-defuddle>
			<div class="{site} post">
				<div class="post-content">
					{post_content}
				</div>
			</div>
			{comments_html}
		</article>
	""")


def build_comment_tree(comments: list[CommentData]) -> str:
    """Nest a flat list of comments in ``<blockquote>`` elements, by depth."""
    parts: list[str] = []
    open_depths: list[int] = []

    def close_from(depth: int) -> None:
        while open_depths and open_depths[-1] >= depth:
            parts.append("</blockquote>")
            open_depths.pop()

    for comment in comments:
        depth = comment.depth
        if depth == 0:
            close_from(0)
        elif depth < (open_depths[-1] if open_depths else -1):
            close_from(depth)
        if depth > (open_depths[-1] if open_depths else -1):
            parts.append("<blockquote>")
            open_depths.append(depth)
        parts.append(build_comment(comment))
    close_from(0)
    return "".join(parts)


def build_comment(comment: CommentData) -> str:
    author = f'<span class="comment-author"><strong>{escape_html(comment.author)}</strong></span>'
    if comment.url and not is_dangerous_url(comment.url):
        date = f'<a href="{escape_html(comment.url)}" class="comment-link">{escape_html(comment.date)}</a>'
    else:
        date = f'<span class="comment-date">{escape_html(comment.date)}</span>'
    score = f' · <span class="comment-points">{escape_html(comment.score)}</span>' if comment.score else ""
    return f"""<div class="comment">
	<div class="comment-metadata">
		{author} · {date}{score}
	</div>
	<div class="comment-content">{comment.content}</div>
</div>"""


def build_quoted_post(content: str, author: str = "", date: str = "", url: str = "") -> str:
    header = ""
    if author:
        header = f"<p><strong>{escape_html(author)}</strong>{f' · {escape_html(date)}' if date else ''}</p>"
    footer = ""
    if url and not is_dangerous_url(url):
        footer = f'\n<p><a href="{escape_html(url)}">{escape_html(url)}</a></p>'
    return f'<blockquote class="quoted-post">{header}{content}{footer}</blockquote>'
