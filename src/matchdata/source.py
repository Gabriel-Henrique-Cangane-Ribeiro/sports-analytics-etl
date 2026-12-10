"""De onde vêm as respostas JSON.

O pipeline depende só da interface ``Source``. Este repositório traz a
implementação que lê arquivos locais; para usar um provedor de dados ao vivo,
basta escrever outra classe com os mesmos quatro métodos.
"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any, Protocol


class Source(Protocol):
    def scheduled_events(self, day: date) -> list[dict[str, Any]]: ...

    def lineups(self, event_id: int) -> dict[str, Any] | None: ...

    def statistics(self, event_id: int) -> dict[str, Any] | None: ...

    def incidents(self, event_id: int) -> dict[str, Any] | None: ...


class FileSource:
    """Lê as respostas de uma pasta com a mesma organização dos endpoints.

    ``scheduled-events/<data>.json`` e ``event/<id>/<lineups|statistics|incidents>.json``.
    Arquivo ausente equivale a dado indisponível na origem.
    """

    def __init__(self, root: str | Path) -> None:
        self._root = Path(root)

    def _read(self, *parts: str) -> dict[str, Any] | None:
        path = self._root.joinpath(*parts)
        if not path.is_file():
            return None
        return json.loads(path.read_text(encoding="utf-8"))

    def available_days(self) -> list[date]:
        folder = self._root / "scheduled-events"
        return sorted(date.fromisoformat(file.stem) for file in folder.glob("*.json"))

    def scheduled_events(self, day: date) -> list[dict[str, Any]]:
        payload = self._read("scheduled-events", f"{day.isoformat()}.json") or {}
        return payload.get("events") or []

    def lineups(self, event_id: int) -> dict[str, Any] | None:
        return self._read("event", str(event_id), "lineups.json")

    def statistics(self, event_id: int) -> dict[str, Any] | None:
        return self._read("event", str(event_id), "statistics.json")

    def incidents(self, event_id: int) -> dict[str, Any] | None:
        return self._read("event", str(event_id), "incidents.json")
