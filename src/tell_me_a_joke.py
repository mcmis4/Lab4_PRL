from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from logging.handlers import RotatingFileHandler
from pathlib import Path

import requests


# --------------------------------------------------------------------------- #
# Config
# --------------------------------------------------------------------------- #
@dataclass(frozen=True)
class Config:
    api_url: str = "https://icanhazdadjoke.com/"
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
def build_logger(log_file: Path, name: str = "lab4.joke") -> logging.Logger:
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


class JokeAppError(Exception):
    pass


# --------------------------------------------------------------------------- #
# App
# --------------------------------------------------------------------------- #
class TellMeAJoke:
    def __init__(
        self,
        session: requests.Session,
        config: Config,
        logger: logging.Logger,
    ) -> None:
        self.session = session
        self.config = config
        self.logger = logger

    def run(self) -> int:
        try:
            data = self._fetch()
            self.logger.info("LAB4_JOKE_HTTP_OK")
            joke = self._extract_joke(data)
            self.logger.info("LAB4_JOKE_JSON_OK")
            self._save(data, joke)
            print(joke)                      # ONLY the joke line
            self.logger.info("LAB4_JOKE_PRINTED")
            return 0
        except JokeAppError as err:
            self.logger.error("LAB4_ERR: %s", err)
            print(f"Error: {err}")           # to stdout per spec
            return 1

    def _fetch(self) -> dict:
        try:
            response = self.session.get(
                self.config.api_url,
                headers={"Accept": "application/json"},
                timeout=self.config.timeout,
            )
        except requests.RequestException as err:
            raise JokeAppError(f"request failed: {err}") from err

        if response.status_code != 200:
            raise JokeAppError(f"HTTP {response.status_code}")

        try:
            return response.json()
        except ValueError as err:
            raise JokeAppError(f"bad JSON: {err}") from err

    @staticmethod
    def _extract_joke(data: dict) -> str:
        joke = data.get("joke")
        if not isinstance(joke, str) or not joke.strip():
            raise JokeAppError("missing or empty 'joke' field")
        return joke

    def _save(self, data: dict, joke: str) -> None:
        try:
            (self.config.data_dir / "joke.json").write_text(
                json.dumps(data, indent=4, ensure_ascii=False),
                encoding="utf-8",
            )
            (self.config.data_dir / "joke.txt").write_text(
                f"{joke}\n", encoding="utf-8"
            )
        except OSError as err:
            raise JokeAppError(f"write failed: {err}") from err


def main() -> int:
    config = Config()
    config.ensure_dirs()
    logger = build_logger(config.log_file)
    with requests.Session() as session:
        return TellMeAJoke(session, config, logger).run()


if __name__ == "__main__":
    raise SystemExit(main())    