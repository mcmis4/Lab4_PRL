from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any

import requests


# --------------------------------------------------------------------------- #
# Config
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Config:
    base_url: str = "https://deckofcardsapi.com"
    timeout: float = 10.0
    base_dir: Path = Path(__file__).resolve().parent.parent

    @property
    def data_dir(self) -> Path:
        return self.base_dir / "data"

    @property
    def log_file(self) -> Path:
        return self.base_dir / "logs" / "lab_4.log"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.log_file.parent.mkdir(parents=True, exist_ok=True)


# --------------------------------------------------------------------------- #
# Logging
# --------------------------------------------------------------------------- #
def build_logger(log_file: Path, name: str = "lab4.high_card") -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    log_file.parent.mkdir(parents=True, exist_ok=True)
    handler = RotatingFileHandler(
        log_file, maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    handler.setFormatter(
        logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s")
    )
    logger.addHandler(handler)
    logger.propagate = False
    return logger


class HighCardError(Exception):
    pass


# --------------------------------------------------------------------------- #
# Rank mapping
# --------------------------------------------------------------------------- #
RANK_VALUE = {
    "2": 2, "3": 3, "4": 4, "5": 5, "6": 6, "7": 7, "8": 8,
    "9": 9, "10": 10, "JACK": 11, "QUEEN": 12, "KING": 13, "ACE": 14,
}


# --------------------------------------------------------------------------- #
# App
# --------------------------------------------------------------------------- #
@dataclass
class RoundRecord:
    round_index: int
    is_tiebreak: bool
    cards: dict[str, dict[str, Any]]     # player -> {code, value, image}
    winners: list[str]


@dataclass
class HighCardGame:
    session: requests.Session
    config: Config
    logger: logging.Logger
    deck_id: str = ""
    rounds: list[RoundRecord] = field(default_factory=list)
    final_winner: str | None = None

    # ---- public API ------------------------------------------------------ #
    def run(self) -> int:
        try:
            self._create_deck()
            players = self._prompt_players()
            self._play(players)
            self._write_result_file(players)
            self.logger.info("LAB4_GAME_END")
            return 0
        except HighCardError as err:
            self.logger.error("LAB4_ERR: %s", err)
            print(f"Error: {err}")
            return 1

    # ---- steps ----------------------------------------------------------- #
    def _create_deck(self) -> None:
        data = self._get(f"{self.config.base_url}/api/deck/new/shuffle/",
                         params={"deck_count": 1})
        deck_id = data.get("deck_id")
        if not deck_id:
            raise HighCardError("no deck_id in response")
        self.deck_id = deck_id
        self.logger.info("LAB4_DECK_CREATE_OK")
        print(f"Deck created: {deck_id}")

    def _prompt_players(self) -> list[str]:
        while True:
            raw = input("Number of players (>=2): ").strip()
            try:
                n = int(raw)
            except ValueError:
                n = -1
            if n >= 2:
                return [f"Player {i + 1}" for i in range(n)]
            self.logger.error("LAB4_ERR: invalid player count %r", raw)
            print("Invalid input — need an integer >= 2.")

    def _play(self, players: list[str]) -> None:
        participants = list(players)
        round_index = 0
        is_tiebreak = False

        while True:
            draw = self._draw(len(participants))
            cards = self._map_cards(participants, draw)
            self._append_round(round_index, is_tiebreak, cards)
            self.logger.info(
                "LAB4_TIE_ROUND" if is_tiebreak else "LAB4_DRAW_OK"
            )

            winners = self._winners(cards)
            self._print_round(round_index, is_tiebreak, cards, winners)

            if len(winners) == 1:
                self.final_winner = winners[0]
                break

            print(f"Tie between: {', '.join(winners)} — redrawing.")
            participants = winners
            round_index += 1
            is_tiebreak = True

    # ---- helpers --------------------------------------------------------- #
    def _draw(self, count: int) -> dict:
        return self._get(
            f"{self.config.base_url}/api/deck/{self.deck_id}/draw/",
            params={"count": count},
        )

    @staticmethod
    def _map_cards(
        players: list[str], draw_payload: dict
    ) -> dict[str, dict[str, Any]]:
        cards = draw_payload.get("cards") or []
        if len(cards) != len(players):
            raise HighCardError(
                f"expected {len(players)} cards, got {len(cards)}"
            )
        out: dict[str, dict[str, Any]] = {}
        for player, card in zip(players, cards):
            rank = card.get("value", "").upper()
            if rank not in RANK_VALUE:
                raise HighCardError(f"unknown rank {rank!r}")
            out[player] = {
                "code": card.get("code"),
                "value": RANK_VALUE[rank],
                "image": card.get("image"),
            }
        return out

    @staticmethod
    def _winners(cards: dict[str, dict[str, Any]]) -> list[str]:
        best = max(c["value"] for c in cards.values())
        return [p for p, c in cards.items() if c["value"] == best]

    def _append_round(
        self,
        idx: int,
        tiebreak: bool,
        cards: dict[str, dict[str, Any]],
    ) -> None:
        winners = self._winners(cards)
        self.rounds.append(RoundRecord(idx, tiebreak, cards, winners))

        path = self.config.data_dir / "high_card_rounds.json"
        try:
            existing = (
                json.loads(path.read_text(encoding="utf-8"))
                if path.exists() else []
            )
        except (OSError, ValueError):
            existing = []
        existing.append({
            "round": idx,
            "tiebreak": tiebreak,
            "cards": cards,
            "winners": winners,
        })
        try:
            path.write_text(
                json.dumps(existing, indent=4, ensure_ascii=False),
                encoding="utf-8",
            )
        except OSError as err:
            raise HighCardError(f"could not write rounds file: {err}") from err

    def _print_round(
        self,
        idx: int,
        tiebreak: bool,
        cards: dict[str, dict[str, Any]],
        winners: list[str],
    ) -> None:
        label = "Tie-break" if tiebreak else "Round"
        print(f"\n--- {label} {idx + 1} ---")
        for player, c in cards.items():
            marker = " *" if player in winners else ""
            print(f"  {player}: {c['code']} (value={c['value']}){marker}")
        print(f"  Winner(s): {', '.join(winners)}")

    def _write_result_file(self, players: list[str]) -> None:
        lines = [f"Final winner: {self.final_winner}", ""]
        for r in self.rounds:
            label = "Tie-break" if r.is_tiebreak else "Round"
            lines.append(f"{label} {r.round_index + 1}:")
            for player, c in r.cards.items():
                lines.append(
                    f"  {player}: {c['code']} (value={c['value']})"
                )
            lines.append(f"  Winner(s): {', '.join(r.winners)}")
            lines.append("")
        try:
            (self.config.data_dir / "high_card_result.txt").write_text(
                "\n".join(lines), encoding="utf-8"
            )
        except OSError as err:
            raise HighCardError(f"could not write result file: {err}") from err
        print(f"\n🏆 Final winner: {self.final_winner}")

    def _get(self, url: str, params: dict | None = None) -> dict:
        try:
            r = self.session.get(
                url, params=params, timeout=self.config.timeout
            )
            r.raise_for_status()
            return r.json()
        except requests.Timeout as err:
            raise HighCardError(f"timeout: {url}") from err
        except requests.RequestException as err:
            raise HighCardError(f"request error: {err}") from err
        except ValueError as err:
            raise HighCardError(f"bad JSON from {url}: {err}") from err


def main() -> int:
    config = Config()
    config.ensure_dirs()
    logger = build_logger(config.log_file)
    with requests.Session() as session:
        return HighCardGame(session, config, logger).run()


if __name__ == "__main__":
    raise SystemExit(main())