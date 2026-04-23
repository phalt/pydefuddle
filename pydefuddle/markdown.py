import re

from markdownify import MarkdownConverter


class DefuddleMarkdownConverter(MarkdownConverter):
    """Custom HTML-to-Markdown converter with defuddle-specific rules."""

    class Options(MarkdownConverter.DefaultOptions):
        heading_style = "ATX"
        bullets = "-"
        code_language_callback = None

    def convert_pre(self, el, text, parent_tags):
        code = el.find("code")
        lang = ""
        if code:
            lang = str(code.get("data-lang", "") or code.get("data-language", "") or "")
        code_text = code.get_text() if code else el.get_text()
        code_text = code_text.strip("\n")
        return f"\n\n```{lang}\n{code_text}\n```\n\n"

    def convert_code(self, el, text, parent_tags):
        if el.parent and el.parent.name == "pre":
            return text
        code = el.get_text()
        return f"`{code}`"

    def convert_figure(self, el, text, parent_tags):
        img = el.find("img")
        caption = el.find("figcaption")
        if not img:
            return text
        src = img.get("src", "")
        alt = img.get("alt", "")
        caption_text = caption.get_text(strip=True) if caption else ""
        if caption_text:
            return f"\n\n![{alt or caption_text}]({src})\n*{caption_text}*\n\n"
        return f"\n\n![{alt}]({src})\n\n"

    def convert_table(self, el, text, parent_tags):
        headers = el.find_all("th")
        rows = el.find_all("tr")
        if not headers and len(rows) <= 1:
            return f"\n\n{text}\n\n"
        return super().convert_table(el, text, parent_tags)

    def convert_blockquote(self, el, text, parent_tags):
        return super().convert_blockquote(el, text, parent_tags)

    def convert_wbr(self, el, text, parent_tags):
        return ""

    def convert_iframe(self, el, text, parent_tags):
        src = el.get("src", "")
        if not src:
            return ""
        title = el.get("title", "Embedded content")
        return f"\n\n[{title}]({src})\n\n"

    def convert_video(self, el, text, parent_tags):
        src = el.get("src", "") or (el.find("source") and el.find("source").get("src", ""))
        if src:
            return f"\n\n[Video]({src})\n\n"
        return ""


def html_to_markdown(html: str) -> str:
    converter = DefuddleMarkdownConverter(
        heading_style="ATX",
        bullets="-",
        strip=["script", "style"],
    )
    md = converter.convert(html)
    # Post-process: collapse 3+ blank lines to 2
    md = re.sub(r"\n{3,}", "\n\n", md)
    # Remove trailing whitespace on lines
    md = "\n".join(line.rstrip() for line in md.split("\n"))
    return md.strip()
