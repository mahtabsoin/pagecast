"""Render an art-directed Pagecast edition from a local manifest."""
import argparse
import base64
import io
import json
import math
import os
import re
import tempfile
from html import escape
from pathlib import Path
from urllib.parse import urlparse

import pymupdf as pdf
from PIL import Image, ImageOps

WIDTH, HEIGHT = 600, 760
STYLES = {
    "heading": ("display", 44),
    "body": ("display", 22),
    "caption": ("sans", 14),
    "number": ("display", 88),
}


def safe_asset(root, relative):
    path = (root / relative).resolve()
    if not path.is_relative_to(root) or not path.is_file():
        raise ValueError(f"Missing or invalid edition asset: {relative}")
    return path


def checked_url(value):
    if urlparse(value).scheme not in {"https", "http"} or not urlparse(value).hostname:
        raise ValueError(f"Expected an HTTP(S) source URL: {value}")
    return value


def color(value):
    if not re.fullmatch(r"#[a-fA-F0-9]{6}", value):
        raise ValueError(f"Invalid color: {value}")
    return tuple(int(value[i:i + 2], 16) / 255 for i in (1, 3, 5))


def uri(data, mime):
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


def lines(text, font, size, width):
    line = ""
    for word in text.split():
        if font.text_length(word, fontsize=size) > width:
            raise ValueError(f"Word exceeds its text frame: {word}")
        candidate = f"{line} {word}".strip()
        if line and font.text_length(candidate, fontsize=size) > width:
            yield line
            line = word
        else:
            line = candidate
    if line:
        yield line


def place(block, page, root, fonts, foreground):
    x, y, w, h = block["box"]
    if min(x, y) < 0 or min(w, h) <= 0 or x+w > WIDTH or y+h > HEIGHT:
        raise ValueError(f"Frame falls outside page: {block['box']}")
    bounds = pdf.Rect(x, y, x+w, y+h)
    kind = block["kind"]
    if kind == "image":
        with Image.open(safe_asset(root, block["asset"])) as source:
            crop = ImageOps.fit(source.convert("RGB"), (round(w*2), round(h*2)),
                                centering=tuple(block.get("focus", [0.5, 0.5])))
        output = io.BytesIO()
        crop.save(output, "JPEG", quality=91)
        data = output.getvalue()
        page.insert_image(bounds, stream=data)
        return f'<img class="art" alt="{escape(block["alt"], quote=True)}" src="{uri(data, "image/jpeg")}" />'

    family, default_size = STYLES[kind]
    size = block.get("size", default_size)
    if size <= 0:
        raise ValueError("Type size must be positive")
    ink = block.get("color", foreground)
    font, file = fonts[family]
    page.insert_font(fontname=family, fontfile=str(file))
    baseline = y + size * font.ascender
    leading = block.get("leading", 1.26) * size
    if leading <= 0:
        raise ValueError("Leading must be positive")
    wrapped = list(lines(block["text"], font, size, w))
    if not wrapped or baseline + (len(wrapped)-1)*leading - font.descender*size > y+h:
        raise ValueError(f'Text does not fit: {block["text"][:60]}')
    for line in wrapped:
        page.insert_text((x, baseline), line, fontname=family, fontsize=size, color=color(ink))
        baseline += leading
    tag = "h2" if kind == "heading" else "p"
    return f'<{tag} class="{kind}" style="color:{ink}">{escape(block["text"])}</{tag}>'


def draw_page(index, spec, edition, document, root, fonts):
    page = document.new_page(width=WIDTH, height=HEIGHT)
    bg = spec.get("paper", "#F7F3E9")
    fg = spec.get("ink", "#19283F")
    page.draw_rect(page.rect, color=None, fill=color(bg))
    color(fg)
    blocks = []
    for block in spec["blocks"]:
        try:
            blocks.append(place(block, page, root, fonts, fg))
        except (ValueError, KeyError) as err:
            raise ValueError(f"Page {index}: {err}") from err
    notes = []
    for note in spec["notes"]:
        if not re.fullmatch(r"(?:\d+:)?\d+:[0-5]\d", note["time"]):
            raise ValueError(f"Page {index}: invalid transcript timestamp")
        notes.append(f'<li><time>{escape(note["time"])}</time> {escape(note["text"])}</li>')
    if not notes:
        raise ValueError(f"Page {index}: include a source passage")
    footer = f'Pagecast   /   {edition["show"]}   ·   {index}'
    page.insert_font(fontname="sans", fontfile=str(fonts["sans"][1]))
    page.insert_text((32, 746), footer, fontname="sans", fontsize=10, color=color(fg))
    source = checked_url(edition["source"])
    page.insert_link({"kind": pdf.LINK_URI, "from": pdf.Rect(28, 731, 430, 755), "uri": source})
    # Desktop and print use exactly the proofed composition. Mobile reads the same blocks in editorial order.
    svg = page.get_svg_image(text_as_path=False)
    for alias, (font, _) in fonts.items():
        name = font.name.removesuffix(" Regular")
        svg = svg.replace(f'font-family="{escape(name, quote=True)}"', f'font-family="{alias}"')
    # PDF exports may reuse image or clipping IDs on independent pages.
    svg = re.sub(r' id="([^"]+)"', rf' id="p{index}-\1"', svg)
    svg = svg.replace('href="#', f'href="#p{index}-').replace('url(#', f'url(#p{index}-')
    art = f'<div class="plate" aria-hidden="true">{svg}</div>'
    reflow = f'<article style="background:{bg};color:{fg}">{"".join(blocks)}</article>'
    return (f'<section id="p{index}">{art}{reflow}<details><summary>In the conversation · {index}</summary>'
            f'<ul>{"".join(notes)}</ul><a href="{escape(source,quote=True)}">Original source</a></details></section>')


def render(manifest, output):
    manifest = Path(manifest).resolve()
    root = manifest.parent
    edition = json.loads(manifest.read_text(encoding="utf-8-sig"))
    if not edition["pages"]:
        raise ValueError("An edition needs at least one page")
    fonts = {}
    styles = []
    for family in ("display", "sans"):
        path = safe_asset(root, edition["fonts"][family])
        fonts[family] = (pdf.Font(fontfile=str(path)), path)
        styles.append(f'@font-face{{font-family:{family};src:url({uri(path.read_bytes(), "font/ttf")})}}')
    with pdf.open() as doc:
        doc.set_metadata({"title": edition["title"], "author": "Pagecast"})
        pages = [draw_page(i, spec, edition, doc, root, fonts) for i,spec in enumerate(edition["pages"],1)]
        cols = min(4,len(doc))
        proof = Image.new("RGB", (250*cols, 322*math.ceil(len(doc)/cols)), "#dedbd3")
        for i, page in enumerate(doc):
            pix = page.get_pixmap(matrix=pdf.Matrix(.4,.4), alpha=False)
            proof.paste(Image.frombytes("RGB",(pix.width,pix.height),pix.samples),((i%cols)*250+5,(i//cols)*322+7))
        doc.subset_fonts()
        html = ('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" '
                f'content="width=device-width,initial-scale=1"><title>{escape(edition["title"])}</title><style>'
                + "".join(styles) + CSS + '</style><header><b>Pagecast</b><span>' + escape(edition["show"])
                + '</span></header><main><h1>' + escape(edition["title"]) + '</h1>' + "".join(pages) + '</main></html>')
        output = Path(output)
        output.mkdir(parents=True,exist_ok=True)
        with tempfile.TemporaryDirectory(dir=output) as stage:
            stage = Path(stage)
            doc.save(stage/"edition.pdf",garbage=4,deflate=True)
            proof.save(stage/"contact-sheet.jpg",quality=93)
            (stage/"reader.html").write_text(html,encoding="utf8")
            for name in ("edition.pdf","contact-sheet.jpg","reader.html"):
                os.replace(stage/name,output/name)


CSS = """
*{box-sizing:border-box}body{margin:0;background:#e6e2d9;color:#19283f}
main,header{max-width:710px;margin:auto}header{display:flex;justify-content:space-between;align-items:center;padding:14px;font:14px sans,Arial,sans-serif}
header b{font:30px display,Georgia,serif}h1{font:24px display,Georgia,serif;padding:0 14px}
section{margin:0 0 32px}.plate svg{width:100%;height:auto;display:block;box-shadow:0 4px 22px #0001}
article{position:absolute;width:1px;height:1px;clip-path:inset(50%);overflow:hidden}
details{padding:12px 16px;font:15px/1.55 sans,Arial,sans-serif}summary{cursor:pointer}li{margin-block:8px}time{font-variant-numeric:tabular-nums}a{color:inherit}
@media(max-width:620px){.plate{display:none}article{position:static;width:auto;height:auto;clip-path:none;overflow:visible;padding:12px 0}
article>*{margin:12px 22px}article .art{display:block;width:100%;margin:0}h2{font:42px/1 display,Georgia,serif}.body{font:22px/1.36 display,Georgia,serif}
.number{font:64px/1 display,Georgia,serif}.caption{font:16px/1.45 sans,Arial,sans-serif}}
@page{size:600pt 760pt;margin:0}@media print{header,h1,details,article{display:none}main{max-width:none}.plate{display:block}
.plate svg{width:600pt;height:760pt;box-shadow:none}section{break-after:page;margin:0}section:last-child{break-after:auto}}
"""

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("edition", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    render(args.edition, args.out)
