"""Private, source-backed reading collections from the signed-in user's catalog."""
import json
from ris.artifacts.papers import object_path
import re
import subprocess
import tempfile
from html import escape
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator

from ris.common.io import atomic_write_bytes, atomic_write_json, atomic_write_text, sha256_file, utc_now
from ris.common.paths import data_dir
from ris.modelarch.netron_render import chrome
from ris.qualify.quarto_probe import quarto_path


class ReaderSpec(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, str_min_length=1, str_max_length=300)
    field: str
    topic: str
    papers: list[str] = Field(min_length=1, max_length=50)
    formats: list[Literal["html", "pdf", "epub"]] = Field(min_length=1, max_length=3)
    deep: bool = False
    policy: Literal["EXTRACTIVE", "LOCAL_ONLY", "HYBRID"] | None = None
    abstracts: bool = True
    analysis: bool = True
    figures: bool = True
    architecture: bool = True

    @model_validator(mode="after")
    def unique(self):
        if self.policy is None:
            self.policy = "HYBRID" if self.deep else "EXTRACTIVE"
        self.deep = self.policy != "EXTRACTIVE"
        if len(set(self.papers)) != len(self.papers):
            raise ValueError("Choose each paper once")
        return self


def image_path(sha):
    return object_path(data_dir() / "artifacts", sha, verify=True)


def chapter(row, spec):
    notes, images = [], {}
    for block in row["blocks"] or []:
        arch = block.get("id") in {"arch_figures", "reconstructed", "dimensions", "netron"}
        include_notes = spec.architecture if arch else spec.analysis
        if include_notes:
            for key, label in (("author", "Author excerpt"), ("quotes", "Author excerpt"), ("ris", "RIS explanation")):
                for item in (block.get(key) or [])[:2]:
                    if item.get("text"):
                        notes.append([block.get("heading") or block.get("id"), label, item["text"]])
        for fig in block.get("figures") or []:
            sha = fig.get("image")
            is_arch = fig.get("kind") == "architecture" or (arch and not fig.get("kind"))
            if not (spec.architecture if is_arch else spec.figures):
                continue
            if isinstance(sha, str) and re.fullmatch("[a-f0-9]{64}", sha) and image_path(sha).is_file():
                images[sha] = dict(sha=sha, architecture=is_arch, caption=fig.get("caption"),
                                   credit=fig.get("attribution"), page=fig.get("page_url"))
    return dict(id=row["paper_id"], title=row["title"], authors=row["authors"], date=str(row["published"] or ""),
                abstract=row["abstract"] if spec.abstracts else None, notes=notes, images=list(images.values()),
                revision=row["revision"])


def text(value):
    return escape(str(value or ""))


def render(ctx):
    spec = ReaderSpec.model_validate(ctx.payload["spec"])
    chapters = ctx.payload["chapters"]
    folder = data_dir() / "editions" / ctx.job_id
    manifest = folder / "manifest.json"
    if manifest.exists():
        return json.loads(manifest.read_text())
    work = folder / "source/_book"
    index = work / "index.html"
    title = text(spec.topic)
    html = ['<!DOCTYPE html><html><head><meta charset="utf-8"><title>'+title+'</title>',
            '<meta name="viewport" content="width=device-width, initial-scale=1"><style>'
            'body{margin:3em auto;max-width:46em;padding:0 5%;font:17px/1.6 Georgia;color:#193432;overflow-wrap:anywhere}'
            'img{max-width:100%;max-height:70vh}figure{margin:2em 0;break-inside:avoid}small,figcaption{color:#416764}'
            'a{color:#11635b}section{break-before:page}h2{line-height:1.2}</style></head><body>',
            f'<small>{text(spec.field)} · Private reading draft</small><h1>{title}</h1><ol>']
    for n, ch in enumerate(chapters, 1):
        html.append(f'<li><a href="#c{n}">{text(ch["title"])}</a></li>')
    html.append('</ol>')
    for n, ch in enumerate(chapters, 1):
        ctx.heartbeat()
        authors = ", ".join(map(str, ch["authors"] or []))
        html.append(f'<section id="c{n}"><h2>{n}. {text(ch["title"])}</h2><p>{text(authors)}</p>'
                    f'<small>{text(ch["id"])} · {text(ch["revision"])} · {text(ch["date"])}</small>')
        if ch["abstract"]:
            html.append(f'<h3>Abstract</h3><p>{text(ch["abstract"])}</p>')
        analysis = ch.get("deep", {})
        if analysis:
            html.append(f'<h3>Deep analysis</h3><small>{text(analysis["status"])} · {text(analysis["coverage"])} '
                        f'{text(analysis["revision"])} {text(analysis.get("model"))}</small>')
            for point in analysis["points"]:
                html.append(f'<h4>{text(point["heading"])}</h4><p>{text(point["explanation"])}</p>'
                            f'<small>Source · {text(point["section"])} · {text(point["source"])} · '
                            f'“{text(point["phrase"])}”</small>')
        if not (ch["abstract"] or ch["notes"] or ch["images"] or analysis.get("points")):
            html.append('<p>Citation only. No additional selected material is available.</p>')
        for heading, label, value in ch["notes"]:
            html.append(f'<p><b>{text(heading)}</b> · {text(label)}</p><blockquote>{text(value)}</blockquote>')
        for fig in ch["images"]:
            sha = fig["sha"]
            blob = image_path(sha).read_bytes()
            if not blob.startswith((b"\x89PNG", b"\xff\xd8\xff")):
                raise ValueError("Unsupported figure format")
            name = sha + (".png" if blob.startswith(b"\x89PNG") else ".jpg")
            atomic_write_bytes(work / name, blob)
            label = "Architecture" if fig["architecture"] else "Figure"
            html.append(f'<figure><img src="{name}" alt="{label}"><figcaption>{label} · {text(fig["caption"])}'
                        f'<br>{text(fig["credit"])} {text(fig["page"])}</figcaption></figure>')
        html.append('</section>')
    atomic_write_text(index, "\n".join(html + ["</body></html>"]))
    outputs = {}
    for fmt in dict.fromkeys(spec.formats):
        ctx.heartbeat()
        out = index if fmt == "html" else folder / ("book." + fmt)
        if fmt == "epub":
            subprocess.run([quarto_path(), "pandoc", "index.html", "-t", "epub", "-o", str(out)],
                           cwd=work, check=True, capture_output=True, timeout=180)
        elif fmt == "pdf":
            with tempfile.TemporaryDirectory() as profile:
                subprocess.run([chrome(), "--headless", "--disable-gpu", "--no-pdf-header-footer",
                                "--user-data-dir="+profile, "--print-to-pdf="+str(out), index.as_uri()],
                               check=True, capture_output=True, timeout=180)
        outputs[fmt] = dict(file=str(out.relative_to(folder)), sha256=sha256_file(out))
    result = dict(job=ctx.job_id, title=spec.topic, created=utc_now(), outputs=outputs,
                  status="editorial review required", papers=spec.papers)
    if spec.deep:
        result["coverage"] = [dict(title=ch["title"], status=ch["deep"]["status"],
                                   source=ch["deep"]["coverage"], points=len(ch["deep"]["points"]))
                              for ch in chapters]
    atomic_write_json(manifest, result)
    return result
