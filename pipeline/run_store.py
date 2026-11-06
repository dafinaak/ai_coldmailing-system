import json, re
from datetime import datetime
from pathlib import Path

def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")

class RunStore:
    def __init__(self, basis_dir, kunde_name, _existing: Path | None = None):
        if _existing is not None:
            self.run_dir = Path(_existing)
        else:
            stempel = datetime.now().strftime("%Y%m%d-%H%M%S")
            self.run_dir = Path(basis_dir) / _slug(kunde_name) / stempel
            self.run_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def resume(cls, run_dir) -> "RunStore":
        if not Path(run_dir).is_dir():
            raise ValueError(f"Laufordner existiert nicht: {run_dir}")
        return cls(None, None, _existing=run_dir)

    # Phase 6, Schritt 7 (05.11.2026): die Schritte, die entscheiden, OB
    # etwas rausgeht (versand, versand_komplett, versand_ausgeschlossen),
    # liegen dort, wo pipeline.lauf_zustand es sagt - im Betrieb Postgres.
    # Alle anderen Schritte bleiben Dateien im Laufordner. Die Weiche sitzt
    # HIER, damit jeder store.step_done("versand_komplett") sie nimmt.

    def _pfad(self, name: str) -> Path:
        return self.run_dir / f"{name}.json"

    @staticmethod
    def _zustand(name: str):
        from pipeline import lauf_zustand
        return lauf_zustand if name in lauf_zustand.RUNSTORE_NAMEN else None

    def step_done(self, name: str) -> bool:
        if (z := self._zustand(name)):
            return z.existiert(self.run_dir, name)
        return self._pfad(name).exists()

    def save_step(self, name: str, daten):
        if (z := self._zustand(name)):
            z.schreiben(self.run_dir, name, daten)
            return
        self._pfad(name).write_text(
            json.dumps(daten, ensure_ascii=False, indent=2), encoding="utf-8")

    def load_step(self, name: str):
        if (z := self._zustand(name)):
            inhalt = z.lesen(self.run_dir, name)
            if inhalt is None:
                raise FileNotFoundError(
                    f"Laufzustand {name!r} fehlt fuer {self.run_dir}")
            return inhalt
        return json.loads(self._pfad(name).read_text(encoding="utf-8"))

    def delete_step(self, name: str):
        if (z := self._zustand(name)):
            z.loeschen(self.run_dir, name)
            return
        pfad = self._pfad(name)
        if pfad.exists():
            pfad.unlink()
