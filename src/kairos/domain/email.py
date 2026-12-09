"""Un email ya compuesto (asunto + HTML + texto plano + imágenes en línea). Sin red."""

from __future__ import annotations

import base64
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class RenderedEmail:
    subject: str
    html: str
    text: str
    # Imágenes en línea: Content-ID (sin <>) → PNG. El HTML las referencia como `cid:<id>`.
    images: dict[str, Path] = field(default_factory=dict)

    def preview_html(self) -> str:
        """HTML para abrir en un navegador: los `cid:` pasan a data URI."""
        html = self.html
        for cid, path in self.images.items():
            data = base64.b64encode(path.read_bytes()).decode("ascii")
            html = html.replace(f"cid:{cid}", f"data:image/png;base64,{data}")
        return html
